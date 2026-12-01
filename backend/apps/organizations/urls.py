from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .sso_views import (
    OrganizationSSOConfigView,
    OrganizationSSOLinkConfirmView,
    OrganizationSSOLinkView,
)
from .views import (
    OrganizationInvitationAcceptView,
    OrganizationInvitationDeclineView,
    OrganizationInvitationVerifyView,
    OrganizationInvitationViewSet,
    OrganizationMembershipViewSet,
    OrganizationViewSet,
)

router = DefaultRouter()
router.register(r"", OrganizationViewSet, basename="organization")

membership_list = OrganizationMembershipViewSet.as_view(
    {"get": "list", "post": "create"}
)
membership_detail = OrganizationMembershipViewSet.as_view(
    {"get": "retrieve", "patch": "partial_update", "put": "update", "delete": "destroy"}
)

invitation_list = OrganizationInvitationViewSet.as_view(
    {"get": "list", "post": "create"}
)
invitation_detail = OrganizationInvitationViewSet.as_view(
    {"get": "retrieve", "delete": "destroy"}
)
invitation_resend = OrganizationInvitationViewSet.as_view(
    {"post": "resend"}
)
invitation_cancel = OrganizationInvitationViewSet.as_view(
    {"post": "cancel"}
)

urlpatterns = [
    path(
        "invitations/verify/",
        OrganizationInvitationVerifyView.as_view(),
        name="organization-invitation-verify",
    ),
    path(
        "invitations/accept/",
        OrganizationInvitationAcceptView.as_view(),
        name="organization-invitation-accept",
    ),
    path(
        "invitations/decline/",
        OrganizationInvitationDeclineView.as_view(),
        name="organization-invitation-decline",
    ),
    path(
        "<int:organization_pk>/invitations/",
        invitation_list,
        name="organization-invitations-list",
    ),
    path(
        "<int:organization_pk>/invitations/<int:pk>/",
        invitation_detail,
        name="organization-invitations-detail",
    ),
    path(
        "<int:organization_pk>/invitations/<int:pk>/resend/",
        invitation_resend,
        name="organization-invitations-resend",
    ),
    path(
        "<int:organization_pk>/invitations/<int:pk>/cancel/",
        invitation_cancel,
        name="organization-invitations-cancel",
    ),
    path(
        "<int:organization_pk>/members/",
        membership_list,
        name="organization-members-list",
    ),
    path(
        "<int:organization_pk>/members/<int:pk>/",
        membership_detail,
        name="organization-members-detail",
    ),
    path(
        "<int:organization_pk>/sso/",
        OrganizationSSOConfigView.as_view(),
        name="organization-sso-config",
    ),
    path(
        "<int:organization_pk>/sso/link/",
        OrganizationSSOLinkView.as_view(),
        name="organization-sso-link",
    ),
    path(
        "<int:organization_pk>/sso/link/confirm/",
        OrganizationSSOLinkConfirmView.as_view(),
        name="organization-sso-link-confirm",
    ),
    path("", include(router.urls)),
]
