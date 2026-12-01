from django.urls import re_path

from . import consumers

websocket_urlpatterns = [
    re_path(
        r"^ws/study-groups/(?P<group_id>[^/]+)/webrtc/$",
        consumers.StudyGroupWebRTCConsumer.as_asgi(),
    ),
    re_path(
        r"^ws/study-groups/(?P<group_id>[^/]+)/?$",
        consumers.StudyGroupSessionConsumer.as_asgi(),
    ),
    re_path(
        r"^ws/study/(?P<room_id>[^/]+)/?$",
        consumers.StudyGroupSessionConsumer.as_asgi(),
    ),
]
