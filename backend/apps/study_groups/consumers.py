"""
WebSocket Consumers for Study Group Sessions.

Provides distributed horizontal scale-out for real-time collaborative study groups:
  - Durable pub/sub backplane backed by Redis Streams.
  - Consumer group tracking (XREADGROUP) allowing reconnecting group members to catch up on unread events.
  - Stream trimming (XTRIM MAXLEN ~ 1000) per study room to prevent unbounded memory growth.
  - Graceful degradation to standard ChannelLayer broadcasting if Redis is degraded or down.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Optional
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from .models import GroupMembership, GroupMessage, StudyGroup
from .streams import StudyGroupStreamBackplane

logger = logging.getLogger(__name__)


class StudyGroupSessionConsumer(AsyncWebsocketConsumer):
    """
    WebSocket consumer for collaborative study group sessions.

    URL patterns:
      ws://host/ws/study-groups/<group_id>/ ?token=<JWT>&last_event_id=<id>
      ws://host/ws/study/<room_id>/ ?token=<JWT>&last_event_id=<id>
    """

    async def connect(self) -> None:
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            logger.warning(
                "StudyGroupSessionConsumer rejected unauthenticated connection."
            )
            await self.close(code=4001)
            return

        url_route = self.scope.get("url_route", {})
        kwargs = url_route.get("kwargs", {}) if url_route else {}
        self.room_id = str(kwargs.get("group_id") or kwargs.get("room_id") or "")

        if not self.room_id:
            logger.warning(
                "StudyGroupSessionConsumer rejected: missing group_id/room_id."
            )
            await self.close(code=4002)
            return

        self.user = user

        # Verify study group membership / authorization if this is a registered group
        has_access = await self._check_room_access()
        if not has_access:
            logger.warning(
                "StudyGroupSessionConsumer rejected: user %s has no access to room %s.",
                user.id,
                self.room_id,
            )
            await self.close(code=4003)
            return

        # Initialize the durable Redis Streams pub/sub backplane
        self.backplane = StudyGroupStreamBackplane(
            self.room_id, channel_layer=self.channel_layer
        )

        # Join the channel layer group
        await self.channel_layer.group_add(
            self.backplane.channel_group_name, self.channel_name
        )

        await self.accept()

        # Consumer name for Redis Streams consumer group tracking
        self.consumer_name = f"user_{self.user.id}_conn_{abs(hash(self.channel_name))}"

        # Ensure consumer group is registered in Redis Streams
        await self.backplane.ensure_consumer_group()

        logger.info(
            "StudyGroupSession connected: user=%s room=%s consumer=%s degraded=%s",
            self.user.id,
            self.room_id,
            self.consumer_name,
            self.backplane.degraded,
        )

        # Notify connecting client
        await self.send(
            text_data=json.dumps(
                {
                    "type": "connection_established",
                    "room_id": self.room_id,
                    "user_id": self.user.id,
                    "consumer_name": self.consumer_name,
                    "stream_degraded": self.backplane.degraded,
                }
            )
        )

        # Check query string for last_event_id or since_id for unread event catch-up
        query_string = self.scope.get("query_string", b"").decode("utf-8")
        last_event_id: Optional[str] = None
        if query_string:
            params = parse_qs(query_string)
            raw_last_id = params.get("last_event_id", params.get("since_id", [None]))[0]
            if raw_last_id:
                last_event_id = str(raw_last_id).strip()

        # Catch up reconnecting member on unread events via XREADGROUP / XRANGE
        unread_events = await self.backplane.catch_up_unread_events(
            self.consumer_name, last_event_id=last_event_id, count=100
        )

        if unread_events:
            await self.send(
                text_data=json.dumps(
                    {
                        "type": "catchup_events",
                        "room_id": self.room_id,
                        "events": unread_events,
                        "count": len(unread_events),
                    }
                )
            )

        # Broadcast member joined via the durable backplane
        await self.backplane.publish_event(
            event_type="member_joined",
            data={
                "user_id": self.user.id,
                "username": getattr(self.user, "username", ""),
            },
            sender_id=self.user.id,
            sender_channel=self.channel_name,
        )

    @database_sync_to_async
    def _check_room_access(self) -> bool:
        """
        Verify room access: if room corresponds to a registered StudyGroup,
        confirm public visibility or user's active membership.
        Ad-hoc study rooms (e.g. study_session_xyz) are accessible to authenticated users.
        """
        # Try finding StudyGroup by PK or slug
        group = None
        if self.room_id.isdigit():
            group = StudyGroup.objects.filter(id=int(self.room_id)).first()
        if not group:
            group = StudyGroup.objects.filter(slug=self.room_id).first()

        if not group:
            # Ad-hoc room name or study session room ID
            return True

        if group.is_archived:
            return False

        if group.visibility == StudyGroup.Visibility.PUBLIC:
            return True

        # Check active membership
        return GroupMembership.objects.filter(
            group=group, user=self.user, status="active"
        ).exists()

    @database_sync_to_async
    def _persist_group_message(
        self, content: str, parent_id: Optional[int] = None
    ) -> Optional[int]:
        """Save a message to the StudyGroup discussion model if group exists."""
        group = None
        if self.room_id.isdigit():
            group = StudyGroup.objects.filter(id=int(self.room_id)).first()
        if not group:
            group = StudyGroup.objects.filter(slug=self.room_id).first()

        if not group:
            return None

        msg = GroupMessage.objects.create(
            group=group,
            user=self.user,
            content=content,
            parent_id=parent_id,
        )
        return msg.id

    async def disconnect(self, close_code: int) -> None:
        if hasattr(self, "backplane"):
            # Broadcast member left event
            await self.backplane.publish_event(
                event_type="member_left",
                data={
                    "user_id": getattr(self.user, "id", None),
                    "username": getattr(self.user, "username", ""),
                },
                sender_id=getattr(self.user, "id", None),
                sender_channel=self.channel_name,
            )

            # Discard from channel layer
            await self.channel_layer.group_discard(
                self.backplane.channel_group_name, self.channel_name
            )

            await self.backplane.close()

        logger.info(
            "StudyGroupSession disconnected: user=%s room=%s code=%s",
            getattr(self.user, "id", None),
            getattr(self, "room_id", "unknown"),
            close_code,
        )

    async def receive(
        self, text_data: Optional[str] = None, bytes_data: Optional[bytes] = None
    ) -> None:
        if not text_data:
            return

        try:
            payload = json.loads(text_data)
        except json.JSONDecodeError:
            await self.send(
                text_data=json.dumps(
                    {"type": "error", "message": "Invalid JSON format."}
                )
            )
            return

        action = payload.get("action") or payload.get("type")

        if action == "ping":
            await self.send(text_data=json.dumps({"type": "pong"}))
            return

        elif action in ("study_message", "chat_message", "send_message"):
            content = payload.get("message") or payload.get("content") or ""
            if not content:
                return

            parent_id = payload.get("parent_id")
            saved_id = await self._persist_group_message(content, parent_id)

            message_data = {
                "message_id": saved_id,
                "parent_id": parent_id,
                "message": content,
                "username": getattr(self.user, "username", ""),
                "user_id": self.user.id,
            }

            event_id, in_stream = await self.backplane.publish_event(
                event_type="study_message",
                data=message_data,
                sender_id=self.user.id,
                sender_channel=self.channel_name,
            )

            # Reply with acknowledgment to sender
            await self.send(
                text_data=json.dumps(
                    {
                        "type": "message_sent",
                        "event_id": event_id,
                        "stored_in_stream": in_stream,
                    }
                )
            )

        elif action in ("whiteboard_update", "canvas_sync"):
            canvas_data = payload.get("canvas_data") or payload.get("data")
            await self.backplane.publish_event(
                event_type="whiteboard_update",
                data={"canvas_data": canvas_data, "user_id": self.user.id},
                sender_id=self.user.id,
                sender_channel=self.channel_name,
            )

        elif action in ("timer_sync", "pomodoro_sync"):
            timer_state = payload.get("timer_state") or payload.get("data")
            await self.backplane.publish_event(
                event_type="timer_sync",
                data={"timer_state": timer_state, "updated_by": self.user.username},
                sender_id=self.user.id,
                sender_channel=self.channel_name,
            )

        elif action in ("activity_event", "progress_update"):
            activity = payload.get("activity") or payload.get("data")
            await self.backplane.publish_event(
                event_type="activity_event",
                data={"activity": activity, "user_id": self.user.id},
                sender_id=self.user.id,
                sender_channel=self.channel_name,
            )

        elif action == "catchup":
            # Reconnecting member requesting catch-up on unread group events
            last_id = payload.get("last_event_id") or payload.get("since_id")
            count = min(int(payload.get("count", 100)), 500)
            events = await self.backplane.catch_up_unread_events(
                self.consumer_name, last_event_id=last_id, count=count
            )
            await self.send(
                text_data=json.dumps(
                    {
                        "type": "catchup_events",
                        "room_id": self.room_id,
                        "events": events,
                        "count": len(events),
                    }
                )
            )

        elif action in ("ack_events", "ack"):
            event_ids = payload.get("event_ids", [])
            if isinstance(event_ids, str):
                event_ids = [event_ids]
            acked = await self.backplane.acknowledge_events(
                self.consumer_name, event_ids
            )
            await self.send(
                text_data=json.dumps({"type": "events_acknowledged", "count": acked})
            )

    async def study_group_event(self, event: dict[str, Any]) -> None:
        """
        Handler for messages broadcast via the ChannelLayer group.
        Dispatches real-time event to the connected WebSocket client.
        """
        # Exclude sender channel if requested
        if event.get("sender_channel") and event["sender_channel"] == self.channel_name:
            # Deliver to sender with echo confirmation flag
            echo_event = dict(event)
            echo_event["is_echo"] = True
            await self.send(text_data=json.dumps(echo_event))
            return

        await self.send(text_data=json.dumps(event))


class StudyGroupWebRTCConsumer(AsyncWebsocketConsumer):
    """
    WebSocket signaling consumer for WebRTC peer-to-peer data channels
    and pair programming sessions within study groups.
    """

    @database_sync_to_async
    def verify_membership(self, group_id: str, user) -> bool:
        """Check if group exists and user has active membership."""
        try:
            if group_id.isdigit():
                group = StudyGroup.objects.filter(id=int(group_id)).first()  # type: ignore
            else:
                group = StudyGroup.objects.filter(slug=group_id).first()  # type: ignore

            if not group:
                return False

            if group.visibility == StudyGroup.Visibility.PUBLIC:
                return True

            return GroupMembership.objects.filter(  # type: ignore
                group=group,
                user=user,
                status=GroupMembership.Status.ACTIVE,
            ).exists()
        except Exception:
            return False

    async def connect(self):
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            logger.warning("WS StudyGroup WebRTC rejected: unauthenticated user")
            await self.close(code=4001)
            return

        self.group_id = self.scope["url_route"]["kwargs"].get("group_id")
        if not self.group_id:
            logger.warning("WS StudyGroup WebRTC rejected: missing group_id")
            await self.close(code=4002)
            return

        # Check membership authorization before subscribing
        is_member = await self.verify_membership(self.group_id, user)
        if not is_member:
            logger.warning(
                "WS StudyGroup WebRTC rejected: user=%s not member of group=%s",
                user.id,
                self.group_id,
            )
            await self.close(code=4003)
            return

        self.user = user
        self.room_group_name = f"study_group_webrtc_{self.group_id}"

        if self.channel_layer is not None:
            await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await self.accept()

        logger.info(
            "WS StudyGroup WebRTC connected: user=%s group=%s",
            self.user.id,
            self.group_id,
        )

        if self.channel_layer is not None:
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    "type": "peer_joined",
                    "user_id": self.user.id,
                    "username": self.user.username,
                    "sender_channel": self.channel_name,
                },
            )

    async def disconnect(self, code):
        if hasattr(self, "room_group_name") and self.channel_layer is not None:
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    "type": "peer_left",
                    "user_id": self.user.id,
                    "username": self.user.username,
                    "sender_channel": self.channel_name,
                },
            )
            await self.channel_layer.group_discard(
                self.room_group_name, self.channel_name
            )
            logger.info(
                "WS StudyGroup WebRTC disconnected: group=%s code=%s",
                self.room_group_name,
                code,
            )

    async def receive(self, text_data=None, bytes_data=None):
        try:
            data = json.loads(text_data or "{}")
        except json.JSONDecodeError:
            logger.error("WS StudyGroup WebRTC receive: invalid JSON")
            return

        if not isinstance(data, dict):
            logger.warning("WS StudyGroup WebRTC receive: non-object payload")
            return

        action = data.get("action")
        target_peer_id = data.get("target_peer_id")

        if self.channel_layer is None:
            return

        if action in ["offer", "answer", "ice-candidate"]:
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    "type": "webrtc_signal",
                    "action": action,
                    "data": data.get("data"),
                    "sender_id": self.user.id,
                    "sender_username": self.user.username,
                    "target_peer_id": target_peer_id,
                    "sender_channel": self.channel_name,
                },
            )
        elif action in ["relay_data", "cursor", "selection", "terminal"]:
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    "type": "fallback_relay",
                    "action": action,
                    "data": data.get("data"),
                    "sender_id": self.user.id,
                    "sender_username": self.user.username,
                    "target_peer_id": target_peer_id,
                    "sender_channel": self.channel_name,
                },
            )

    async def peer_joined(self, event):
        if event["sender_channel"] == self.channel_name:
            return
        await self.send(
            text_data=json.dumps(
                {
                    "type": "peer_joined",
                    "user_id": event["user_id"],
                    "username": event["username"],
                }
            )
        )

    async def peer_left(self, event):
        if event["sender_channel"] == self.channel_name:
            return
        await self.send(
            text_data=json.dumps(
                {
                    "type": "peer_left",
                    "user_id": event["user_id"],
                    "username": event["username"],
                }
            )
        )

    async def webrtc_signal(self, event):
        if event["sender_channel"] == self.channel_name:
            return
        target_peer_id = event.get("target_peer_id")
        if target_peer_id is not None and str(target_peer_id) != str(self.user.id):
            return

        await self.send(
            text_data=json.dumps(
                {
                    "type": "webrtc_signal",
                    "action": event["action"],
                    "data": event["data"],
                    "sender_id": event["sender_id"],
                    "sender_username": event["sender_username"],
                    "user_id": event["sender_id"],
                }
            )
        )

    async def fallback_relay(self, event):
        if event["sender_channel"] == self.channel_name:
            return
        target_peer_id = event.get("target_peer_id")
        if target_peer_id is not None and str(target_peer_id) != str(self.user.id):
            return

        await self.send(
            text_data=json.dumps(
                {
                    "type": "fallback_relay",
                    "action": event["action"],
                    "data": event["data"],
                    "sender_id": event["sender_id"],
                    "sender_username": event["sender_username"],
                }
            )
        )
