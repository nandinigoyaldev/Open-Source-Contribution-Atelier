from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import models


class SubscriptionPlan(models.Model):
    name = models.CharField(max_length=100)
    stripe_price_id = models.CharField(max_length=100, unique=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    features = models.JSONField(default=list)

    def __str__(self):
        return self.name


class CustomerSubscription(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="subscription",
        null=True,
        blank=True,
    )
    # If organizations exist, we can optionally link it here as well
    # organization = models.OneToOneField('organizations.Organization', on_delete=models.CASCADE, null=True, blank=True)

    stripe_customer_id = models.CharField(max_length=100, unique=True)
    stripe_subscription_id = models.CharField(
        max_length=100, unique=True, null=True, blank=True
    )
    plan = models.ForeignKey(
        SubscriptionPlan, on_delete=models.SET_NULL, null=True, blank=True
    )
    active = models.BooleanField(default=False)
    status = models.CharField(max_length=50, default="inactive")
    current_period_end = models.DateTimeField(null=True, blank=True)
    payment_failed_at = models.DateTimeField(null=True, blank=True)
    # Stripe `created` time of the newest event applied to the subscription this
    # row follows. Older events go in the StripeEvent ledger but change nothing.
    last_event_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Subscription for {self.user}"


class OrganizationSponsor(models.Model):
    name = models.CharField(max_length=255)
    website = models.URLField(blank=True, null=True)
    stripe_account_id = models.CharField(max_length=100, blank=True, null=True)

    def __str__(self):
        return self.name


class Bounty(models.Model):
    sponsor = models.ForeignKey(
        OrganizationSponsor, on_delete=models.CASCADE, related_name="bounties"
    )
    title = models.CharField(max_length=255)
    description = models.TextField()
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="USD")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.title} - {self.amount} {self.currency}"


class BountyClaim(models.Model):
    bounty = models.ForeignKey(Bounty, on_delete=models.CASCADE, related_name="claims")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bounty_claims"
    )
    is_approved = models.BooleanField(default=False)
    payout_id = models.CharField(
        max_length=100, blank=True, null=True, help_text="Stripe transfer/payout ID"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Claim by {self.user} for {self.bounty}"


class Invoice(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="invoices"
    )
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoices",
    )
    stripe_invoice_id = models.CharField(
        max_length=100, unique=True, null=True, blank=True
    )
    invoice_number = models.CharField(max_length=100, blank=True, default="")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="USD")
    status = models.CharField(
        max_length=50
    )  # e.g., 'paid', 'open', 'uncollectible', 'void'
    due_date = models.DateTimeField(null=True, blank=True)
    subtotal = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    tax_amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0.00")
    )
    tax_rate = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    tax_details = models.JSONField(default=list, blank=True)
    line_items = models.JSONField(default=list, blank=True)
    customer_details = models.JSONField(default=dict, blank=True)
    pdf_file = models.FileField(upload_to="invoices/", null=True, blank=True)
    pdf_version_hash = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def display_number(self) -> str:
        inv: Any = self
        if inv.invoice_number:
            return str(inv.invoice_number)
        if inv.stripe_invoice_id:
            return str(inv.stripe_invoice_id)
        return f"inv_local_{inv.pk}"

    def _resolve_initial_organization_id(self):
        inv: Any = self
        if not inv.user_id:
            return None
        try:
            profile = inv.user.user_profile
        except Exception:
            profile = None
        if profile is not None and profile.organization_id is not None:
            return profile.organization_id

        from apps.organizations.models import OrganizationMembership

        memberships: Any = OrganizationMembership._default_manager
        org_ids = list(
            memberships.filter(user_id=inv.user_id)
            .values_list("organization_id", flat=True)
            .distinct()[:2]
        )
        if len(org_ids) == 1:
            return org_ids[0]
        return None

    def save(self, *args, **kwargs):
        inv: Any = self
        if self._state.adding and inv.organization_id is None and inv.user_id:
            inv.organization_id = self._resolve_initial_organization_id()
        super().save(*args, **kwargs)

    def __str__(self):
        inv: Any = self
        return f"Invoice {inv.invoice_number or inv.stripe_invoice_id or inv.id} - {self.amount}"


class Payment(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="payments"
    )
    stripe_charge_id = models.CharField(max_length=100, unique=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="USD")
    status = models.CharField(max_length=50)  # e.g., 'succeeded', 'failed', 'pending'
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Payment {self.stripe_charge_id} - {self.amount} {self.currency}"


class StripeEvent(models.Model):
    """
    One row per Stripe event handled by the webhook.

    The row is written in the same transaction as whatever the event changes, so
    a crash leaves neither and Stripe's retry starts clean. The unique event_id
    is what stops a second delivery from applying anything.
    """

    OUTCOME_APPLIED = "applied"
    OUTCOME_STALE = "stale"
    OUTCOME_UNMATCHED = "unmatched"
    OUTCOME_IGNORED = "ignored"
    OUTCOME_CHOICES = [
        (OUTCOME_APPLIED, "Applied"),
        (OUTCOME_STALE, "Stale: older than the saved state"),
        (OUTCOME_UNMATCHED, "Unmatched: no local subscription for it"),
        (OUTCOME_IGNORED, "Ignored: event type is not handled"),
    ]

    event_id = models.CharField(max_length=255, unique=True)
    event_type = models.CharField(max_length=100, db_index=True)
    object_id = models.CharField(max_length=255, blank=True)
    customer_id = models.CharField(max_length=255, blank=True)
    event_created_at = models.DateTimeField()
    outcome = models.CharField(
        max_length=20, choices=OUTCOME_CHOICES, default=OUTCOME_IGNORED
    )
    processed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-event_created_at"]
        indexes = [models.Index(fields=["outcome", "event_created_at"])]

    def __str__(self):
        return f"{self.event_id} ({self.event_type}): {self.outcome}"
