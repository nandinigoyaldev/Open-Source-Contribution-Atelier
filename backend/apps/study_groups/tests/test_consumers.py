# pyright: reportAttributeAccessIssue=false
import pytest
from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.tokens import AccessToken

from apps.study_groups.models import GroupMembership, StudyGroup
from config.asgi import application

User = get_user_model()


@database_sync_to_async
def create_user(username):
    return User.objects.create_user(username=username, password="testpassword123")


@database_sync_to_async
def create_study_group(owner, visibility=StudyGroup.Visibility.PUBLIC):
    group = StudyGroup.objects.create(
        name="Python Learners",
        slug="python-learners",
        owner=owner,
        visibility=visibility,
    )
    GroupMembership.objects.create(
        group=group,
        user=owner,
        role=GroupMembership.Role.OWNER,
        status=GroupMembership.Status.ACTIVE,
    )
    return group


@database_sync_to_async
def add_member(group, user):
    return GroupMembership.objects.create(
        group=group,
        user=user,
        role=GroupMembership.Role.MEMBER,
        status=GroupMembership.Status.ACTIVE,
    )


@pytest.fixture
def auth_user(db):
    return User.objects.create_user(username="student1", password="testpassword123")


@pytest.fixture
def token(auth_user):
    return str(AccessToken.for_user(auth_user))


@pytest.mark.django_db(transaction=True)
@pytest.mark.asyncio
class TestStudyGroupWebRTCConsumer:
    async def test_unauthenticated_connection(self):
        headers = [(b"origin", b"http://localhost")]
        communicator = WebsocketCommunicator(
            application, "/ws/study-groups/python-learners/webrtc/", headers=headers
        )
        connected, close_code = await communicator.connect()
        assert not connected
        assert close_code == 4001
        await communicator.disconnect()

    async def test_authenticated_connection(self, auth_user, token):
        group = await create_study_group(auth_user)
        headers = [(b"origin", b"http://localhost")]
        communicator = WebsocketCommunicator(
            application,
            f"/ws/study-groups/{group.slug}/webrtc/?token={token}",
            headers=headers,
        )
        connected, _ = await communicator.connect()
        assert connected
        await communicator.disconnect()

    async def test_non_member_private_group_rejected(self, auth_user, token):
        owner = await create_user("owner_user")
        group = await create_study_group(
            owner, visibility=StudyGroup.Visibility.PRIVATE
        )
        headers = [(b"origin", b"http://localhost")]

        communicator = WebsocketCommunicator(
            application,
            f"/ws/study-groups/{group.slug}/webrtc/?token={token}",
            headers=headers,
        )
        connected, close_code = await communicator.connect()
        assert not connected
        assert close_code == 4003
        await communicator.disconnect()

    async def test_peer_joined_and_left(self, auth_user, token):
        group = await create_study_group(auth_user)
        user2 = await create_user("student2")
        await add_member(group, user2)
        token2 = str(AccessToken.for_user(user2))
        headers = [(b"origin", b"http://localhost")]

        comm1 = WebsocketCommunicator(
            application,
            f"/ws/study-groups/{group.slug}/webrtc/?token={token}",
            headers=headers,
        )
        connected1, _ = await comm1.connect()
        assert connected1

        comm2 = WebsocketCommunicator(
            application,
            f"/ws/study-groups/{group.slug}/webrtc/?token={token2}",
            headers=headers,
        )
        connected2, _ = await comm2.connect()
        assert connected2

        response = await comm1.receive_json_from()
        assert response["type"] == "peer_joined"
        assert response["username"] == "student2"
        assert response["user_id"] == user2.id

        await comm2.disconnect()

        response2 = await comm1.receive_json_from()
        assert response2["type"] == "peer_left"
        assert response2["username"] == "student2"
        assert response2["user_id"] == user2.id

        await comm1.disconnect()

    async def test_webrtc_signaling_and_relay(self, auth_user, token):
        group = await create_study_group(auth_user)
        user2 = await create_user("student3")
        await add_member(group, user2)
        token2 = str(AccessToken.for_user(user2))
        headers = [(b"origin", b"http://localhost")]

        comm1 = WebsocketCommunicator(
            application,
            f"/ws/study-groups/{group.slug}/webrtc/?token={token}",
            headers=headers,
        )
        await comm1.connect()

        comm2 = WebsocketCommunicator(
            application,
            f"/ws/study-groups/{group.slug}/webrtc/?token={token2}",
            headers=headers,
        )
        await comm2.connect()
        await comm1.receive_json_from()

        # User 1 sends targeted SDP offer
        await comm1.send_json_to(
            {
                "action": "offer",
                "target_peer_id": user2.id,
                "data": {"sdp": "v=0\r\no=...", "type": "offer"},
            }
        )

        response = await comm2.receive_json_from()
        assert response["type"] == "webrtc_signal"
        assert response["action"] == "offer"
        assert response["sender_id"] == auth_user.id
        assert response["data"]["type"] == "offer"

        # User 2 sends fallback relay cursor data
        await comm2.send_json_to(
            {
                "action": "cursor",
                "target_peer_id": auth_user.id,
                "data": {"lineNumber": 15, "column": 8},
            }
        )

        relay_response = await comm1.receive_json_from()
        assert relay_response["type"] == "fallback_relay"
        assert relay_response["action"] == "cursor"
        assert relay_response["sender_id"] == user2.id
        assert relay_response["data"] == {"lineNumber": 15, "column": 8}

        # Verify non-dict JSON is rejected safely without crashing consumer
        await comm1.send_json_to(["invalid", "array"])

        await comm1.disconnect()
        await comm2.disconnect()
