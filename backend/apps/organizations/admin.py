from django.contrib import admin

from .models import (
    Organization,
    OrganizationAuditLog,
    OrganizationInvitation,
    OrganizationMembership,
)


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_enterprise", "schema_name")
    search_fields = ("name", "slug")


@admin.register(OrganizationMembership)
class OrganizationMembershipAdmin(admin.ModelAdmin):
    list_display = ("organization", "user", "role", "joined_at")
    list_filter = ("role", "organization")
    search_fields = ("user__username", "user__email", "organization__name")


@admin.register(OrganizationInvitation)
class OrganizationInvitationAdmin(admin.ModelAdmin):
    list_display = (
        "organization",
        "email",
        "role",
        "status",
        "invited_by",
        "expires_at",
        "created_at",
    )
    list_filter = ("status", "role", "organization")
    search_fields = ("email", "organization__name", "invited_by__username")
    readonly_fields = ("token", "created_at", "updated_at", "accepted_at")


@admin.register(OrganizationAuditLog)
class OrganizationAuditLogAdmin(admin.ModelAdmin):
    list_display = (
        "organization_name",
        "action",
        "actor",
        "created_at",
    )
    list_filter = ("action",)
    search_fields = ("organization_name", "actor__username")
    readonly_fields = ("created_at",)

