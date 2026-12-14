from typing import Any

from .models import Invoice
from .pdf_service import ensure_invoice_pdf


def generate_invoice_pdf_task(invoice_id):
    """Generate and cache the current version of the PDF invoice."""
    invoice_cls: Any = Invoice
    try:
        ensure_invoice_pdf(invoice_id)
    except invoice_cls.DoesNotExist:
        return
