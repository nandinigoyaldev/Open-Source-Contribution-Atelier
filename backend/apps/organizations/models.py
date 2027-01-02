import logging

from django.conf import settings
from django.db import models

from apps.core.fields import EncryptedCharField

logger = logging.getLogger(__name__)


class Organization(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True, null=True, blank=True)
    description = models.TextField(blank=True)
    is_enterprise = models.BooleanField(default=False)
    schema_name = models.CharField(max_length=63, unique=True, null=True, blank=True)

    def __str__(self):
        return self.name

    def get_default_schema_name(self) -> str:
        from apps.organizations.tenancy import get_tenant_schema_name

        return get_tenant_schema_name(self.slug or self.name)

    def save(self, *args, **kwargs):
        from django.utils.text import slugify

        is_new = self.pk is None
        if not self.slug:
            base_slug = slugify(self.name) or "org"
            slug = base_slug
            idx = 1
            while Organization.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{idx}"
                idx += 1
            self.slug = slug

        if self.is_enterprise and not self.schema_name:
            self.schema_name = self.get_default_schema_name()

        super().save(*args, **kwargs)

        if self.is_enterprise and self.schema_name:
            from apps.organizations.tenancy import (
                create_tenant_schema,
                migrate_tenant_schema,
            )

            create_tenant_schema(self.schema_name)
            if is_new or kwargs.get("force_migrate", False):
                migrate_tenant_schema(self.schema_name)


class OrganizationMembership(models.Model):
    """
    Links a user to an organization with a specific role. This is the
    source of truth for organization access control — OrganizationViewSet
    scopes its queryset and permissions off this model rather than off
    Organization directly.
    """

    ROLE_OWNER = "owner"
    ROLE_ADMIN = "admin"
    ROLE_MEMBER = "member"

    ROLE_CHOICES = [
        (ROLE_OWNER, "Owner"),
        (ROLE_ADMIN, "Admin"),
        (ROLE_MEMBER, "Member"),
    ]

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="memberships"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="organization_memberships",
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_MEMBER)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("organization", "user")
        ordering = ["-role", "joined_at"]

    def __str__(self):
        return f"{self.user} @ {self.organization} ({self.role})"

    @property
    def is_admin_or_owner(self):
        return self.role in (self.ROLE_OWNER, self.ROLE_ADMIN)


class OrganizationAuditLog(models.Model):
    """
    Append-only audit trail of changes made to an organization
    (creation, updates, membership/role changes, deletion).
    """

    ACTION_CREATED = "created"
    ACTION_UPDATED = "updated"
    ACTION_DELETED = "deleted"
    ACTION_MEMBER_ADDED = "member_added"
    ACTION_MEMBER_REMOVED = "member_removed"
    ACTION_MEMBER_ROLE_CHANGED = "member_role_changed"
    ACTION_INVITATION_CREATED = "invitation_created"
    ACTION_INVITATION_ACCEPTED = "invitation_accepted"
    ACTION_INVITATION_DECLINED = "invitation_declined"
    ACTION_INVITATION_CANCELLED = "invitation_cancelled"
    ACTION_INVITATION_RESENT = "invitation_resent"

    ACTION_CHOICES = [
        (ACTION_CREATED, "Created"),
        (ACTION_UPDATED, "Updated"),
        (ACTION_DELETED, "Deleted"),
        (ACTION_MEMBER_ADDED, "Member added"),
        (ACTION_MEMBER_REMOVED, "Member removed"),
        (ACTION_MEMBER_ROLE_CHANGED, "Member role changed"),
        (ACTION_INVITATION_CREATED, "Invitation created"),
        (ACTION_INVITATION_ACCEPTED, "Invitation accepted"),
        (ACTION_INVITATION_DECLINED, "Invitation declined"),
        (ACTION_INVITATION_CANCELLED, "Invitation cancelled"),
        (ACTION_INVITATION_RESENT, "Invitation resent"),
    ]

    # Nullable + no related_name back-reference cleanup needed on delete:
    # we intentionally keep the audit trail even after the org is gone,
    # so we store the org id/name as plain fields rather than a hard FK
    # that would cascade-delete the log along with the organization.
    organization_id = models.IntegerField(db_index=True)
    organization_name = models.CharField(max_length=100)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="organization_audit_actions",
    )
    action = models.CharField(max_length=30, choices=ACTION_CHOICES)
    changes = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action} on {self.organization_name} by {self.actor}"


class OrganizationOIDCProvider(models.Model):
    """
    OpenID Connect identity provider that a managed organization signs in with.

    One provider per organization. The client secret is encrypted at rest with
    the field-level key (``FIELD_ENCRYPTION_KEY``), is write-only in the API and
    is never logged. Leave it empty for a public client that relies on PKCE only.
    """

    organization = models.OneToOneField(
        Organization, on_delete=models.CASCADE, related_name="oidc_provider"
    )
    # Exact ``issuer`` value of the provider, e.g. https://login.example.com/realm.
    # The discovery document and every ID token must report this same string.
    issuer = models.URLField(max_length=500)
    client_id = models.CharField(max_length=255)
    client_secret = EncryptedCharField(max_length=255, blank=True, default="")
    is_enabled = models.BooleanField(
        default=False  # pyright: ignore[reportArgumentType]
    )
    # Create an account (and org membership) the first time a new person signs in
    # with a verified email on one of the organization's domains.
    auto_provision = models.BooleanField(
        default=True  # pyright: ignore[reportArgumentType]
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"OIDC provider for {self.organization} ({self.issuer})"


class OrganizationSSODomain(models.Model):
    """
    Email domain routed to an organization's OIDC provider. A domain can belong
    to one organization only, so routing is never ambiguous.
    """

    provider = models.ForeignKey(
        OrganizationOIDCProvider, on_delete=models.CASCADE, related_name="domains"
    )
    domain = models.CharField(max_length=253, unique=True)

    class Meta:
        ordering = ["domain"]

    def __str__(self):
        return str(self.domain)


class OrganizationSSOIdentity(models.Model):
    """
    Link between a local user and a subject at an organization's identity
    provider. This is the only thing a returning SSO login is matched on: never
    the email address, which a provider can change or reassign.
    """

    provider = models.ForeignKey(
        OrganizationOIDCProvider, on_delete=models.CASCADE, related_name="identities"
    )
    # Issuer the subject was issued by, so pointing the provider at a different
    # issuer later cannot reuse an old link.
    # Linking again at the new issuer replaces the old row (see link_existing_user).
    issuer = models.URLField(max_length=500)
    subject = models.CharField(max_length=255)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="oidc_identities",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    last_login_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "issuer", "subject"],
                name="uniq_sso_identity_subject",
            ),
            models.UniqueConstraint(
                fields=["provider", "user"], name="uniq_sso_identity_user"
            ),
        ]

    def __str__(self):
        return f"{self.user} -> {self.subject}@{self.issuer}"


INVITATION_SALT = "apps.organizations.invitation"


class OrganizationInvitation(models.Model):
    """
    Signed, single-use invitation for a user to join an Organization with a specific role.
    Supports time-based expiration, resend/cancel lifecycle, and acceptance auditing.
    """

    STATUS_PENDING = "pending"
    STATUS_ACCEPTED = "accepted"
    STATUS_DECLINED = "declined"
    STATUS_CANCELLED = "cancelled"
    STATUS_EXPIRED = "expired"

    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_ACCEPTED, "Accepted"),
        (STATUS_DECLINED, "Declined"),
        (STATUS_CANCELLED, "Cancelled"),
        (STATUS_EXPIRED, "Expired"),
    ]

    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="invitations",
    )
    email = models.EmailField(db_index=True)
    role = models.CharField(
        max_length=20,
        choices=OrganizationMembership.ROLE_CHOICES,
        default=OrganizationMembership.ROLE_MEMBER,
    )
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sent_organization_invitations",
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        db_index=True,
    )
    token = models.CharField(
        max_length=64,
        unique=True,
        db_index=True,
        editable=False,
    )
    expires_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="accepted_organization_invitations",
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["organization", "status"], name="idx_org_inv_org_status"
            ),
            models.Index(fields=["email", "status"], name="idx_org_inv_email_status"),
        ]

    def __str__(self):
        return f"Invite for {self.email} to {self.organization.name} ({self.role}) [{self.status}]"

    @property
    def is_expired(self) -> bool:
        from django.utils import timezone

        return self.status == self.STATUS_EXPIRED or timezone.now() > self.expires_at

    @property
    def is_valid(self) -> bool:
        return self.status == self.STATUS_PENDING and not self.is_expired

    def save(self, *args, **kwargs):
        import secrets
        from datetime import timedelta

        from django.utils import timezone

        if not self.token:
            self.token = secrets.token_urlsafe(32)
        if not self.expires_at:
            expiry_days = getattr(settings, "ORGANIZATION_INVITATION_EXPIRY_DAYS", 7)
            self.expires_at = timezone.now() + timedelta(days=expiry_days)
        if self.email:
            self.email = self.email.lower().strip()
        super().save(*args, **kwargs)

    def generate_signed_token(self) -> str:
        """
        Generates a cryptographically signed payload combining invitation ID,
        token secret, org ID, and normalized email address.
        """
        from django.core import signing

        payload = {
            "invitation_id": self.id,
            "token": self.token,
            "org_id": self.organization_id,
            "email": self.email.lower(),
        }
        return signing.dumps(payload, salt=INVITATION_SALT)

    @classmethod
    def verify_and_get_invitation(cls, signed_token: str) -> "OrganizationInvitation":
        from django.core import signing
        from django.utils import timezone
        from rest_framework.exceptions import ValidationError

        try:
            payload = signing.loads(
                signed_token,
                salt=INVITATION_SALT,
            )
        except signing.SignatureExpired:
            raise ValidationError("Invitation link has expired.")
        except signing.BadSignature:
            raise ValidationError("Invalid invitation link.")

        if not isinstance(payload, dict):
            raise ValidationError("Invalid invitation payload.")

        invitation_id = payload.get("invitation_id")
        token_secret = payload.get("token")
        org_id = payload.get("org_id")

        try:
            invitation = cls.objects.select_related("organization", "invited_by").get(
                id=invitation_id,
                token=token_secret,
                organization_id=org_id,
            )
        except cls.DoesNotExist:
            raise ValidationError("Invitation not found or invalid.")

        if invitation.expires_at < timezone.now():
            if invitation.status == cls.STATUS_PENDING:
                invitation.status = cls.STATUS_EXPIRED
                invitation.save(update_fields=["status", "updated_at"])
            raise ValidationError("Invitation has expired.")

        if invitation.status == cls.STATUS_ACCEPTED:
            raise ValidationError("Invitation has already been accepted.")
        elif invitation.status == cls.STATUS_CANCELLED:
            raise ValidationError("Invitation has been cancelled.")
        elif invitation.status == cls.STATUS_DECLINED:
            raise ValidationError("Invitation has been declined.")
        elif invitation.status != cls.STATUS_PENDING:
            raise ValidationError(
                f"Invitation is no longer active ({invitation.status})."
            )

        return invitation

    def send_notification_email(self) -> bool:
        """
        Sends an email containing the single-use signed invitation link.
        """
        import os
        from urllib.parse import urlencode

        from django.conf import settings
        from django.core.mail import send_mail

        base_url = os.getenv("FRONTEND_URL") or (
            settings.CORS_ALLOWED_ORIGINS[0]
            if getattr(settings, "CORS_ALLOWED_ORIGINS", None)
            else "http://localhost:5173"
        )
        signed_token = self.generate_signed_token()
        query = urlencode({"token": signed_token})
        invitation_url = f"{base_url.rstrip('/')}/invitations/accept?{query}"

        inviter_name = (
            self.invited_by.username if self.invited_by else "An administrator"
        )
        org_name = self.organization.name
        role_display = self.get_role_display()

        subject = f"You have been invited to join {org_name} on Atelier"
        message = (
            f"Hello,\n\n"
            f"{inviter_name} has invited you to join {org_name} as a {role_display}.\n\n"
            f"To accept this invitation and join the organization, please click the link below:\n"
            f"{invitation_url}\n\n"
            f"This invitation is single-use and will expire on "
            f"{self.expires_at.strftime('%Y-%m-%d %H:%M:%S UTC')}.\n\n"
            f"If you were not expecting this invitation, you can ignore this email or decline the invite.\n"
        )
        from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@atelier.dev")

        try:
            send_mail(
                subject=subject,
                message=message,
                from_email=from_email,
                recipient_list=[self.email],
                fail_silently=False,
            )
            return True
        except Exception as exc:
            logger.warning("Failed to send invitation email to %s: %s", self.email, exc)
            return False
