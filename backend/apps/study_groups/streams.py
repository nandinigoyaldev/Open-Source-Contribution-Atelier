"""
Durable Redis Streams Pub/Sub Backplane for Study Group Sessions.

Replaces naive ephemeral channel layer broadcasting for study group sessions
with a durable, trimmed Redis Stream backplane that supports:
  1. Durable pub/sub message brokering via XADD.
  2. Consumer group tracking via XREADGROUP to let reconnecting group members
     catch up on unread group events.
  3. Stream trimming (XTRIM MAXLEN ~ 1000) per study room to prevent unbounded memory growth.
  4. Graceful degradation to standard ChannelLayer broadcasting if Redis Streams
     connectivity is degraded, unavailable, or disabled.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from typing import Any, Optional

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

DEFAULT_STREAM_MAXLEN = 1000
DEGRADATION_WARN_INTERVAL = 60.0  # seconds between degraded warnings


def _truthy(value: Any) -> bool:
    if value is None:
        return False
    return str(value).strip().lower() in ("1", "true", "yes", "on")


class StudyGroupStreamBackplane:
    """
    Durable pub/sub and consumer group backplane backed by Redis Streams.

    Attributes:
        room_id: Identifier for the study group or study room session.
        stream_key: The Redis Stream key (`stream:study_group:<room_id>`).
        group_key: Consumer group name (`group:study_group:<room_id>`).
        channel_group_name: Django Channels layer group (`study_group_<room_id>`).
        maxlen: Maximum number of events kept in the stream before trimming.
        degraded: True if Redis Streams is currently bypassed / failing over.
    """

    _last_degraded_warn: float = 0.0

    def __init__(
        self,
        room_id: str | int,
        channel_layer: Any = None,
        maxlen: Optional[int] = None,
    ):
        self.room_id = str(room_id)
        self.channel_layer = channel_layer
        self.maxlen = maxlen or getattr(
            settings, "STUDY_GROUP_STREAM_MAXLEN", DEFAULT_STREAM_MAXLEN
        )
        self.stream_key = f"stream:study_group:{self.room_id}"
        self.group_key = f"group:study_group:{self.room_id}"
        self.channel_group_name = f"study_group_{self.room_id}"

        # Check if forced in-memory or redis disabled
        force_inmemory = _truthy(os.getenv("FORCE_INMEMORY_CHANNEL_LAYER"))
        streams_disabled = not getattr(settings, "REDIS_STREAMS_ENABLED", True)

        self.degraded: bool = force_inmemory or streams_disabled
        self._redis_client: Any = None
        self._group_initialized: bool = False

    def _redis_url(self) -> str:
        return getattr(settings, "REDIS_URL", "") or "redis://127.0.0.1:6379/0"

    async def get_client(self) -> Any:
        """Return or lazily initialize an async Redis client."""
        if self.degraded:
            return None

        if self._redis_client is not None:
            return self._redis_client

        try:
            import redis.asyncio as aioredis

            url = self._redis_url()
            self._redis_client = aioredis.from_url(
                url,
                decode_responses=True,
                socket_connect_timeout=1.5,
                socket_timeout=1.5,
            )
            # Ping to verify reachability
            await self._redis_client.ping()
            return self._redis_client
        except Exception as exc:
            self._activate_degradation("get_client", exc)
            return None

    def _activate_degradation(self, op: str, exc: Exception) -> None:
        """Switch to degraded mode and log warning throttled by interval."""
        self.degraded = True
        now = time.monotonic()
        if now - self._last_degraded_warn >= DEGRADATION_WARN_INTERVAL:
            StudyGroupStreamBackplane._last_degraded_warn = now
            logger.warning(
                "StudyGroupStreamBackplane degraded to standard broadcast for room=%s "
                "during %s (%s: %s).",
                self.room_id,
                op,
                type(exc).__name__,
                exc,
            )
        if self._redis_client is not None:
            try:
                # Schedule closing client if possible
                asyncio.create_task(self._close_client())
            except Exception:
                pass
            self._redis_client = None

    async def _close_client(self) -> None:
        client = self._redis_client
        self._redis_client = None
        if client is not None:
            try:
                await client.close()
            except Exception:
                pass

    async def ensure_consumer_group(self, start_id: str = "0") -> bool:
        """
        Create the consumer group for this study room stream if not already created.
        Using start_id='0' allows reconnecting members to catch up on available backlog.
        """
        if self.degraded or self._group_initialized:
            return not self.degraded

        client = await self.get_client()
        if client is None:
            return False

        try:
            # MKSTREAM=True creates the stream key if it doesn't exist yet
            await client.xgroup_create(
                self.stream_key, self.group_key, id=start_id, mkstream=True
            )
            self._group_initialized = True
            return True
        except Exception as exc:
            # BUSYGROUP indicates consumer group already exists, which is normal
            if "BUSYGROUP" in str(exc):
                self._group_initialized = True
                return True
            self._activate_degradation("xgroup_create", exc)
            return False

    async def publish_event(
        self,
        event_type: str,
        data: dict[str, Any] | Any,
        sender_id: Any = None,
        sender_channel: Optional[str] = None,
    ) -> tuple[str, bool]:
        """
        Durable publication of study group session events.

        1. Adds to the room's Redis Stream (trimmed to maxlen ~ 1000).
        2. Broadcasts to active WebSocket connections via Django ChannelLayer.
        3. Degrades gracefully to ChannelLayer if Redis Streams is unreachable.

        Returns:
            (event_id, stored_in_stream_flag)
        """
        now_iso = timezone.now().isoformat()
        payload_str = json.dumps(data) if not isinstance(data, str) else data

        fields = {
            "event_type": str(event_type),
            "payload": payload_str,
            "sender_id": str(sender_id or ""),
            "sender_channel": str(sender_channel or ""),
            "timestamp": now_iso,
        }

        event_id: str = ""
        stored_in_stream = False

        if not self.degraded:
            client = await self.get_client()
            if client is not None:
                try:
                    event_id = await client.xadd(
                        self.stream_key,
                        fields,
                        maxlen=self.maxlen,
                        approximate=True,
                    )
                    stored_in_stream = True
                    # Explicit stream trimming check
                    await client.xtrim(
                        self.stream_key,
                        maxlen=self.maxlen,
                        approximate=True,
                    )
                except Exception as exc:
                    self._activate_degradation("xadd", exc)

        if not stored_in_stream:
            # Synthetic monotonically increasing event ID for degraded mode
            event_id = f"fallback_{int(time.time() * 1000)}"

        # Broadcast via ChannelLayer to all connected WebSockets in the study room
        if self.channel_layer is not None:
            try:
                await self.channel_layer.group_send(
                    self.channel_group_name,
                    {
                        "type": "study_group_event",
                        "event_id": str(event_id),
                        "event_type": event_type,
                        "data": data,
                        "sender_id": sender_id,
                        "sender_channel": sender_channel,
                        "timestamp": now_iso,
                        "from_stream": stored_in_stream,
                    },
                )
            except Exception as exc:
                logger.warning(
                    "Channel layer broadcast failed in study room %s: %s",
                    self.room_id,
                    exc,
                )

        return str(event_id), stored_in_stream

    async def catch_up_unread_events(
        self,
        consumer_name: str,
        last_event_id: Optional[str] = None,
        count: int = 100,
    ) -> list[dict[str, Any]]:
        """
        Allows reconnecting group members to catch up on unread group events.

        If last_event_id is provided, fetches events from stream newer than last_event_id.
        Otherwise, uses XREADGROUP to retrieve pending or new consumer group messages.
        Degrades gracefully if Redis Streams is degraded.
        """
        if self.degraded:
            return []

        client = await self.get_client()
        if client is None:
            return []

        await self.ensure_consumer_group()

        events: list[dict[str, Any]] = []

        try:
            if last_event_id and last_event_id not in ("0", "0-0", ">"):
                # Fetch messages occurring after last_event_id using XRANGE
                min_id = f"({last_event_id}"
                raw_entries = await client.xrange(
                    self.stream_key, min=min_id, max="+", count=count
                )
                for msg_id, fields in raw_entries:
                    parsed = self._parse_stream_entry(msg_id, fields)
                    if parsed:
                        events.append(parsed)
            else:
                # Use XREADGROUP: first read any pending unacknowledged messages for this consumer
                resp_pending = await client.xreadgroup(
                    groupname=self.group_key,
                    consumername=consumer_name,
                    streams={self.stream_key: "0"},
                    count=count,
                )
                for _stream, messages in resp_pending or []:
                    for msg_id, fields in messages:
                        parsed = self._parse_stream_entry(msg_id, fields)
                        if parsed:
                            events.append(parsed)

                # Then read newly arrived messages for this consumer group
                remaining = max(1, count - len(events))
                resp_new = await client.xreadgroup(
                    groupname=self.group_key,
                    consumername=consumer_name,
                    streams={self.stream_key: ">"},
                    count=remaining,
                )
                for _stream, messages in resp_new or []:
                    for msg_id, fields in messages:
                        parsed = self._parse_stream_entry(msg_id, fields)
                        if parsed:
                            events.append(parsed)

        except Exception as exc:
            self._activate_degradation("catch_up_unread_events", exc)
            return []

        return events

    def _parse_stream_entry(
        self, msg_id: str, fields: dict[str, Any]
    ) -> Optional[dict[str, Any]]:
        """Parse raw stream entry dictionary into clean event format."""
        try:
            raw_payload = fields.get("payload", "{}")
            if isinstance(raw_payload, str):
                try:
                    payload = json.loads(raw_payload)
                except Exception:
                    payload = raw_payload
            else:
                payload = raw_payload

            return {
                "event_id": str(msg_id),
                "event_type": fields.get("event_type", "message"),
                "data": payload,
                "sender_id": fields.get("sender_id") or None,
                "sender_channel": fields.get("sender_channel") or None,
                "timestamp": fields.get("timestamp") or "",
            }
        except Exception as e:
            logger.debug("Failed to parse stream entry %s: %s", msg_id, e)
            return None

    async def acknowledge_events(self, consumer_name: str, event_ids: list[str]) -> int:
        """Acknowledge processed event IDs via XACK."""
        if self.degraded or not event_ids:
            return 0

        client = await self.get_client()
        if client is None:
            return 0

        try:
            valid_ids = [
                str(eid) for eid in event_ids if eid and not eid.startswith("fallback_")
            ]
            if not valid_ids:
                return 0
            return await client.xack(self.stream_key, self.group_key, *valid_ids)
        except Exception as exc:
            self._activate_degradation("xack", exc)
            return 0

    async def trim_stream(self, maxlen: Optional[int] = None) -> int:
        """Explicitly trim the study room stream to maxlen entries."""
        if self.degraded:
            return 0

        client = await self.get_client()
        if client is None:
            return 0

        target_len = maxlen or self.maxlen
        try:
            return await client.xtrim(
                self.stream_key, maxlen=target_len, approximate=True
            )
        except Exception as exc:
            self._activate_degradation("xtrim", exc)
            return 0

    async def close(self) -> None:
        """Cleanly close underlying Redis client connection."""
        await self._close_client()
