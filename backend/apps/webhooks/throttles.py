from typing import cast

from apps.core.throttling import SlidingWindowThrottle

DEFAULT_REPLAY_RATE = "10/minute"


class WebhookReplayRateThrottle(SlidingWindowThrottle):
    """
    Per-user limit on the admin replay endpoint.

    The rate limit middleware skips every ``/api/webhooks/`` path, so this view
    throttle is what limits replays. A batch counts as one request and its size
    is capped separately (``replay.MAX_BATCH``), so one admin cannot flood a
    consumer. Set the rate with ``webhook_replay`` in ``DEFAULT_THROTTLE_RATES``
    (``RATE_WEBHOOK_REPLAY`` in the environment); without it the default above
    applies.
    """

    scope = "webhook_replay"

    def get_rate(self):
        rates = cast(dict, self.THROTTLE_RATES)
        return rates.get(self.scope) or DEFAULT_REPLAY_RATE

    def get_cache_key(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return None
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}
