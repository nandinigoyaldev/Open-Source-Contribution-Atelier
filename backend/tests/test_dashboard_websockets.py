import pytest
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model

User = get_user_model()

from config.asgi import application


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_active_peer_websocket_update():
    user = await User.objects.acreate(username="test_user", password="password")
    from rest_framework_simplejwt.tokens import AccessToken

    token = str(AccessToken.for_user(user))

    communicator = WebsocketCommunicator(
        application,
        f"/ws/active-peers/?token={token}",
        headers=[(b"origin", b"http://localhost")],
    )
    connected, subprotocol = await communicator.connect()
    assert connected

    channel_layer = get_channel_layer()
    await channel_layer.group_send(
        "active_peers",
        {
            "type": "active_peer_update",
            "event": "peer_joined",
            "user_id": user.id,
            "username": user.username,
            "room_id": "submission_1",
        },
    )

    response = await communicator.receive_json_from(timeout=2)
    assert response["type"] == "active_peer_update"
    assert response["event"] == "peer_joined"
    assert response["user_id"] == user.id
    assert response["username"] == user.username
    assert response["room_id"] == "submission_1"

    await communicator.disconnect()
