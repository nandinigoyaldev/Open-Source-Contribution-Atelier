from __future__ import annotations

import datetime
import hashlib
import json
import logging
import re
import threading
import weakref
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from io import BytesIO
from typing import Any, Optional
from xml.sax.saxutils import escape

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ObjectDoesNotExist
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage, default_storage
from django.db import transaction
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import Invoice

logger = logging.getLogger(__name__)

PDF_TEMPLATE_VERSION = "3"
MONEY_QUANT = Decimal("0.01")

# Stripe minor-unit contract:
# https://docs.stripe.com/currencies#zero-decimal
ZERO_DECIMAL_CURRENCIES = frozenset(
    {
        "BIF",
        "CLP",
        "DJF",
        "GNF",
        "JPY",
        "KMF",
        "KRW",
        "MGA",
        "PYG",
        "RWF",
        "UGX",
        "VND",
        "VUV",
        "XAF",
        "XOF",
        "XPF",
    }
)
THREE_DECIMAL_CURRENCIES = frozenset({"BHD", "JOD", "KWD", "OMR", "TND"})


def currency_decimal_places(currency: Optional[str]) -> int:
    code = (currency or "USD").strip().upper()
    if code in ZERO_DECIMAL_CURRENCIES:
        return 0
    if code in THREE_DECIMAL_CURRENCIES:
        return 3
    return 2


def currency_quant(currency: Optional[str]) -> Decimal:
    places = currency_decimal_places(currency)
    if places == 0:
        return Decimal("1")
    return Decimal("1").scaleb(-places)


_LOCK_REGISTRY_GUARD = threading.Lock()
_INVOICE_LOCKS: weakref.WeakValueDictionary[int, _InvoiceLockHolder] = (
    weakref.WeakValueDictionary()
)


class _InvoiceLockHolder:
    def __init__(self) -> None:
        self.lock = threading.Lock()

    def __enter__(self) -> _InvoiceLockHolder:
        self.lock.acquire()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.lock.release()


def _get_invoice_lock(invoice_id: int) -> _InvoiceLockHolder:
    with _LOCK_REGISTRY_GUARD:
        holder = _INVOICE_LOCKS.get(invoice_id)
        if holder is None:
            holder = _InvoiceLockHolder()
            _INVOICE_LOCKS[invoice_id] = holder
        return holder


def _to_decimal(
    value: Any, default: Optional[Decimal] = Decimal("0.00")
) -> Optional[Decimal]:
    if value is None or value == "":
        return default
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return default


def _quantize_money(value: Decimal, currency: str = "USD") -> Decimal:
    return value.quantize(currency_quant(currency), rounding=ROUND_HALF_UP)


def _format_rate(rate: Optional[Decimal]) -> str:
    if rate is None:
        return "0%"
    normalized = rate.normalize()
    if normalized == normalized.to_integral():
        return f"{int(normalized)}%"
    text = f"{rate.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP):f}".rstrip("0").rstrip(
        "."
    )
    return f"{text}%"


def _format_quantity(qty: Decimal) -> str:
    normalized = qty.normalize()
    if normalized == normalized.to_integral():
        return str(int(normalized))
    return f"{normalized:f}".rstrip("0").rstrip(".")


def _format_money(amount: Decimal, currency: str) -> str:
    places = currency_decimal_places(currency)
    quantized = _quantize_money(amount, currency)
    code = (currency or "USD").upper()
    sign = "-" if quantized < 0 else ""
    abs_val = abs(quantized)
    formatted_num = f"{abs_val:.{places}f}"
    if code == "USD":
        return f"{sign}${formatted_num}"
    return f"{sign}{code} {formatted_num}"


def _format_address(address: Any) -> list[str]:
    if not address:
        return []
    if isinstance(address, str):
        return [line.strip() for line in address.splitlines() if line.strip()]
    if isinstance(address, dict):
        lines: list[str] = []
        for key in ("line1", "line2"):
            val = str(address.get(key) or "").strip()
            if val:
                lines.append(val)
        city = str(address.get("city") or "").strip()
        state = str(address.get("state") or "").strip()
        postal = str(address.get("postal_code") or "").strip()
        locality = ", ".join(part for part in (city, state) if part)
        if postal:
            locality = f"{locality} {postal}".strip()
        if locality:
            lines.append(locality)
        country = str(address.get("country") or "").strip()
        if country:
            lines.append(country)
        return lines
    return []


def get_issuer_organization_details() -> dict[str, Any]:
    """Read issuing organisation metadata dynamically from Django settings."""
    name = (
        getattr(settings, "BILLING_ORGANIZATION_NAME", "")
        or getattr(settings, "SITE_NAME", "")
        or "Open Source Contribution Atelier"
    )
    email = (
        getattr(settings, "BILLING_ORGANIZATION_EMAIL", "")
        or getattr(settings, "DEFAULT_FROM_EMAIL", "")
        or ""
    )
    website = (
        getattr(settings, "BILLING_ORGANIZATION_WEBSITE", "")
        or getattr(settings, "FRONTEND_URL", "")
        or ""
    )
    return {
        "name": str(name).strip(),
        "address": _format_address(
            getattr(settings, "BILLING_ORGANIZATION_ADDRESS", "")
        ),
        "email": str(email).strip(),
        "phone": str(getattr(settings, "BILLING_ORGANIZATION_PHONE", "") or "").strip(),
        "website": str(website).strip(),
        "tax_id": str(
            getattr(settings, "BILLING_ORGANIZATION_TAX_ID", "") or ""
        ).strip(),
        "registration_number": str(
            getattr(settings, "BILLING_ORGANIZATION_REGISTRATION_NUMBER", "") or ""
        ).strip(),
    }


def resolve_invoice_organization(invoice: Invoice) -> Any:
    """Resolve the customer organization explicitly linked to an invoice, if any."""
    if getattr(invoice, "organization_id", None) is not None:
        try:
            return invoice.organization
        except ObjectDoesNotExist:
            return None
    return None


def _resolve_plan_name(invoice: Invoice) -> Optional[str]:
    user = getattr(invoice, "user", None)
    if user is None:
        return None
    try:
        sub = user.subscription
    except ObjectDoesNotExist:
        return None
    if sub is None or getattr(sub, "plan_id", None) is None:
        return None
    try:
        return sub.plan.name if sub.plan else None
    except ObjectDoesNotExist:
        return None


def build_invoice_context(invoice: Invoice) -> dict[str, Any]:
    """
    Build the canonical, calculation-consistent invoice representation used
    both for PDF rendering and version fingerprint generation.
    """
    issuer = get_issuer_organization_details()
    currency = (getattr(invoice, "currency", None) or "USD").upper()
    zero_money = _quantize_money(Decimal("0"), currency)
    settled_or_due_amount = _quantize_money(
        _to_decimal(invoice.amount, Decimal("0.00")) or Decimal("0.00"),
        currency,
    )
    explicit_total = _to_decimal(getattr(invoice, "total_amount", None), default=None)
    final_amount = (
        _quantize_money(explicit_total, currency)
        if explicit_total is not None
        else settled_or_due_amount
    )

    # Tax breakdown
    raw_tax_details = getattr(invoice, "tax_details", None) or []
    parsed_taxes: list[dict[str, Any]] = []
    if isinstance(raw_tax_details, list):
        for entry in raw_tax_details:
            if not isinstance(entry, dict):
                continue
            rate = _to_decimal(entry.get("rate"), default=None)
            amount = _quantize_money(
                _to_decimal(entry.get("amount"), Decimal("0.00")) or Decimal("0.00"),
                currency,
            )
            parsed_taxes.append(
                {
                    "name": str(
                        entry.get("name") or entry.get("display_name") or "Tax"
                    ).strip(),
                    "rate": rate,
                    "amount": amount,
                }
            )

    if parsed_taxes:
        total_tax = _quantize_money(
            sum((t["amount"] for t in parsed_taxes), Decimal("0.00")),
            currency,
        )
    else:
        raw_tax_amount = _quantize_money(
            _to_decimal(getattr(invoice, "tax_amount", None), Decimal("0.00"))
            or Decimal("0.00"),
            currency,
        )
        raw_tax_rate = _to_decimal(getattr(invoice, "tax_rate", None), default=None)
        if raw_tax_amount != zero_money or raw_tax_rate is not None:
            parsed_taxes = [
                {
                    "name": "Tax",
                    "rate": raw_tax_rate if raw_tax_rate is not None else Decimal("0"),
                    "amount": raw_tax_amount,
                }
            ]
            total_tax = raw_tax_amount
        else:
            parsed_taxes = [
                {
                    "name": "Tax",
                    "rate": Decimal("0"),
                    "amount": zero_money,
                }
            ]
            total_tax = zero_money

    # Line items
    raw_items = getattr(invoice, "line_items", None) or []
    parsed_items: list[dict[str, Any]] = []
    if isinstance(raw_items, list):
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            description = str(item.get("description") or "Billing Item").strip()
            quantity = _to_decimal(item.get("quantity"), Decimal("1"))
            if quantity is None or quantity <= Decimal("0"):
                quantity = Decimal("1")
            if item.get("total") is not None:
                total = _quantize_money(
                    _to_decimal(item.get("total"), Decimal("0.00")) or Decimal("0.00"),
                    currency,
                )
                if item.get("unit_price") is not None:
                    unit_price = _quantize_money(
                        _to_decimal(item.get("unit_price"), Decimal("0.00"))
                        or Decimal("0.00"),
                        currency,
                    )
                else:
                    unit_price = _quantize_money(total / quantity, currency)
            else:
                unit_price = _quantize_money(
                    _to_decimal(item.get("unit_price"), Decimal("0.00"))
                    or Decimal("0.00"),
                    currency,
                )
                total = _quantize_money(quantity * unit_price, currency)

            parsed_items.append(
                {
                    "description": description,
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "total": total,
                }
            )

    explicit_subtotal = _to_decimal(getattr(invoice, "subtotal", None), default=None)
    if explicit_subtotal is not None:
        subtotal = _quantize_money(explicit_subtotal, currency)
    elif parsed_items:
        subtotal = _quantize_money(
            sum((item["total"] for item in parsed_items), Decimal("0.00")),
            currency,
        )
    else:
        subtotal = _quantize_money(final_amount - total_tax, currency)

    if not parsed_items:
        plan_name = _resolve_plan_name(invoice)
        description = (
            f"{issuer['name']} - {plan_name}"
            if plan_name
            else f"{issuer['name']} - Billing Statement"
        )
        parsed_items = [
            {
                "description": description,
                "quantity": Decimal("1"),
                "unit_price": subtotal,
                "total": subtotal,
            }
        ]

    adjustment = _quantize_money(final_amount - (subtotal + total_tax), currency)
    show_amount_paid_or_due = (
        explicit_total is not None and settled_or_due_amount != final_amount
    )

    # Customer details
    user = invoice.user
    inv_obj: Any = invoice
    cd = (
        inv_obj.customer_details
        if isinstance(getattr(inv_obj, "customer_details", None), dict)
        else {}
    )
    full_name = (
        f"{getattr(user, 'first_name', '') or ''} {getattr(user, 'last_name', '') or ''}"
    ).strip()
    customer_name = str(
        cd.get("name") or full_name or getattr(user, "username", "") or "Customer"
    ).strip()
    customer_email = str(cd.get("email") or getattr(user, "email", "") or "").strip()
    customer_username = str(getattr(user, "username", "") or "").strip()
    customer_address = _format_address(cd.get("address"))
    customer_tax_id = str(cd.get("tax_id") or "").strip()

    customer_org = resolve_invoice_organization(invoice)
    customer_org_data = None
    if customer_org is not None:
        customer_org_data = {
            "id": customer_org.pk,
            "name": str(customer_org.name or "").strip(),
            "slug": str(getattr(customer_org, "slug", "") or "").strip(),
            "description": str(getattr(customer_org, "description", "") or "").strip(),
        }

    created_at: Any = inv_obj.created_at or timezone.now()
    if timezone.is_aware(created_at):
        created_at = created_at.astimezone(datetime.timezone.utc)
    due_date: Any = getattr(inv_obj, "due_date", None)
    if due_date is not None and timezone.is_aware(due_date):
        due_date = due_date.astimezone(datetime.timezone.utc)

    return {
        "template_version": PDF_TEMPLATE_VERSION,
        "invoice": {
            "id": inv_obj.pk,
            "invoice_number": inv_obj.display_number,
            "stripe_invoice_id": inv_obj.stripe_invoice_id or "",
            "invoice_date": created_at.strftime("%Y-%m-%d %H:%M UTC"),
            "invoice_date_iso": created_at.isoformat(),
            "due_date": due_date.strftime("%Y-%m-%d") if due_date else None,
            "due_date_iso": due_date.isoformat() if due_date else None,
            "status": (inv_obj.status or "unknown").upper(),
            "currency": currency,
        },
        "organization": issuer,
        "customer": {
            "user_id": inv_obj.user_id,
            "name": customer_name,
            "username": customer_username,
            "email": customer_email,
            "address": customer_address,
            "tax_id": customer_tax_id,
            "organization": customer_org_data,
        },
        "line_items": parsed_items,
        "financials": {
            "currency": currency,
            "subtotal": subtotal,
            "tax_details": parsed_taxes,
            "total_tax": total_tax,
            "adjustment": adjustment,
            "final_amount": final_amount,
            "amount_paid_or_due": settled_or_due_amount,
            "show_amount_paid_or_due": show_amount_paid_or_due,
        },
    }


def _json_canonical_default(value: Any) -> Any:
    if isinstance(value, Decimal):
        if value.is_finite():
            return f"{value.normalize():f}"
        return str(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def compute_invoice_fingerprint(context: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 fingerprint of all rendered invoice data."""
    serialized = json.dumps(
        context,
        sort_keys=True,
        separators=(",", ":"),
        default=_json_canonical_default,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def safe_invoice_filename(invoice: Invoice) -> str:
    """
    Return a safe ASCII attachment filename containing the invoice number.
    Prevents path traversal, quote injection, and CRLF header injection.
    """
    raw_number = str(invoice.display_number or invoice.pk or "invoice")
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_number).strip("._-")
    if not cleaned:
        cleaned = str(invoice.pk or "document")
    cleaned = cleaned[:80]
    stem = cleaned if cleaned.lower().startswith("invoice_") else f"invoice_{cleaned}"
    return f"{stem}.pdf"


def render_invoice_pdf(context: dict[str, Any]) -> bytes:
    """Render an accounting-grade PDF invoice document from resolved context."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=48,
        leftMargin=48,
        topMargin=48,
        bottomMargin=48,
        title=f"Invoice {context['invoice']['invoice_number']}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        name="InvoiceTitle",
        parent=styles["Heading1"],
        fontSize=24,
        leading=28,
        spaceAfter=6,
        textColor=colors.HexColor("#4F46E5"),
        alignment=2,  # Right
    )
    org_name_style = ParagraphStyle(
        name="OrgName",
        parent=styles["Heading2"],
        fontSize=14,
        leading=18,
        spaceAfter=4,
        textColor=colors.HexColor("#111827"),
    )
    section_header = ParagraphStyle(
        name="SectionHeader",
        parent=styles["Heading2"],
        fontSize=12,
        leading=16,
        spaceBefore=12,
        spaceAfter=8,
        textColor=colors.HexColor("#1F2937"),
    )
    text_style = ParagraphStyle(
        name="NormalText",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13,
        spaceAfter=2,
        textColor=colors.HexColor("#374151"),
    )
    meta_right_style = ParagraphStyle(
        name="MetaRight",
        parent=text_style,
        alignment=2,
    )
    bold_text_style = ParagraphStyle(
        name="BoldText",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13,
        spaceAfter=3,
        fontName="Helvetica-Bold",
        textColor=colors.HexColor("#111827"),
    )
    item_desc_style = ParagraphStyle(
        name="ItemDesc",
        parent=text_style,
        fontSize=9.5,
        leading=12,
        spaceAfter=0,
    )

    inv = context["invoice"]
    org = context["organization"]
    cust = context["customer"]
    fin = context["financials"]
    currency = fin["currency"]

    elements: list[Any] = []

    # 1. Header: Issuing Organisation (Left) + Invoice Metadata (Right)
    org_lines = [Paragraph(escape(org["name"]), org_name_style)]
    for addr_line in org.get("address") or []:
        org_lines.append(Paragraph(escape(addr_line), text_style))
    if org.get("email"):
        org_lines.append(Paragraph(f"Email: {escape(org['email'])}", text_style))
    if org.get("phone"):
        org_lines.append(Paragraph(f"Phone: {escape(org['phone'])}", text_style))
    if org.get("website"):
        org_lines.append(Paragraph(f"Web: {escape(org['website'])}", text_style))
    if org.get("tax_id"):
        org_lines.append(Paragraph(f"Tax ID: {escape(org['tax_id'])}", text_style))
    if org.get("registration_number"):
        org_lines.append(
            Paragraph(
                f"Registration No.: {escape(org['registration_number'])}", text_style
            )
        )

    status_upper = inv["status"]
    status_color = "#059669" if status_upper == "PAID" else "#1F2937"
    inv_lines = [
        Paragraph("INVOICE", title_style),
        Paragraph(
            f"<b>Invoice Number:</b> {escape(str(inv['invoice_number']))}",
            meta_right_style,
        ),
    ]
    if (
        inv.get("stripe_invoice_id")
        and inv["stripe_invoice_id"] != inv["invoice_number"]
    ):
        inv_lines.append(
            Paragraph(
                f"<b>Reference ID:</b> {escape(inv['stripe_invoice_id'])}",
                meta_right_style,
            )
        )
    inv_lines.append(
        Paragraph(
            f"<b>Invoice Date:</b> {escape(inv['invoice_date'])}",
            meta_right_style,
        )
    )
    if inv.get("due_date"):
        inv_lines.append(
            Paragraph(
                f"<b>Due Date:</b> {escape(inv['due_date'])}",
                meta_right_style,
            )
        )
    inv_lines.append(
        Paragraph(
            f"<b>Status:</b> <font color='{status_color}'><b>{escape(status_upper)}</b></font>",
            meta_right_style,
        )
    )
    inv_lines.append(
        Paragraph(f"<b>Currency:</b> {escape(currency)}", meta_right_style)
    )

    header_table = Table([[org_lines, inv_lines]], colWidths=[265, 251])
    header_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LINEBELOW", (0, 0), (-1, -1), 1, colors.HexColor("#E5E7EB")),
            ]
        )
    )
    elements.append(header_table)
    elements.append(Spacer(1, 14))

    # 2. Customer Details ("Billed To")
    elements.append(Paragraph("Billed To", section_header))
    cust_lines = [
        Paragraph(f"<b>Customer:</b> {escape(cust['name'])}", bold_text_style),
    ]
    if cust.get("username") and cust["username"] != cust["name"]:
        cust_lines.append(
            Paragraph(f"Username: {escape(cust['username'])}", text_style)
        )
    if cust.get("email"):
        cust_lines.append(Paragraph(f"Email: {escape(cust['email'])}", text_style))
    if cust.get("organization") and cust["organization"].get("name"):
        cust_lines.append(
            Paragraph(
                f"Organization: {escape(cust['organization']['name'])}", text_style
            )
        )
    for addr_line in cust.get("address") or []:
        cust_lines.append(Paragraph(escape(addr_line), text_style))
    if cust.get("tax_id"):
        cust_lines.append(
            Paragraph(f"Customer Tax ID: {escape(cust['tax_id'])}", text_style)
        )

    for line in cust_lines:
        elements.append(line)
    elements.append(Spacer(1, 16))

    # 3. Line Items Table
    elements.append(Paragraph("Line Items", section_header))
    table_data: list[list[Any]] = [["Description", "Qty", "Unit Price", "Line Total"]]
    for item in context["line_items"]:
        table_data.append(
            [
                Paragraph(escape(item["description"]), item_desc_style),
                _format_quantity(item["quantity"]),
                _format_money(item["unit_price"], currency),
                _format_money(item["total"], currency),
            ]
        )

    item_table = Table(table_data, colWidths=[276, 56, 92, 92], repeatRows=1)
    item_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (0, -1), "LEFT"),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F3F4F6")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#111827")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E5E7EB")),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(item_table)
    elements.append(Spacer(1, 16))

    # 4. Financial Breakdown
    summary_rows: list[list[str]] = [
        ["Subtotal:", _format_money(fin["subtotal"], currency)],
    ]
    for tax in fin["tax_details"]:
        if tax["rate"] is not None:
            rate_str = _format_rate(tax["rate"])
            label = f"{tax['name']} ({rate_str}):"
        else:
            label = f"{tax['name']}:"
        summary_rows.append(
            [
                label,
                _format_money(tax["amount"], currency),
            ]
        )
    summary_rows.append(["Total Tax:", _format_money(fin["total_tax"], currency)])
    if fin["adjustment"] != _quantize_money(Decimal("0"), currency):
        summary_rows.append(
            ["Adjustments:", _format_money(fin["adjustment"], currency)]
        )
    total_row_idx = len(summary_rows)
    summary_rows.append(
        [
            f"Total Amount ({currency}):",
            _format_money(fin["final_amount"], currency),
        ]
    )
    if fin.get("show_amount_paid_or_due"):
        settled_label = (
            "Amount Paid:" if context["invoice"]["status"] == "PAID" else "Amount Due:"
        )
        summary_rows.append(
            [settled_label, _format_money(fin["amount_paid_or_due"], currency)]
        )

    summary_table = Table(summary_rows, colWidths=[146, 100])
    summary_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (0, total_row_idx), (-1, total_row_idx), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("FONTSIZE", (0, total_row_idx), (-1, total_row_idx), 10.5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                (
                    "LINEABOVE",
                    (0, total_row_idx),
                    (1, total_row_idx),
                    1,
                    colors.HexColor("#111827"),
                ),
            ]
        )
    )

    align_table = Table([[Spacer(1, 1), summary_table]], colWidths=[270, 246])
    align_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    elements.append(align_table)
    elements.append(Spacer(1, 28))

    # 5. Footer
    elements.append(
        Paragraph(
            f"Thank you for your business with {escape(org['name'])}.",
            bold_text_style,
        )
    )
    if org.get("email"):
        elements.append(
            Paragraph(
                f"If you have any questions about this invoice, please contact {escape(org['email'])}.",
                text_style,
            )
        )

    doc.build(elements)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes


def _read_cached_pdf_if_valid(
    invoice: Invoice, fingerprint: str, cache_key: str
) -> Optional[bytes]:
    """Return cached PDF bytes only if the stored invoice version matches."""
    if invoice.pdf_version_hash != fingerprint or not invoice.pdf_file:
        return None

    file_name = invoice.pdf_file.name
    storage = invoice.pdf_file.storage

    # For local filesystem storage, verify the physical file wasn't removed.
    if isinstance(storage, FileSystemStorage) and not storage.exists(file_name):
        return None

    try:
        cached = cache.get(cache_key)
    except Exception as exc:
        logger.warning(
            "Cache read failed for invoice %s (%s): %s",
            invoice.pk,
            cache_key,
            exc,
        )
        cached = None
    if isinstance(cached, (bytes, bytearray)) and bytes(cached).startswith(b"%PDF-"):
        return bytes(cached)

    inv_obj: Any = invoice
    try:
        with inv_obj.pdf_file.open("rb") as handle:
            pdf_bytes = handle.read()
    except OSError:
        return None

    if not pdf_bytes.startswith(b"%PDF-"):
        return None

    ttl = getattr(settings, "INVOICE_PDF_CACHE_TTL", 3600)
    try:
        cache.set(cache_key, pdf_bytes, timeout=ttl)
    except Exception as exc:
        logger.warning(
            "Cache write failed for invoice %s (%s): %s",
            invoice.pk,
            cache_key,
            exc,
        )
    return pdf_bytes


def ensure_invoice_pdf(invoice_or_id: Invoice | int) -> tuple[bytes, Invoice, bool]:
    """
    Return `(pdf_bytes, invoice, regenerated)` for an invoice, using
    version-fingerprinted caching and concurrency-safe regeneration.
    """
    if isinstance(invoice_or_id, Invoice):
        invoice = invoice_or_id
        invoice_id = invoice.pk
    else:
        invoice_id = int(invoice_or_id)
        invoice = Invoice._default_manager.select_related(
            "user",
            "user__user_profile",
            "user__user_profile__organization",
            "user__subscription",
            "user__subscription__plan",
            "organization",
        ).get(pk=invoice_id)

    context = build_invoice_context(invoice)
    fingerprint = compute_invoice_fingerprint(context)
    cache_key = f"billing:invoice_pdf:{invoice.pk}:{fingerprint}"

    existing = _read_cached_pdf_if_valid(invoice, fingerprint, cache_key)
    if existing is not None:
        return existing, invoice, False

    ttl = getattr(settings, "INVOICE_PDF_CACHE_TTL", 3600)
    lock = _get_invoice_lock(invoice.pk)
    with lock:
        atomic_ctx: Any = transaction.atomic()
        with atomic_ctx:
            # Lock only the Invoice row so PostgreSQL does not reject
            # FOR UPDATE across nullable outer joins, then load related rows.
            Invoice._default_manager.select_for_update().only("pk").get(pk=invoice_id)
            locked = Invoice._default_manager.select_related(
                "user",
                "user__user_profile",
                "user__user_profile__organization",
                "user__subscription",
                "user__subscription__plan",
                "organization",
            ).get(pk=invoice_id)
            context = build_invoice_context(locked)
            fingerprint = compute_invoice_fingerprint(context)
            cache_key = f"billing:invoice_pdf:{locked.pk}:{fingerprint}"

            existing_locked = _read_cached_pdf_if_valid(locked, fingerprint, cache_key)
            if existing_locked is not None:
                return existing_locked, locked, False

            pdf_bytes = render_invoice_pdf(context)
            old_name = locked.pdf_file.name if locked.pdf_file else None
            storage_filename = f"invoice_{locked.pk}_{fingerprint[:16]}.pdf"
            storage = locked.pdf_file.storage
            saved_new_name: Optional[str] = None

            try:
                locked.pdf_file.save(
                    storage_filename, ContentFile(pdf_bytes), save=False
                )
                saved_new_name = locked.pdf_file.name
                locked.pdf_version_hash = fingerprint
                locked.save(update_fields=["pdf_file", "pdf_version_hash"])
            except Exception:
                if saved_new_name and saved_new_name != old_name:
                    try:
                        storage.delete(saved_new_name)
                    except Exception:
                        logger.warning(
                            "Could not remove orphaned replacement invoice PDF %s",
                            saved_new_name,
                        )
                raise

            new_name = saved_new_name

            def _cleanup_old_file() -> None:
                if old_name and old_name != new_name:
                    try:
                        storage.delete(old_name)
                    except Exception:
                        logger.warning(
                            "Could not remove stale invoice PDF %s", old_name
                        )
                    if default_storage is not storage:
                        try:
                            if default_storage.exists(old_name):
                                default_storage.delete(old_name)
                        except Exception:
                            logger.warning(
                                "Could not remove legacy public invoice PDF %s",
                                old_name,
                            )

            transaction.on_commit(_cleanup_old_file)
        try:
            cache.set(cache_key, pdf_bytes, timeout=ttl)
        except Exception as exc:
            logger.warning(
                "Cache write failed for invoice %s (%s): %s",
                locked.pk,
                cache_key,
                exc,
            )
        return pdf_bytes, locked, True
