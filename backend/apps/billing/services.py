import datetime
import logging
import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import stripe
from django.utils import timezone

from .models import Invoice, Payment, SubscriptionPlan
from .pdf_service import currency_decimal_places, currency_quant

logger = logging.getLogger(__name__)

ENTITLED_STATUSES = ("active", "trialing")


def from_stripe_timestamp(timestamp):
    return datetime.datetime.fromtimestamp(timestamp, tz=datetime.timezone.utc)


def _first_item(subscription):
    items = subscription.get("items") or {}
    return (items.get("data") or [{}])[0]


def subscription_period_end(subscription):
    """
    Current period end of a Stripe subscription dict. Newer API versions moved
    current_period_end from the subscription onto its items.
    """
    timestamp = subscription.get("current_period_end") or _first_item(subscription).get(
        "current_period_end"
    )
    return from_stripe_timestamp(timestamp) if timestamp else None


def subscription_state(subscription):
    """
    The CustomerSubscription fields a Stripe subscription dict decides. The webhook
    applies these and reconcile_billing compares against them, so both agree.
    """
    status = subscription.get("status")
    state = {"status": status, "active": status in ENTITLED_STATUSES}

    period_end = subscription_period_end(subscription)
    if period_end:
        state["current_period_end"] = period_end

    price_id = (_first_item(subscription).get("price") or {}).get("id")
    if price_id:
        plan = SubscriptionPlan._default_manager.filter(
            stripe_price_id=price_id
        ).first()
        if plan:
            state["plan"] = plan

    if status == "active":
        state["payment_failed_at"] = None
    return state


def stripe_amount_to_decimal(value, currency="USD"):
    """Convert Stripe minor-unit integer amount using the currency's decimal places."""
    if value is None:
        return None
    places = currency_decimal_places(currency)
    divisor = Decimal("10") ** places
    return (Decimal(str(value)) / divisor).quantize(currency_quant(currency))


def _cents_to_decimal(value):
    return stripe_amount_to_decimal(value, "USD")


class InvoiceLinePaginationError(RuntimeError):
    """Raised when fetching paginated Stripe invoice line items fails."""


def _fetch_all_invoice_lines(invoice):
    """Return all Stripe invoice line items, fetching extra pages only when has_more is set."""
    lines_obj = invoice.get("lines")
    if not isinstance(lines_obj, dict):
        return []
    lines = list(lines_obj.get("data") or [])
    has_more = bool(lines_obj.get("has_more"))
    invoice_id = invoice.get("id")
    if not has_more:
        return lines
    if not invoice_id or not lines:
        raise InvoiceLinePaginationError(
            f"Cannot paginate line items for invoice {invoice_id or '<unknown>'}: missing invoice id or initial cursor"
        )

    last_id = lines[-1].get("id") if isinstance(lines[-1], dict) else None
    if not last_id:
        raise InvoiceLinePaginationError(
            f"Cannot paginate line items for invoice {invoice_id}: missing line cursor id"
        )

    max_pages = 50
    pages = 0
    while has_more and last_id and pages < max_pages:
        pages += 1
        try:
            page = stripe.Invoice.list_lines(
                invoice_id,
                starting_after=last_id,
                limit=100,
            )
            page_dict = (
                page.to_dict()
                if hasattr(page, "to_dict")
                else (dict(page) if isinstance(page, dict) else {})
            )
        except Exception as exc:
            logger.warning(
                "Failed to fetch paginated line items for invoice %s: %s",
                invoice_id,
                exc,
            )
            raise InvoiceLinePaginationError(
                f"Failed to fetch paginated line items for invoice {invoice_id}"
            ) from exc

        raw_page_data: Any = page_dict.get("data") or []
        page_data = (
            list(raw_page_data) if isinstance(raw_page_data, (list, tuple)) else []
        )
        has_more = bool(page_dict.get("has_more"))
        if not page_data:
            if has_more:
                raise InvoiceLinePaginationError(
                    f"Stripe returned an empty line-item page with has_more=True for invoice {invoice_id}"
                )
            break
        lines.extend(page_data)
        next_last_id = (
            page_data[-1].get("id") if isinstance(page_data[-1], dict) else None
        )
        if has_more and (not next_last_id or next_last_id == last_id):
            raise InvoiceLinePaginationError(
                f"Stripe pagination cursor stalled for invoice {invoice_id}"
            )
        if not next_last_id or next_last_id == last_id:
            break
        last_id = next_last_id

    if has_more:
        raise InvoiceLinePaginationError(
            f"Exceeded max pagination pages while fetching line items for invoice {invoice_id}"
        )

    return lines


def _resolve_durable_invoice_organization_id(sub, invoice):
    """
    Resolve the billed organization from durable billing records only
    (Stripe invoice/subscription metadata or subscription.organization_id).
    Never derive from mutable user profile/membership state during webhook retries.
    """
    metadata_sources = [invoice.get("metadata")]
    sub_details = invoice.get("subscription_details")
    if isinstance(sub_details, dict):
        metadata_sources.append(sub_details.get("metadata"))
    parent = invoice.get("parent")
    if isinstance(parent, dict) and isinstance(
        parent.get("subscription_details"), dict
    ):
        metadata_sources.append(parent["subscription_details"].get("metadata"))

    for meta in metadata_sources:
        if not isinstance(meta, dict):
            continue
        raw_org = meta.get("organization_id")
        if raw_org in (None, ""):
            continue
        try:
            org_id = int(raw_org)
        except (TypeError, ValueError):
            continue
        from apps.organizations.models import Organization

        orgs_mgr: Any = Organization._default_manager
        if orgs_mgr.filter(pk=org_id).exists():
            return org_id

    sub_org_id = getattr(sub, "organization_id", None) if sub is not None else None
    return sub_org_id


def extract_stripe_invoice_metadata(sub, invoice):
    """Extract optional structured billing metadata from a Stripe invoice dict."""
    currency = (invoice.get("currency") or "usd").upper()[:3]
    invoice_number = str(invoice.get("number") or "")[:100]
    due_ts = invoice.get("due_date")
    due_date = from_stripe_timestamp(due_ts) if due_ts else None

    tax_details = []
    raw_total_taxes = invoice.get("total_taxes")
    using_total_taxes = raw_total_taxes is not None
    tax_entries = (
        raw_total_taxes
        if using_total_taxes
        else (invoice.get("total_tax_amounts") or [])
    )
    for tax_entry in tax_entries:
        if not isinstance(tax_entry, dict):
            continue
        if (
            using_total_taxes
            and tax_entry.get("type")
            and tax_entry.get("type") != "tax_rate_details"
        ):
            continue
        tax_rate_obj = tax_entry.get("tax_rate")
        if tax_rate_obj is None and isinstance(tax_entry.get("tax_rate_details"), dict):
            tax_rate_obj = tax_entry["tax_rate_details"].get("tax_rate")
        if isinstance(tax_rate_obj, dict):
            name = tax_rate_obj.get("display_name") or "Tax"
            percentage = tax_rate_obj.get("percentage")
        else:
            name = tax_entry.get("name") or "Tax"
            percentage = tax_entry.get("rate")
        tax_amt = stripe_amount_to_decimal(
            tax_entry.get("amount", 0), currency
        ) or Decimal("0").quantize(currency_quant(currency))
        tax_details.append(
            {
                "name": str(name),
                "rate": str(percentage) if percentage is not None else None,
                "amount": str(tax_amt),
            }
        )

    zero_money = Decimal("0").quantize(currency_quant(currency))
    raw_tax = stripe_amount_to_decimal(invoice.get("tax"), currency)
    if raw_tax is not None:
        tax_amount = raw_tax
    elif tax_details:
        tax_amount = sum((Decimal(item["amount"]) for item in tax_details), zero_money)
    else:
        tax_amount = zero_money

    tax_rate = None
    if len(tax_details) == 1 and tax_details[0].get("rate") is not None:
        tax_rate = Decimal(str(tax_details[0]["rate"]))

    raw_subtotal = invoice.get("subtotal_excluding_tax")
    if raw_subtotal is None:
        raw_subtotal = invoice.get("subtotal")
    subtotal = stripe_amount_to_decimal(raw_subtotal, currency)
    total_amount = stripe_amount_to_decimal(invoice.get("total"), currency)

    line_items = []
    lines = _fetch_all_invoice_lines(invoice)
    for line in lines:
        if not isinstance(line, dict):
            continue
        qty = line.get("quantity")
        if qty is None or qty <= 0:
            qty = 1
        line_total = (
            stripe_amount_to_decimal(line.get("amount", 0), currency) or zero_money
        )
        price_obj = line.get("price") or {}
        unit_cents = (
            price_obj.get("unit_amount") if isinstance(price_obj, dict) else None
        )
        if unit_cents is None:
            unit_cents = line.get("unit_amount_excluding_tax")
        if unit_cents is not None:
            unit_price = stripe_amount_to_decimal(unit_cents, currency) or zero_money
        else:
            unit_price = (line_total / Decimal(str(qty))).quantize(
                currency_quant(currency)
            )
        description = line.get("description") or (
            sub.plan.name if sub and getattr(sub, "plan", None) else "Subscription"
        )
        line_items.append(
            {
                "description": str(description),
                "quantity": qty,
                "unit_price": str(unit_price),
                "total": str(line_total),
            }
        )

    customer_details = {}
    if invoice.get("customer_name"):
        customer_details["name"] = str(invoice["customer_name"])
    if invoice.get("customer_email"):
        customer_details["email"] = str(invoice["customer_email"])
    if isinstance(invoice.get("customer_address"), dict):
        customer_details["address"] = invoice["customer_address"]

    org_id = _resolve_durable_invoice_organization_id(sub, invoice)
    return {
        "organization_id": org_id,
        "invoice_number": invoice_number,
        "currency": currency,
        "due_date": due_date,
        "subtotal": subtotal,
        "total_amount": total_amount,
        "tax_amount": tax_amount,
        "tax_rate": tax_rate,
        "tax_details": tax_details,
        "line_items": line_items,
        "customer_details": customer_details,
    }


def record_paid_invoice(sub, invoice):
    """
    Save a paid Stripe invoice dict for the subscription's user. A row left "open"
    by a failed attempt is settled. Returns the Invoice id when this call is what
    made it paid, so the caller can queue the PDF after commit, else None.
    """
    invoice_id = invoice.get("id")
    existing = (
        Invoice._default_manager.filter(stripe_invoice_id=invoice_id)
        .only("pk", "status")
        .first()
    )
    if existing is not None and existing.status == "paid":
        return None

    currency = (invoice.get("currency") or "usd").upper()[:3]
    amount_paid = stripe_amount_to_decimal(invoice.get("amount_paid", 0), currency)
    charge_id = invoice.get("charge")
    meta = extract_stripe_invoice_metadata(sub, invoice)

    invoice_obj, created = Invoice._default_manager.get_or_create(
        stripe_invoice_id=invoice_id,
        defaults={
            "user": sub.user,
            "amount": amount_paid,
            "status": "paid",
            **meta,
        },
    )
    if not created:
        if invoice_obj.status == "paid":
            return None
        invoice_obj.status = "paid"
        invoice_obj.amount = amount_paid
        update_fields = ["status", "amount"]
        for field, value in meta.items():
            # Preserve the originally billed organization during settlement.
            if field == "organization_id":
                continue
            if value not in (None, "", [], {}):
                setattr(invoice_obj, field, value)
                update_fields.append(field)
        invoice_obj.save(update_fields=update_fields)

    Payment._default_manager.get_or_create(
        stripe_charge_id=charge_id or f"ch_mock_{invoice_id}",
        defaults={
            "user": sub.user,
            "amount": amount_paid,
            "currency": currency,
            "status": "succeeded",
        },
    )
    return invoice_obj.pk


def payout_bounty(user, bounty):
    """
    Simulates a Stripe Connect transfer to the user's account upon challenge completion.
    In a real application, this would use stripe.Transfer.create(...)
    """
    from .models import BountyClaim

    # Check if a claim already exists
    claim, created = BountyClaim.objects.get_or_create(
        bounty=bounty, user=user, defaults={"is_approved": True}
    )

    if not created and claim.is_approved:
        # Already paid out
        return claim

    claim.is_approved = True
    claim.payout_id = f"pi_mock_{uuid.uuid4().hex[:16]}"
    claim.save()

    # Deduct amount from sponsor or mark bounty as fulfilled based on logic
    bounty.is_active = False
    bounty.save()

    return claim


def calculate_proration(
    current_plan_price: Decimal,
    new_plan_price: Decimal,
    period_start: datetime.datetime,
    period_end: datetime.datetime,
    change_at: datetime.datetime | None = None,
    *,
    cancel_immediately: bool = False,
) -> dict:
    """
    Compute prorated credit, charge, and net amount for a mid-cycle plan change
    or immediate cancellation.

    Positive ``net_amount`` is an amount due from the customer (upgrade);
    negative ``net_amount`` is a credit/refund owed to the customer (downgrade
    or immediate cancellation).
    """
    if period_end <= period_start:
        raise ValueError("period_end must be after period_start")

    effective_at = change_at if change_at is not None else timezone.now()
    if effective_at < period_start:
        effective_at = period_start
    elif effective_at > period_end:
        effective_at = period_end

    total_seconds = Decimal(str((period_end - period_start).total_seconds()))
    remaining_seconds = Decimal(str((period_end - effective_at).total_seconds()))
    remaining_ratio = remaining_seconds / total_seconds

    current_price = Decimal(str(current_plan_price))
    target_price = (
        Decimal("0.00") if cancel_immediately else Decimal(str(new_plan_price))
    )

    unused_credit = (current_price * remaining_seconds / total_seconds).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    new_charge = (target_price * remaining_seconds / total_seconds).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    net_amount = (new_charge - unused_credit).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    return {
        "unused_credit": unused_credit,
        "new_charge": new_charge,
        "net_amount": net_amount,
        "remaining_ratio": remaining_ratio,
        "effective_at": effective_at,
    }
