from __future__ import annotations

import base64
import json
import os
import re
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal
from typing import Any
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import UserProfile
from apps.billing.models import CustomerSubscription, Invoice, Payment, SubscriptionPlan
from apps.billing.pdf_service import ensure_invoice_pdf, render_invoice_pdf
from apps.organizations.models import Organization, OrganizationMembership
from apps.rbac.models import Permission, Role, UserRole

User: Any = get_user_model()
Invoices: Any = Invoice._default_manager
Plans: Any = SubscriptionPlan._default_manager
Subscriptions: Any = CustomerSubscription._default_manager
Orgs: Any = Organization._default_manager
Memberships: Any = OrganizationMembership._default_manager
Profiles: Any = UserProfile._default_manager


def _unescape_pdf_literal(raw: bytes) -> str:
    """Decode PDF literal string escape sequences into text."""
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == ord("\\") and i + 1 < n:
            nxt = raw[i + 1]
            if nxt in (ord("n"), ord("r"), ord("t"), ord("b"), ord("f")):
                mapping = {
                    ord("n"): ord("\n"),
                    ord("r"): ord("\r"),
                    ord("t"): ord("\t"),
                    ord("b"): ord("\b"),
                    ord("f"): ord("\f"),
                }
                out.append(mapping[nxt])
                i += 2
                continue
            if nxt in (ord("("), ord(")"), ord("\\")):
                out.append(nxt)
                i += 2
                continue
            if ord("0") <= nxt <= ord("7"):
                octal = raw[i + 1 : i + 4]
                digits = bytearray()
                for b in octal:
                    if ord("0") <= b <= ord("7"):
                        digits.append(b)
                    else:
                        break
                out.append(int(digits.decode("ascii"), 8) & 0xFF)
                i += 1 + len(digits)
                continue
            if nxt in (ord("\r"), ord("\n")):
                i += 2
                if nxt == ord("\r") and i < n and raw[i] == ord("\n"):
                    i += 1
                continue
        out.append(ch)
        i += 1
    return out.decode("cp1252", errors="replace")


def _decompress_pdf_stream(raw_stream: bytes) -> bytes:
    """Decompress FlateDecode or ASCII85Decode+FlateDecode PDF content streams."""
    stripped = raw_stream.strip()
    candidates = [raw_stream]
    if stripped.endswith(b"~>") or stripped.startswith(b"<~"):
        a85_input = stripped if stripped.startswith(b"<~") else b"<~" + stripped
        try:
            candidates.insert(0, base64.a85decode(a85_input, adobe=True))
        except ValueError:
            pass
    for candidate in candidates:
        try:
            return zlib.decompress(candidate)
        except zlib.error:
            continue
    return raw_stream


def extract_pdf_text(pdf_bytes: bytes) -> str:
    """
    Extract rendered text from a PDF byte stream by decompressing ReportLab's
    content streams and parsing PDF text-showing and cursor operators.
    """
    assert pdf_bytes.startswith(b"%PDF-"), "Payload is not a valid PDF header"
    assert b"%%EOF" in pdf_bytes[-1024:], "Payload is missing PDF EOF marker"

    stream_pattern = re.compile(rb"stream\r?\n(.*?)(?:\r?\n)?endstream", re.DOTALL)
    extracted_lines: list[str] = []

    def _flush_line(parts: list[str]) -> None:
        joined = "".join(parts)
        if joined.strip():
            extracted_lines.append(joined)
        parts.clear()

    for match in stream_pattern.finditer(pdf_bytes):
        content = _decompress_pdf_stream(match.group(1))
        i = 0
        n = len(content)
        in_array = False
        array_parts: list[str] = []
        current_line: list[str] = []

        while i < n:
            ch = content[i]
            if ch == ord("["):
                in_array = True
                array_parts = []
                i += 1
            elif ch == ord("]") and in_array:
                in_array = False
                if array_parts:
                    current_line.append("".join(array_parts))
                array_parts = []
                i += 1
            elif ch == ord("("):
                i += 1
                start = i
                depth = 1
                while i < n and depth > 0:
                    if content[i] == ord("\\"):
                        i += 2
                        continue
                    if content[i] == ord("("):
                        depth += 1
                    elif content[i] == ord(")"):
                        depth -= 1
                        if depth == 0:
                            break
                    i += 1
                decoded = _unescape_pdf_literal(content[start:i])
                if in_array:
                    array_parts.append(decoded)
                else:
                    current_line.append(decoded)
                i += 1
            elif content[i : i + 2] in (b"BT", b"ET", b"T*", b"Td", b"TD", b"Tm"):
                if not in_array:
                    _flush_line(current_line)
                i += 2
            else:
                i += 1

        _flush_line(current_line)

    text = " ".join(extracted_lines)
    return re.sub(r"\s+", " ", text).strip()


def _read_streaming_bytes(response: Any) -> bytes:
    if hasattr(response, "streaming_content"):
        return b"".join(response.streaming_content)
    return response.content


def _make_user(
    username: str,
    *,
    email: str = "",
    first_name: str = "",
    last_name: str = "",
    is_staff: bool = False,
    is_superuser: bool = False,
    organization: Any = None,
    org_role: str = "",
) -> Any:
    user = User.objects.create_user(
        username=username,
        email=email or f"{username}@example.com",
        password=None,
        first_name=first_name,
        last_name=last_name,
        is_staff=is_staff,
        is_superuser=is_superuser,
    )
    if organization is not None:
        profile, _ = Profiles.get_or_create(user=user)
        profile.organization = organization
        profile.save(update_fields=["organization"])
        if org_role:
            Memberships.create(organization=organization, user=user, role=org_role)
    return user


@pytest.mark.django_db
class TestInvoicePDFContentAndDownload:
    @pytest.fixture(autouse=True)
    def setup_billing(self) -> None:
        self.org = Orgs.create(name="Acme Open Source Org", description="OSS Team")
        self.other_org = Orgs.create(name="Beta Labs")

        self.owner = _make_user(
            "alice_owner",
            email="alice@acme.org",
            first_name="Alice",
            last_name="Builder",
            organization=self.org,
            org_role=OrganizationMembership.ROLE_MEMBER,
        )
        self.org_admin = _make_user(
            "org_admin",
            email="admin@acme.org",
            organization=self.org,
            org_role=OrganizationMembership.ROLE_ADMIN,
        )
        self.org_owner = _make_user(
            "org_owner",
            email="owner@acme.org",
            organization=self.org,
            org_role=OrganizationMembership.ROLE_OWNER,
        )
        self.same_org_member = _make_user(
            "bob_member",
            email="bob@acme.org",
            organization=self.org,
            org_role=OrganizationMembership.ROLE_MEMBER,
        )
        self.other_org_admin = _make_user(
            "beta_admin",
            email="admin@beta.org",
            organization=self.other_org,
            org_role=OrganizationMembership.ROLE_ADMIN,
        )
        self.outsider = _make_user("outsider", email="outsider@example.com")
        self.staff_admin = _make_user(
            "platform_staff", email="staff@atelier.dev", is_staff=True
        )
        self.superuser = _make_user(
            "platform_super", email="super@atelier.dev", is_superuser=True
        )

        self.plan = Plans.create(
            name="Team Plan",
            stripe_price_id="price_team_pdf",
            price=Decimal("50.00"),
            features=["Team Sandboxes"],
        )
        Subscriptions.create(
            user=self.owner,
            stripe_customer_id="cus_alice_pdf",
            stripe_subscription_id="sub_alice_pdf",
            plan=self.plan,
            active=True,
            status="active",
        )

        self.due_at = timezone.now() + timedelta(days=14)
        self.invoice = Invoices.create(
            user=self.owner,
            organization=self.org,
            stripe_invoice_id="in_pdf_001",
            invoice_number="INV-2026-0001",
            amount=Decimal("118.00"),
            currency="USD",
            status="paid",
            due_date=self.due_at,
            subtotal=Decimal("100.00"),
            tax_amount=Decimal("18.00"),
            tax_rate=Decimal("18.00"),
            tax_details=[
                {"name": "VAT", "rate": "10.00", "amount": "10.00"},
                {"name": "State Tax", "rate": "8.00", "amount": "8.00"},
            ],
            line_items=[
                {
                    "description": "Team Seat License",
                    "quantity": 2,
                    "unit_price": "40.00",
                    "total": "80.00",
                },
                {
                    "description": "Priority CI Support",
                    "quantity": 1,
                    "unit_price": "20.00",
                    "total": "20.00",
                },
            ],
            customer_details={
                "name": "Alice Builder",
                "email": "billing-alice@acme.org",
                "address": {
                    "line1": "742 Evergreen Terrace",
                    "city": "Springfield",
                    "state": "OR",
                    "postal_code": "97477",
                    "country": "US",
                },
                "tax_id": "CUST-TAX-99",
            },
        )

    @override_settings(
        BILLING_ORGANIZATION_NAME="Atelier Global Foundation",
        BILLING_ORGANIZATION_ADDRESS="100 Open Source Way\nSan Francisco, CA 94105",
        BILLING_ORGANIZATION_EMAIL="invoices@atelier.example",
        BILLING_ORGANIZATION_PHONE="+1-555-0199",
        BILLING_ORGANIZATION_TAX_ID="US-TAX-123456",
        BILLING_ORGANIZATION_REGISTRATION_NUMBER="REG-2026-88",
    )
    def test_pdf_contains_all_required_invoice_details(self, api_client: Any) -> None:
        api_client.force_authenticate(user=self.owner)
        url = reverse("invoice-download", kwargs={"pk": self.invoice.pk})
        response = api_client.get(url)

        assert response.status_code == 200
        assert response["Content-Type"] == "application/pdf"
        assert (
            response["Content-Disposition"]
            == 'attachment; filename="invoice_INV-2026-0001.pdf"'
        )
        assert response["X-Content-Type-Options"] == "nosniff"

        pdf_bytes = _read_streaming_bytes(response)
        text = extract_pdf_text(pdf_bytes)

        # 1. Invoice Information
        assert "INV-2026-0001" in text
        assert "in_pdf_001" in text
        assert "PAID" in text
        assert self.due_at.astimezone(dt_timezone.utc).strftime("%Y-%m-%d") in text
        assert "USD" in text

        # 2. Organisation Details (Issuer + Customer Org)
        assert "Atelier Global Foundation" in text
        assert "100 Open Source Way" in text
        assert "San Francisco, CA 94105" in text
        assert "invoices@atelier.example" in text
        assert "+1-555-0199" in text
        assert "US-TAX-123456" in text
        assert "REG-2026-88" in text
        assert "Acme Open Source Org" in text

        # 3. Customer Details
        assert "Alice Builder" in text
        assert "billing-alice@acme.org" in text
        assert "742 Evergreen Terrace" in text
        assert "Springfield, OR 97477" in text
        assert "CUST-TAX-99" in text

        # 4. Line Items
        assert "Team Seat License" in text
        assert "$40.00" in text
        assert "$80.00" in text
        assert "Priority CI Support" in text
        assert "$20.00" in text

        # 5. Financial Breakdown
        assert "$100.00" in text  # Subtotal
        assert "VAT (10%)" in text
        assert "$10.00" in text
        assert "State Tax (8%)" in text
        assert "$8.00" in text
        assert "$18.00" in text  # Total tax
        assert "$118.00" in text  # Final total

    def test_minimal_invoice_handles_optional_fields_and_ui_matching_defaults(
        self, api_client: Any
    ) -> None:
        minimal_user = _make_user("minimal_u", email="minimal@example.com")
        minimal_inv = Invoices.create(
            user=minimal_user,
            amount=Decimal("29.99"),
            status="open",
        )
        api_client.force_authenticate(user=minimal_user)
        url = reverse("invoice-download", kwargs={"pk": minimal_inv.pk})
        response = api_client.get(url)

        assert response.status_code == 200
        assert (
            response["Content-Disposition"]
            == f'attachment; filename="invoice_inv_local_{minimal_inv.pk}.pdf"'
        )
        text = extract_pdf_text(_read_streaming_bytes(response))

        assert f"inv_local_{minimal_inv.pk}" in text
        assert "OPEN" in text
        assert "minimal_u" in text
        assert "minimal@example.com" in text
        assert "$29.99" in text
        assert "Tax (0%)" in text
        assert "$0.00" in text
        assert "Pro Plan Subscription" not in text

    def test_xml_special_characters_and_non_usd_currency_render_safely(
        self, api_client: Any
    ) -> None:
        special_org = Orgs.create(name="AT&T <Europe> Labs")
        special_user = _make_user(
            "hans",
            first_name="Hans & Franz",
            email="hans@example.eu",
            organization=special_org,
            org_role=OrganizationMembership.ROLE_OWNER,
        )
        inv = Invoices.create(
            user=special_user,
            organization=special_org,
            stripe_invoice_id="in_eur_1",
            amount=Decimal("121.00"),
            currency="EUR",
            status="paid",
            subtotal=Decimal("100.00"),
            tax_amount=Decimal("21.00"),
            tax_rate=Decimal("21.00"),
            line_items=[
                {
                    "description": "Cloud <Pro> & Support",
                    "quantity": 1,
                    "unit_price": "100.00",
                    "total": "100.00",
                }
            ],
        )
        api_client.force_authenticate(user=special_user)
        response = api_client.get(reverse("invoice-download", kwargs={"pk": inv.pk}))
        assert response.status_code == 200
        text = extract_pdf_text(_read_streaming_bytes(response))
        assert "AT&T <Europe> Labs" in text
        assert "Hans & Franz" in text
        assert "Cloud <Pro> & Support" in text
        assert "EUR 100.00" in text
        assert "EUR 21.00" in text
        assert "EUR 121.00" in text

    def test_filename_sanitizes_path_traversal_and_header_injection(
        self, api_client: Any
    ) -> None:
        unsafe_inv = Invoices.create(
            user=self.owner,
            organization=self.org,
            stripe_invoice_id='../../etc/passwd"\r\nX-Injected: evil',
            amount=Decimal("15.00"),
            status="paid",
        )
        api_client.force_authenticate(user=self.owner)
        response = api_client.get(
            reverse("invoice-download", kwargs={"pk": unsafe_inv.pk})
        )
        assert response.status_code == 200
        disposition = response["Content-Disposition"]
        assert ".." not in disposition
        assert "/" not in disposition
        assert "\\" not in disposition
        assert "\r" not in disposition
        assert "\n" not in disposition
        assert disposition.startswith('attachment; filename="invoice_')
        assert disposition.endswith('.pdf"')

        unsafe_inv.refresh_from_db()
        assert ".." not in unsafe_inv.pdf_file.name
        assert f"invoice_{unsafe_inv.pk}_" in unsafe_inv.pdf_file.name

    # ── Authorization & Access Control ───────────────────────────────────────

    def test_unauthenticated_download_rejected_with_401(self, api_client: Any) -> None:
        url = reverse("invoice-download", kwargs={"pk": self.invoice.pk})
        response = api_client.get(url)
        assert response.status_code == 401

        missing_url = reverse("invoice-download", kwargs={"pk": 999999})
        assert api_client.get(missing_url).status_code == 401

    def test_owner_and_authorised_admins_can_download(self, api_client: Any) -> None:
        url = reverse("invoice-download", kwargs={"pk": self.invoice.pk})
        for actor in (
            self.owner,
            self.org_admin,
            self.org_owner,
            self.superuser,
        ):
            api_client.force_authenticate(user=actor)
            response = api_client.get(url)
            assert response.status_code == 200, f"Expected 200 for {actor.username}"
            assert response["Content-Type"] == "application/pdf"
            text = extract_pdf_text(_read_streaming_bytes(response))
            assert "INV-2026-0001" in text

        # Staff without an org membership or explicit global billing grant is denied.
        api_client.force_authenticate(user=self.staff_admin)
        assert api_client.get(url).status_code == 404

    def test_rbac_admin_role_can_download(self, api_client: Any) -> None:
        role = Role.objects.create(name="Admin")
        rbac_admin = _make_user(
            "rbac_org_admin",
            organization=self.org,
            org_role=OrganizationMembership.ROLE_MEMBER,
        )
        UserRole.objects.create(user=rbac_admin, role=role, organization=self.org)

        api_client.force_authenticate(user=rbac_admin)
        response = api_client.get(
            reverse("invoice-download", kwargs={"pk": self.invoice.pk})
        )
        assert response.status_code == 200

    def test_org_membership_without_profile_org_still_scopes_and_authorizes(
        self, api_client: Any
    ) -> None:
        membership_org = Orgs.create(name="Membership Only Org")
        member_user = _make_user("mem_only_owner")
        org_admin_user = _make_user("mem_only_admin")
        Memberships.create(
            organization=membership_org,
            user=member_user,
            role=OrganizationMembership.ROLE_MEMBER,
        )
        Memberships.create(
            organization=membership_org,
            user=org_admin_user,
            role=OrganizationMembership.ROLE_ADMIN,
        )
        inv = Invoices.create(
            user=member_user,
            organization=membership_org,
            amount=Decimal("35.00"),
            status="paid",
        )
        assert inv.organization_id == membership_org.pk

        api_client.force_authenticate(user=org_admin_user)
        resp = api_client.get(reverse("invoice-download", kwargs={"pk": inv.pk}))
        assert resp.status_code == 200
        assert "Membership Only Org" in extract_pdf_text(_read_streaming_bytes(resp))

    def test_same_org_non_admin_member_gets_403_and_cannot_list_others_invoice(
        self, api_client: Any
    ) -> None:
        api_client.force_authenticate(user=self.same_org_member)

        list_resp = api_client.get(reverse("invoice-list"))
        assert list_resp.status_code == 200
        assert all(row["id"] != self.invoice.pk for row in list_resp.json())

        dl_resp = api_client.get(
            reverse("invoice-download", kwargs={"pk": self.invoice.pk})
        )
        assert dl_resp.status_code == 403

    def test_other_organization_users_and_admins_cannot_download_invoice(
        self, api_client: Any
    ) -> None:
        other_user = _make_user(
            "beta_member",
            organization=self.other_org,
            org_role=OrganizationMembership.ROLE_MEMBER,
        )
        beta_staff = _make_user(
            "beta_staff",
            is_staff=True,
            organization=self.other_org,
            org_role=OrganizationMembership.ROLE_ADMIN,
        )
        url = reverse("invoice-download", kwargs={"pk": self.invoice.pk})
        for unauthorized in (
            other_user,
            self.other_org_admin,
            beta_staff,
            self.outsider,
        ):
            api_client.force_authenticate(user=unauthorized)
            resp = api_client.get(url)
            assert resp.status_code in (403, 404)
            assert resp.status_code == 404
            list_resp = api_client.get(reverse("invoice-list"))
            assert all(row["id"] != self.invoice.pk for row in list_resp.json())

    def test_former_org_member_cannot_access_old_org_invoice_after_moving(
        self, api_client: Any
    ) -> None:
        # Owner moves to Beta Labs and loses membership in Acme
        Memberships.filter(organization=self.org, user=self.owner).delete()
        profile = self.owner.user_profile
        profile.organization = self.other_org
        profile.save(update_fields=["organization"])

        api_client.force_authenticate(user=self.owner)
        resp = api_client.get(
            reverse("invoice-download", kwargs={"pk": self.invoice.pk})
        )
        assert resp.status_code == 404

    def test_invalid_and_nonexistent_invoice_ids_return_404(
        self, api_client: Any
    ) -> None:
        api_client.force_authenticate(user=self.owner)
        assert (
            api_client.get(
                reverse("invoice-download", kwargs={"pk": 999999})
            ).status_code
            == 404
        )
        assert (
            api_client.get("/api/billing/invoices/not-a-valid-id/download/").status_code
            == 404
        )

    def test_serializer_does_not_leak_internal_filesystem_paths(
        self, api_client: Any
    ) -> None:
        api_client.force_authenticate(user=self.owner)
        api_client.get(reverse("invoice-download", kwargs={"pk": self.invoice.pk}))
        list_resp = api_client.get(reverse("invoice-list"))
        assert list_resp.status_code == 200
        pdf_url = list_resp.json()[0]["pdf_url"]
        assert pdf_url is not None
        assert f"/api/billing/invoices/{self.invoice.pk}/download/" in pdf_url
        assert "/media/" not in pdf_url

    # ── Version-Based PDF Caching & Invalidation ─────────────────────────────

    def test_repeated_downloads_reuse_cached_pdf_without_regenerating(
        self, api_client: Any
    ) -> None:
        api_client.force_authenticate(user=self.owner)
        url = reverse("invoice-download", kwargs={"pk": self.invoice.pk})

        with patch(
            "apps.billing.pdf_service.render_invoice_pdf",
            wraps=render_invoice_pdf,
        ) as spy_render:
            first = api_client.get(url)
            assert first.status_code == 200
            assert spy_render.call_count == 1
            first_bytes = _read_streaming_bytes(first)

            self.invoice.refresh_from_db()
            first_hash = self.invoice.pdf_version_hash
            first_file = self.invoice.pdf_file.name
            assert first_hash
            assert first_hash[:16] in first_file

            # Repeated downloads hit cache without calling render_invoice_pdf
            second = api_client.get(url)
            third = api_client.get(url)
            assert second.status_code == 200
            assert third.status_code == 200
            assert spy_render.call_count == 1
            assert _read_streaming_bytes(second) == first_bytes
            assert _read_streaming_bytes(third) == first_bytes

            # Even when in-memory cache is cleared, stored PDF is reused
            cache.clear()
            fourth = api_client.get(url)
            assert fourth.status_code == 200
            assert spy_render.call_count == 1
            assert _read_streaming_bytes(fourth) == first_bytes

    def test_different_invoices_never_share_cached_pdfs(self, api_client: Any) -> None:
        inv1 = Invoices.create(
            user=self.owner,
            organization=self.org,
            amount=Decimal("25.00"),
            status="paid",
        )
        inv2 = Invoices.create(
            user=self.owner,
            organization=self.org,
            amount=Decimal("25.00"),
            status="paid",
        )
        api_client.force_authenticate(user=self.owner)
        r1 = api_client.get(reverse("invoice-download", kwargs={"pk": inv1.pk}))
        r2 = api_client.get(reverse("invoice-download", kwargs={"pk": inv2.pk}))

        inv1.refresh_from_db()
        inv2.refresh_from_db()
        assert inv1.pdf_file.name != inv2.pdf_file.name
        assert inv1.pdf_version_hash != inv2.pdf_version_hash

        t1 = extract_pdf_text(_read_streaming_bytes(r1))
        t2 = extract_pdf_text(_read_streaming_bytes(r2))
        assert f"inv_local_{inv1.pk}" in t1
        assert f"inv_local_{inv1.pk}" not in t2
        assert f"inv_local_{inv2.pk}" in t2
        assert f"inv_local_{inv2.pk}" not in t1

    def test_changing_line_items_taxes_org_customer_or_status_invalidates_cache(
        self, api_client: Any
    ) -> None:
        api_client.force_authenticate(user=self.owner)
        url = reverse("invoice-download", kwargs={"pk": self.invoice.pk})

        with patch(
            "apps.billing.pdf_service.render_invoice_pdf",
            wraps=render_invoice_pdf,
        ) as spy_render:
            # Initial generation
            api_client.get(url)
            assert spy_render.call_count == 1
            self.invoice.refresh_from_db()
            prev_hash = self.invoice.pdf_version_hash

            # 1. Update line items via QuerySet.update (no updated_at relied on)
            Invoices.filter(pk=self.invoice.pk).update(
                line_items=[
                    {
                        "description": "Enterprise Cluster Addon",
                        "quantity": 1,
                        "unit_price": "100.00",
                        "total": "100.00",
                    }
                ]
            )
            resp = api_client.get(url)
            assert spy_render.call_count == 2
            text = extract_pdf_text(_read_streaming_bytes(resp))
            assert "Enterprise Cluster Addon" in text
            self.invoice.refresh_from_db()
            assert self.invoice.pdf_version_hash != prev_hash
            prev_hash = self.invoice.pdf_version_hash

            # 2. Update taxes & amount
            Invoices.filter(pk=self.invoice.pk).update(
                tax_details=[{"name": "GST", "rate": "15.00", "amount": "15.00"}],
                tax_amount=Decimal("15.00"),
                amount=Decimal("115.00"),
            )
            resp = api_client.get(url)
            assert spy_render.call_count == 3
            text = extract_pdf_text(_read_streaming_bytes(resp))
            assert "GST (15%)" in text
            assert "$15.00" in text
            assert "$115.00" in text
            self.invoice.refresh_from_db()
            assert self.invoice.pdf_version_hash != prev_hash
            prev_hash = self.invoice.pdf_version_hash

            # 3. Update customer Organization name directly in DB
            Orgs.filter(pk=self.org.pk).update(name="Acme Renamed Corp")
            resp = api_client.get(url)
            assert spy_render.call_count == 4
            text = extract_pdf_text(_read_streaming_bytes(resp))
            assert "Acme Renamed Corp" in text
            self.invoice.refresh_from_db()
            assert self.invoice.pdf_version_hash != prev_hash
            prev_hash = self.invoice.pdf_version_hash

            # 4. Update issuer organization settings (and revert cleanly before step 5)
            with override_settings(BILLING_ORGANIZATION_NAME="Atelier Global 2.0"):
                resp = api_client.get(url)
                assert spy_render.call_count == 5
                text = extract_pdf_text(_read_streaming_bytes(resp))
                assert "Atelier Global 2.0" in text
                self.invoice.refresh_from_db()
                assert self.invoice.pdf_version_hash != prev_hash
                prev_hash = self.invoice.pdf_version_hash

            # Re-prime with constant default issuer config so step 5 isolates customer change
            resp = api_client.get(url)
            assert spy_render.call_count == 6
            self.invoice.refresh_from_db()
            assert self.invoice.pdf_version_hash != prev_hash
            prev_hash = self.invoice.pdf_version_hash

            # 5. Update customer details (issuer constant)
            updated_customer = dict(self.invoice.customer_details)
            updated_customer["name"] = "Alicia Builder"
            Invoices.filter(pk=self.invoice.pk).update(
                customer_details=updated_customer
            )
            resp = api_client.get(url)
            assert spy_render.call_count == 7
            text = extract_pdf_text(_read_streaming_bytes(resp))
            assert "Alicia Builder" in text
            self.invoice.refresh_from_db()
            assert self.invoice.pdf_version_hash != prev_hash

            # 6. Update invoice status
            Invoices.filter(pk=self.invoice.pk).update(status="void")
            resp = api_client.get(url)
            assert spy_render.call_count == 8
            assert "VOID" in extract_pdf_text(_read_streaming_bytes(resp))

            # Repeat unchanged request -> NO regeneration
            api_client.get(url)
            assert spy_render.call_count == 8

    def test_updating_subscription_plan_invalidates_derived_line_item_pdf(
        self, api_client: Any
    ) -> None:
        derived_inv = Invoices.create(
            user=self.owner,
            organization=self.org,
            amount=Decimal("50.00"),
            status="paid",
        )
        api_client.force_authenticate(user=self.owner)
        url = reverse("invoice-download", kwargs={"pk": derived_inv.pk})

        with patch(
            "apps.billing.pdf_service.render_invoice_pdf",
            wraps=render_invoice_pdf,
        ) as spy_render:
            first_resp = api_client.get(url)
            assert "Team Plan" in extract_pdf_text(_read_streaming_bytes(first_resp))
            assert spy_render.call_count == 1

            Plans.filter(pk=self.plan.pk).update(name="Enterprise Plan")
            second_resp = api_client.get(url)
            assert "Enterprise Plan" in extract_pdf_text(
                _read_streaming_bytes(second_resp)
            )
            assert spy_render.call_count == 2

    def test_unrelated_changes_do_not_invalidate_cached_pdf(
        self, api_client: Any
    ) -> None:
        api_client.force_authenticate(user=self.owner)
        url = reverse("invoice-download", kwargs={"pk": self.invoice.pk})

        with patch(
            "apps.billing.pdf_service.render_invoice_pdf",
            wraps=render_invoice_pdf,
        ) as spy_render:
            api_client.get(url)
            assert spy_render.call_count == 1

            # Create another invoice & update another organization & list invoices
            Invoices.create(
                user=self.outsider,
                amount=Decimal("99.00"),
                status="paid",
            )
            Orgs.filter(pk=self.other_org.pk).update(name="Beta Renamed")
            api_client.get(reverse("invoice-list"))

            # Downloading original invoice must still reuse cache
            resp = api_client.get(url)
            assert resp.status_code == 200
            assert spy_render.call_count == 1

    def test_missing_file_on_disk_triggers_clean_regeneration(
        self, api_client: Any
    ) -> None:
        api_client.force_authenticate(user=self.owner)
        url = reverse("invoice-download", kwargs={"pk": self.invoice.pk})
        api_client.get(url)
        self.invoice.refresh_from_db()
        disk_path = self.invoice.pdf_file.path
        assert os.path.exists(disk_path)

        os.remove(disk_path)
        assert not os.path.exists(disk_path)

        resp = api_client.get(url)
        assert resp.status_code == 200
        text = extract_pdf_text(_read_streaming_bytes(resp))
        assert "INV-2026-0001" in text
        self.invoice.refresh_from_db()
        assert os.path.exists(self.invoice.pdf_file.path)

    def test_webhook_invoice_paid_populates_metadata_and_invalidates_open_pdf(
        self, api_client: Any
    ) -> None:
        failed_payload = {
            "id": "evt_pdf_fail_1",
            "type": "invoice.payment_failed",
            "created": 1800000100,
            "data": {
                "object": {
                    "id": "in_settle_pdf",
                    "number": "INV-SETTLE-1",
                    "customer": "cus_alice_pdf",
                    "amount_due": 6000,
                    "currency": "usd",
                }
            },
        }
        assert (
            api_client.post(
                reverse("stripe-webhook"),
                data=json.dumps(failed_payload),
                content_type="application/json",
            ).status_code
            == 200
        )
        inv = Invoices.get(stripe_invoice_id="in_settle_pdf")

        # Download while open -> caches OPEN PDF
        api_client.force_authenticate(user=self.owner)
        dl_url = reverse("invoice-download", kwargs={"pk": inv.pk})
        open_resp = api_client.get(dl_url)
        assert "OPEN" in extract_pdf_text(_read_streaming_bytes(open_resp))
        inv.refresh_from_db()
        open_hash = inv.pdf_version_hash

        # Now invoice.paid webhook arrives with tax and line items
        api_client.force_authenticate(user=None)
        paid_payload = {
            "id": "evt_pdf_paid_1",
            "type": "invoice.paid",
            "created": 1800000200,
            "data": {
                "object": {
                    "id": "in_settle_pdf",
                    "number": "INV-SETTLE-1",
                    "customer": "cus_alice_pdf",
                    "subtotal": 5000,
                    "tax": 1000,
                    "total_tax_amounts": [
                        {
                            "amount": 1000,
                            "tax_rate": {"display_name": "VAT", "percentage": 20.0},
                        }
                    ],
                    "amount_paid": 6000,
                    "currency": "usd",
                    "charge": "ch_settle_pdf",
                    "lines": {
                        "data": [
                            {
                                "description": "Team Plan Annual",
                                "quantity": 1,
                                "amount": 5000,
                                "price": {"unit_amount": 5000},
                            }
                        ]
                    },
                }
            },
        }
        assert (
            api_client.post(
                reverse("stripe-webhook"),
                data=json.dumps(paid_payload),
                content_type="application/json",
            ).status_code
            == 200
        )

        api_client.force_authenticate(user=self.owner)
        paid_resp = api_client.get(dl_url)
        assert paid_resp.status_code == 200
        paid_text = extract_pdf_text(_read_streaming_bytes(paid_resp))
        assert "PAID" in paid_text
        assert "Team Plan Annual" in paid_text
        assert "VAT (20%)" in paid_text
        assert "$10.00" in paid_text
        assert "$60.00" in paid_text

        inv.refresh_from_db()
        assert inv.pdf_version_hash != open_hash


class TestConcurrentInvoicePDFGeneration(TransactionTestCase):
    def test_concurrent_downloads_generate_once_and_return_identical_pdfs(
        self,
    ) -> None:
        user = _make_user("concurrent_user", email="concurrent@example.com")
        invoice = Invoices.create(
            user=user,
            stripe_invoice_id="in_concurrent_1",
            amount=Decimal("42.00"),
            status="paid",
        )
        url = reverse("invoice-download", kwargs={"pk": invoice.pk})

        def _fetch() -> tuple[bytes, bool]:
            try:
                pdf_bytes, _, regenerated = ensure_invoice_pdf(invoice.pk)
                return pdf_bytes, regenerated
            finally:
                connection.close()

        with patch(
            "apps.billing.pdf_service.render_invoice_pdf",
            wraps=render_invoice_pdf,
        ) as spy_render:
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: _fetch(), range(4)))

            assert spy_render.call_count == 1
            assert sum(1 for _, regen in results if regen) == 1
            for payload, _ in results:
                assert payload == results[0][0]
                assert "in_concurrent_1" in extract_pdf_text(payload)

            client: Any = APIClient()
            client.force_authenticate(user=user)
            resp = client.get(url)
            assert resp.status_code == 200
            assert _read_streaming_bytes(resp) == results[0][0]
            assert spy_render.call_count == 1


@pytest.mark.django_db
class TestCodeRabbitReviewRegressions:
    """Regression tests covering all 12 CodeRabbit findings on PR #3849."""

    @pytest.fixture(autouse=True)
    def setup_regression_data(self) -> None:
        self.org_a = Orgs.create(name="Org Alpha")
        self.org_b = Orgs.create(name="Org Beta")

        self.customer = _make_user(
            "reg_customer",
            email="customer@alpha.org",
            first_name="Carla",
            last_name="Customer",
            organization=self.org_a,
            org_role=OrganizationMembership.ROLE_MEMBER,
        )
        self.admin_a = _make_user(
            "reg_admin_a",
            email="admin@alpha.org",
            organization=self.org_a,
            org_role=OrganizationMembership.ROLE_ADMIN,
        )
        self.admin_b = _make_user(
            "reg_admin_b",
            email="admin@beta.org",
            organization=self.org_b,
            org_role=OrganizationMembership.ROLE_ADMIN,
        )
        self.plan = Plans.create(
            name="Pro Plan",
            stripe_price_id="price_reg_pro",
            price=Decimal("30.00"),
            features=["All Features"],
        )
        self.sub = Subscriptions.create(
            user=self.customer,
            stripe_customer_id="cus_reg_123",
            stripe_subscription_id="sub_reg_123",
            plan=self.plan,
            active=True,
            status="active",
        )

    def test_invoice_row_lock_uses_no_joins_on_cold_miss(self) -> None:
        """Issue 1 / Finding 6: select_for_update() must lock only billing_invoice without joins."""
        inv = Invoices.create(
            user=self.customer,
            organization=None,
            stripe_invoice_id="in_lock_no_join",
            amount=Decimal("30.00"),
            status="paid",
        )
        Invoices.filter(pk=inv.pk).update(organization=None)
        inv.refresh_from_db()

        from django.db.models.query import QuerySet

        orig_sfu = QuerySet.select_for_update
        orig_fetch_all = QuerySet._fetch_all
        executed_locking_queries: list[tuple[str, bool]] = []

        def _spy_sfu(qs_self: Any, *args: Any, **kwargs: Any) -> Any:
            return orig_sfu(qs_self, *args, **kwargs)

        def _spy_fetch_all(qs_self: Any) -> Any:
            if qs_self.query.select_for_update:
                executed_locking_queries.append(
                    (qs_self.model.__name__, bool(qs_self.query.select_related))
                )
            return orig_fetch_all(qs_self)

        with (
            patch.object(QuerySet, "select_for_update", _spy_sfu),
            patch.object(QuerySet, "_fetch_all", _spy_fetch_all),
        ):
            pdf_bytes, _, regenerated = ensure_invoice_pdf(inv.pk)

        assert regenerated is True
        assert executed_locking_queries == [("Invoice", False)]
        assert "in_lock_no_join" in extract_pdf_text(pdf_bytes)

    def test_payment_failed_webhook_locks_subscription_without_joins(
        self, api_client: Any
    ) -> None:
        """Issue 2 / Finding 6: invoice.payment_failed must lock CustomerSubscription without joins."""
        from django.db.models.query import QuerySet

        orig_sfu = QuerySet.select_for_update
        orig_fetch_all = QuerySet._fetch_all
        executed_locking_queries: list[tuple[str, bool]] = []

        def _spy_sfu(qs_self: Any, *args: Any, **kwargs: Any) -> Any:
            return orig_sfu(qs_self, *args, **kwargs)

        def _spy_fetch_all(qs_self: Any) -> Any:
            if qs_self.query.select_for_update:
                executed_locking_queries.append(
                    (qs_self.model.__name__, bool(qs_self.query.select_related))
                )
            return orig_fetch_all(qs_self)

        payload = {
            "id": "evt_reg_failed_1",
            "type": "invoice.payment_failed",
            "created": int(timezone.now().timestamp()),
            "data": {
                "object": {
                    "id": "in_reg_failed_1",
                    "customer": "cus_reg_123",
                    "amount_due": 3000,
                    "currency": "usd",
                }
            },
        }
        with (
            patch.object(QuerySet, "select_for_update", _spy_sfu),
            patch.object(QuerySet, "_fetch_all", _spy_fetch_all),
        ):
            resp = api_client.post(
                reverse("stripe-webhook"),
                data=json.dumps(payload),
                content_type="application/json",
            )
            assert resp.status_code == 200
            dup_resp = api_client.post(
                reverse("stripe-webhook"),
                data=json.dumps(payload),
                content_type="application/json",
            )
            assert dup_resp.status_code == 200

        sub_sfu = [
            has_sr
            for model, has_sr in executed_locking_queries
            if model == "CustomerSubscription"
        ]
        assert sub_sfu and all(not has_sr for has_sr in sub_sfu)

        self.sub.refresh_from_db()
        assert self.sub.status == "past_due"
        inv = Invoices.get(stripe_invoice_id="in_reg_failed_1")
        assert inv.status == "open"
        payments: Any = Payment._default_manager
        assert (
            payments.filter(stripe_charge_id="ch_failed_in_reg_failed_1").count() == 1
        )

    def test_historical_null_org_invoice_not_exposed_to_new_org_admin(
        self, api_client: Any
    ) -> None:
        """Issue 3: organization_id=NULL invoices must not be exposed via current profile org."""
        historical_inv = Invoices.create(
            user=self.customer,
            stripe_invoice_id="in_hist_null_1",
            amount=Decimal("25.00"),
            status="paid",
        )
        Invoices.filter(pk=historical_inv.pk).update(organization=None)

        # Customer moves from Org Alpha to Org Beta.
        Memberships.filter(user=self.customer, organization=self.org_a).delete()
        Memberships.create(
            user=self.customer,
            organization=self.org_b,
            role=OrganizationMembership.ROLE_MEMBER,
        )
        Profiles.filter(user=self.customer).update(organization=self.org_b)

        # Admin of Org Beta must NOT list, retrieve, or download the unresolved invoice.
        api_client.force_authenticate(user=self.admin_b)
        list_resp = api_client.get(reverse("invoice-list"))
        assert list_resp.status_code == 200
        payload = list_resp.json()
        items = (
            payload.get("results", payload) if isinstance(payload, dict) else payload
        )
        ids = {item["id"] for item in items}
        assert historical_inv.pk not in ids
        assert (
            api_client.get(
                reverse("invoice-detail", kwargs={"pk": historical_inv.pk})
            ).status_code
            == 404
        )
        assert (
            api_client.get(
                reverse("invoice-download", kwargs={"pk": historical_inv.pk})
            ).status_code
            == 404
        )

        # Owner still has access, and PDF does NOT print Org Beta as customer org.
        api_client.force_authenticate(user=self.customer)
        dl_resp = api_client.get(
            reverse("invoice-download", kwargs={"pk": historical_inv.pk})
        )
        assert dl_resp.status_code == 200
        text = extract_pdf_text(_read_streaming_bytes(dl_resp))
        assert "in_hist_null_1" in text
        assert "Org Beta" not in text

        # Superuser (platform admin) retains access.
        superuser = _make_user("reg_super", is_superuser=True)
        api_client.force_authenticate(user=superuser)
        assert (
            api_client.get(
                reverse("invoice-download", kwargs={"pk": historical_inv.pk})
            ).status_code
            == 200
        )

    def test_redis_cache_read_and_write_failures_are_non_fatal(
        self, api_client: Any
    ) -> None:
        """Issue 4: Redis cache.get/cache.set failures must not cause HTTP 500."""
        inv = Invoices.create(
            user=self.customer,
            organization=self.org_a,
            stripe_invoice_id="in_redis_resilient",
            amount=Decimal("40.00"),
            status="paid",
        )
        api_client.force_authenticate(user=self.customer)
        url = reverse("invoice-download", kwargs={"pk": inv.pk})

        # Cold generation succeeds even when both cache.get and cache.set raise.
        class _BrokenCache:
            def get(self, *args: Any, **kwargs: Any) -> Any:
                raise ConnectionError("Redis down")

            def set(self, *args: Any, **kwargs: Any) -> None:
                raise ConnectionError("Redis down")

        with patch("apps.billing.pdf_service.cache", _BrokenCache()):
            first_resp = api_client.get(url)
            assert first_resp.status_code == 200
            assert "in_redis_resilient" in extract_pdf_text(
                _read_streaming_bytes(first_resp)
            )

            # Subsequent request reads stored PDF from disk without regenerating.
            with patch("apps.billing.pdf_service.render_invoice_pdf") as no_render:
                second_resp = api_client.get(url)
                assert second_resp.status_code == 200
                no_render.assert_not_called()

    def test_download_rechecks_permission_against_rendered_invoice(
        self, api_client: Any
    ) -> None:
        """Issue 5: permission must be checked against the exact rendered_invoice."""
        inv = Invoices.create(
            user=self.customer,
            organization=self.org_a,
            stripe_invoice_id="in_race_perm",
            amount=Decimal("30.00"),
            status="paid",
        )
        api_client.force_authenticate(user=self.admin_a)
        url = reverse("invoice-download", kwargs={"pk": inv.pk})

        from apps.billing import pdf_service as real_pdf_service

        def _mutating_ensure(invoice_arg: Invoice) -> tuple[bytes, Invoice, bool]:
            pdf_bytes, rendered, regen = real_pdf_service.ensure_invoice_pdf(
                invoice_arg
            )
            # Simulate invoice org moving to Org Beta before returning rendered_invoice.
            Invoices.filter(pk=rendered.pk).update(organization=self.org_b)
            rendered.refresh_from_db()
            return pdf_bytes, rendered, regen

        with patch(
            "apps.billing.views.ensure_invoice_pdf", side_effect=_mutating_ensure
        ):
            resp = api_client.get(url)
        assert resp.status_code == 403

    def test_staff_and_rbac_permission_boundaries(self, api_client: Any) -> None:
        """Issue 6 & Comment #6: staff without orgs is NOT global; explicit grants & scoped RBAC work."""
        inv_a = Invoices.create(
            user=self.customer,
            organization=self.org_a,
            stripe_invoice_id="in_perm_a",
            amount=Decimal("30.00"),
            status="paid",
        )
        inv_b = Invoices.create(
            user=_make_user(
                "beta_user",
                organization=self.org_b,
                org_role=OrganizationMembership.ROLE_MEMBER,
            ),
            organization=self.org_b,
            stripe_invoice_id="in_perm_b",
            amount=Decimal("30.00"),
            status="paid",
        )

        # 1. Staff with NO org memberships must NOT have global access.
        unscoped_staff = _make_user("unscoped_staff", is_staff=True)
        api_client.force_authenticate(user=unscoped_staff)
        staff_list = api_client.get(reverse("invoice-list")).json()
        staff_items = (
            staff_list.get("results", staff_list)
            if isinstance(staff_list, dict)
            else staff_list
        )
        assert staff_items == []
        assert (
            api_client.get(
                reverse("invoice-download", kwargs={"pk": inv_a.pk})
            ).status_code
            == 404
        )

        # 2. Tenant-scoped staff can access only their own org's invoice.
        tenant_staff = _make_user(
            "tenant_staff",
            is_staff=True,
            organization=self.org_a,
            org_role=OrganizationMembership.ROLE_MEMBER,
        )
        api_client.force_authenticate(user=tenant_staff)
        assert (
            api_client.get(
                reverse("invoice-download", kwargs={"pk": inv_a.pk})
            ).status_code
            == 200
        )
        assert (
            api_client.get(
                reverse("invoice-download", kwargs={"pk": inv_b.pk})
            ).status_code
            == 404
        )

        # 3. Explicit platform-wide billing permission grant allows global access.
        perms_mgr: Any = Permission._default_manager
        roles_mgr: Any = Role._default_manager
        user_roles_mgr: Any = UserRole._default_manager
        perm, _ = perms_mgr.get_or_create(slug="billing.view_all_invoices")
        global_billing_role, _ = roles_mgr.get_or_create(name="Billing Auditor")
        global_billing_role.permissions.add(perm)
        global_auditor = _make_user("global_auditor")
        user_roles_mgr.create(
            user=global_auditor, role=global_billing_role, organization=None
        )
        api_client.force_authenticate(user=global_auditor)
        assert (
            api_client.get(
                reverse("invoice-download", kwargs={"pk": inv_a.pk})
            ).status_code
            == 200
        )
        assert (
            api_client.get(
                reverse("invoice-download", kwargs={"pk": inv_b.pk})
            ).status_code
            == 200
        )

        # 4. Comment #6: owner moved to Org B but retains scoped RBAC Admin role in Org A.
        admin_role, _ = roles_mgr.get_or_create(name="Admin")
        user_roles_mgr.create(
            user=self.customer, role=admin_role, organization=self.org_a
        )
        Memberships.filter(user=self.customer, organization=self.org_a).delete()
        Memberships.create(
            user=self.customer,
            organization=self.org_b,
            role=OrganizationMembership.ROLE_MEMBER,
        )
        Profiles.filter(user=self.customer).update(organization=self.org_b)

        api_client.force_authenticate(user=self.customer)
        assert (
            api_client.get(
                reverse("invoice-download", kwargs={"pk": inv_a.pk})
            ).status_code
            == 200
        )

    def test_basil_invoice_total_taxes_extracted_and_rendered(
        self, api_client: Any
    ) -> None:
        """Comment #7: Basil-shaped invoices with total_taxes must record and render taxes."""
        payload = {
            "id": "evt_basil_tax_1",
            "type": "invoice.paid",
            "created": int(timezone.now().timestamp()),
            "data": {
                "object": {
                    "id": "in_basil_tax_1",
                    "number": "INV-BASIL-01",
                    "customer": "cus_reg_123",
                    "amount_paid": 12000,
                    "subtotal": 10000,
                    "currency": "usd",
                    "total_taxes": [
                        {
                            "amount": 2000,
                            "type": "tax_rate_details",
                            "tax_rate_details": {"tax_rate": "txr_basil_1"},
                        },
                        {
                            "amount": 999,
                            "type": "other_adjustment",
                        },
                    ],
                    "lines": {
                        "has_more": False,
                        "data": [
                            {
                                "id": "il_basil_1",
                                "description": "Basil Pro Seat",
                                "quantity": 1,
                                "amount": 10000,
                                "price": {"unit_amount": 10000},
                            }
                        ],
                    },
                }
            },
        }
        resp = api_client.post(
            reverse("stripe-webhook"),
            data=json.dumps(payload),
            content_type="application/json",
        )
        assert resp.status_code == 200

        inv = Invoices.get(stripe_invoice_id="in_basil_tax_1")
        assert inv.tax_amount == Decimal("20.00")
        assert len(inv.tax_details) == 1
        assert inv.tax_details[0]["amount"] == "20.00"

        api_client.force_authenticate(user=self.customer)
        dl_resp = api_client.get(reverse("invoice-download", kwargs={"pk": inv.pk}))
        assert dl_resp.status_code == 200
        text = extract_pdf_text(_read_streaming_bytes(dl_resp))
        assert "Basil Pro Seat" in text
        assert "$20.00" in text
        assert "$120.00" in text

    def test_paginated_and_non_paginated_stripe_line_items(
        self, api_client: Any
    ) -> None:
        """Issue 7: fetch all line-item pages when has_more=True; no extra call when False."""
        with patch(
            "apps.billing.services.stripe.Invoice.list_lines"
        ) as mock_list_lines:
            non_paginated = {
                "id": "evt_no_page",
                "type": "invoice.paid",
                "created": int(timezone.now().timestamp()),
                "data": {
                    "object": {
                        "id": "in_no_page",
                        "customer": "cus_reg_123",
                        "amount_paid": 3000,
                        "subtotal": 3000,
                        "currency": "usd",
                        "lines": {
                            "has_more": False,
                            "data": [
                                {
                                    "id": "il_1",
                                    "description": "Single Item",
                                    "quantity": 1,
                                    "amount": 3000,
                                    "price": {"unit_amount": 3000},
                                }
                            ],
                        },
                    }
                },
            }
            assert (
                api_client.post(
                    reverse("stripe-webhook"),
                    data=json.dumps(non_paginated),
                    content_type="application/json",
                ).status_code
                == 200
            )
            mock_list_lines.assert_not_called()

        with patch(
            "apps.billing.services.stripe.Invoice.list_lines",
            return_value={
                "has_more": False,
                "data": [
                    {
                        "id": "il_page_2",
                        "description": "Add-on Storage",
                        "quantity": 2,
                        "amount": 2000,
                        "price": {"unit_amount": 1000},
                    }
                ],
            },
        ) as mock_list_lines:
            paginated = {
                "id": "evt_paged_1",
                "type": "invoice.paid",
                "created": int(timezone.now().timestamp()),
                "data": {
                    "object": {
                        "id": "in_paged_1",
                        "customer": "cus_reg_123",
                        "amount_paid": 5000,
                        "subtotal": 5000,
                        "currency": "usd",
                        "lines": {
                            "has_more": True,
                            "data": [
                                {
                                    "id": "il_page_1",
                                    "description": "Base Seat",
                                    "quantity": 1,
                                    "amount": 3000,
                                    "price": {"unit_amount": 3000},
                                }
                            ],
                        },
                    }
                },
            }
            assert (
                api_client.post(
                    reverse("stripe-webhook"),
                    data=json.dumps(paginated),
                    content_type="application/json",
                ).status_code
                == 200
            )
            mock_list_lines.assert_called_once_with(
                "in_paged_1", starting_after="il_page_1", limit=100
            )

        inv = Invoices.get(stripe_invoice_id="in_paged_1")
        assert len(inv.line_items) == 2
        api_client.force_authenticate(user=self.customer)
        dl_resp = api_client.get(reverse("invoice-download", kwargs={"pk": inv.pk}))
        assert dl_resp.status_code == 200
        text = extract_pdf_text(_read_streaming_bytes(dl_resp))
        assert "Base Seat" in text
        assert "Add-on Storage" in text
        assert "$50.00" in text

        # 1. Direct helper check: 1st extra page succeeds, 2nd extra page fails -> propagates.
        from apps.billing.models import StripeEvent
        from apps.billing.services import (
            InvoiceLinePaginationError,
            extract_stripe_invoice_metadata,
        )

        partial_invoice = {
            "id": "in_paged_partial_err",
            "customer": "cus_reg_123",
            "amount_paid": 6000,
            "subtotal": 6000,
            "currency": "usd",
            "lines": {
                "has_more": True,
                "data": [
                    {
                        "id": "il_p_1",
                        "description": "Page 1 Item",
                        "quantity": 1,
                        "amount": 2000,
                        "price": {"unit_amount": 2000},
                    }
                ],
            },
        }
        with patch(
            "apps.billing.services.stripe.Invoice.list_lines",
            side_effect=[
                {
                    "has_more": True,
                    "data": [
                        {
                            "id": "il_p_2",
                            "description": "Page 2 Item",
                            "quantity": 1,
                            "amount": 2000,
                            "price": {"unit_amount": 2000},
                        }
                    ],
                },
                RuntimeError("Stripe timeout on page 3"),
            ],
        ):
            with pytest.raises(InvoiceLinePaginationError):
                extract_stripe_invoice_metadata(self.sub, partial_invoice)

        # 2. Webhook failure rolls back Invoice, Payment, and StripeEvent ledger so Stripe can retry.
        failed_page = {
            "id": "evt_paged_err",
            "type": "invoice.paid",
            "created": int(timezone.now().timestamp()),
            "data": {
                "object": {
                    "id": "in_paged_err",
                    "customer": "cus_reg_123",
                    "amount_paid": 5000,
                    "subtotal": 5000,
                    "currency": "usd",
                    "charge": "ch_paged_err",
                    "lines": {
                        "has_more": True,
                        "data": [
                            {
                                "id": "il_err_1",
                                "description": "First Page Item",
                                "quantity": 1,
                                "amount": 3000,
                                "price": {"unit_amount": 3000},
                            }
                        ],
                    },
                }
            },
        }
        stripe_events: Any = StripeEvent._default_manager
        payments: Any = Payment._default_manager

        with patch(
            "apps.billing.services.stripe.Invoice.list_lines",
            side_effect=RuntimeError("Stripe timeout"),
        ):
            fail_resp = api_client.post(
                reverse("stripe-webhook"),
                data=json.dumps(failed_page),
                content_type="application/json",
            )
        assert fail_resp.status_code == 500
        assert not Invoices.filter(stripe_invoice_id="in_paged_err").exists()
        assert not payments.filter(stripe_charge_id="ch_paged_err").exists()
        assert not stripe_events.filter(event_id="evt_paged_err").exists()

        # 3. Subsequent retry retrieves all pages, commits once, and renders all line items.
        with patch(
            "apps.billing.services.stripe.Invoice.list_lines",
            return_value={
                "has_more": False,
                "data": [
                    {
                        "id": "il_err_2",
                        "description": "Second Page Item",
                        "quantity": 1,
                        "amount": 2000,
                        "price": {"unit_amount": 2000},
                    }
                ],
            },
        ) as retry_list_lines:
            retry_resp = api_client.post(
                reverse("stripe-webhook"),
                data=json.dumps(failed_page),
                content_type="application/json",
            )
            assert retry_resp.status_code == 200
            retry_list_lines.assert_called_once_with(
                "in_paged_err", starting_after="il_err_1", limit=100
            )

            # Duplicate delivery after commit stays idempotent.
            dup_resp = api_client.post(
                reverse("stripe-webhook"),
                data=json.dumps(failed_page),
                content_type="application/json",
            )
            assert dup_resp.status_code == 200
            assert retry_list_lines.call_count == 1

        retried_inv = Invoices.get(stripe_invoice_id="in_paged_err")
        assert [item["description"] for item in retried_inv.line_items] == [
            "First Page Item",
            "Second Page Item",
        ]
        assert payments.filter(stripe_charge_id="ch_paged_err").count() == 1
        assert stripe_events.filter(event_id="evt_paged_err").count() == 1

        api_client.force_authenticate(user=self.customer)
        retried_dl = api_client.get(
            reverse("invoice-download", kwargs={"pk": retried_inv.pk})
        )
        assert retried_dl.status_code == 200
        retried_text = extract_pdf_text(_read_streaming_bytes(retried_dl))
        assert "First Page Item" in retried_text
        assert "Second Page Item" in retried_text
        assert "$50.00" in retried_text

    def test_settlement_preserves_original_billed_organization(
        self, api_client: Any
    ) -> None:
        """Issue 8: settling an open invoice must preserve its originally billed organization."""
        open_inv = Invoices.create(
            user=self.customer,
            organization=self.org_a,
            stripe_invoice_id="in_settle_org_keep",
            amount=Decimal("30.00"),
            status="open",
        )
        # Customer moves to Org Beta before payment succeeds.
        Memberships.filter(user=self.customer, organization=self.org_a).delete()
        Memberships.create(
            user=self.customer,
            organization=self.org_b,
            role=OrganizationMembership.ROLE_MEMBER,
        )
        Profiles.filter(user=self.customer).update(organization=self.org_b)

        paid_payload = {
            "id": "evt_settle_org_keep",
            "type": "invoice.paid",
            "created": int(timezone.now().timestamp()),
            "data": {
                "object": {
                    "id": "in_settle_org_keep",
                    "customer": "cus_reg_123",
                    "amount_paid": 3000,
                    "currency": "usd",
                    "charge": "ch_settle_org_keep",
                }
            },
        }
        assert (
            api_client.post(
                reverse("stripe-webhook"),
                data=json.dumps(paid_payload),
                content_type="application/json",
            ).status_code
            == 200
        )

        open_inv.refresh_from_db()
        assert open_inv.status == "paid"
        assert open_inv.organization_id == self.org_a.pk

        api_client.force_authenticate(user=self.admin_a)
        assert (
            api_client.get(
                reverse("invoice-download", kwargs={"pk": open_inv.pk})
            ).status_code
            == 200
        )
        api_client.force_authenticate(user=self.admin_b)
        assert (
            api_client.get(
                reverse("invoice-download", kwargs={"pk": open_inv.pk})
            ).status_code
            == 404
        )

    def test_orphaned_replacement_pdf_cleaned_up_on_db_save_failure(
        self, api_client: Any
    ) -> None:
        """Issue 10: failed DB update removes new orphaned file and preserves old valid PDF."""
        inv = Invoices.create(
            user=self.customer,
            organization=self.org_a,
            stripe_invoice_id="in_orphan_cleanup",
            amount=Decimal("30.00"),
            status="open",
        )
        api_client.force_authenticate(user=self.customer)
        url = reverse("invoice-download", kwargs={"pk": inv.pk})

        assert api_client.get(url).status_code == 200
        inv.refresh_from_db()
        old_name = inv.pdf_file.name
        old_hash = inv.pdf_version_hash
        storage = inv.pdf_file.storage
        assert storage.exists(old_name)

        # Trigger regeneration by changing invoice status.
        Invoices.filter(pk=inv.pk).update(status="paid")
        saved_names: list[str] = []
        orig_save = storage.save

        def _spy_storage_save(name: str, content: Any, **kwargs: Any) -> str:
            saved_name = orig_save(name, content, **kwargs)
            saved_names.append(saved_name)
            return saved_name

        with (
            patch.object(storage, "save", side_effect=_spy_storage_save),
            patch.object(Invoice, "save", side_effect=RuntimeError("DB update failed")),
        ):
            resp = api_client.get(url)
        assert resp.status_code == 500
        assert len(saved_names) == 1
        actual_new_name = saved_names[0]
        assert actual_new_name != old_name

        inv.refresh_from_db()
        assert inv.pdf_file.name == old_name
        assert inv.pdf_version_hash == old_hash
        assert storage.exists(old_name)
        assert not storage.exists(actual_new_name)

    def test_currency_minor_units_for_zero_decimal_and_two_decimal_currencies(
        self, api_client: Any
    ) -> None:
        """Finding 1: JPY uses 0-decimal minor units while USD/EUR use 2-decimal minor units."""
        jpy_payload = {
            "id": "evt_jpy_1",
            "type": "invoice.paid",
            "created": int(timezone.now().timestamp()),
            "data": {
                "object": {
                    "id": "in_jpy_1",
                    "number": "INV-JPY-01",
                    "customer": "cus_reg_123",
                    "amount_paid": 1000,
                    "total": 1000,
                    "subtotal_excluding_tax": 1000,
                    "currency": "jpy",
                    "lines": {
                        "has_more": False,
                        "data": [
                            {
                                "id": "il_jpy_1",
                                "description": "Tokyo Seat",
                                "quantity": 1,
                                "amount": 1000,
                                "price": {"unit_amount": 1000},
                            }
                        ],
                    },
                }
            },
        }
        assert (
            api_client.post(
                reverse("stripe-webhook"),
                data=json.dumps(jpy_payload),
                content_type="application/json",
            ).status_code
            == 200
        )
        jpy_inv = Invoices.get(stripe_invoice_id="in_jpy_1")
        assert jpy_inv.amount == Decimal("1000.00")
        assert jpy_inv.total_amount == Decimal("1000.00")

        api_client.force_authenticate(user=self.customer)
        jpy_resp = api_client.get(
            reverse("invoice-download", kwargs={"pk": jpy_inv.pk})
        )
        assert jpy_resp.status_code == 200
        jpy_text = extract_pdf_text(_read_streaming_bytes(jpy_resp))
        assert "JPY 1000" in jpy_text
        assert "JPY 10.00" not in jpy_text

        # Failed-payment webhook also converts zero-decimal currency accurately.
        jpy_fail = {
            "id": "evt_jpy_fail_1",
            "type": "invoice.payment_failed",
            "created": int(timezone.now().timestamp()) + 1,
            "data": {
                "object": {
                    "id": "in_jpy_fail_1",
                    "customer": "cus_reg_123",
                    "amount_due": 2500,
                    "total": 2500,
                    "currency": "jpy",
                }
            },
        }
        assert (
            api_client.post(
                reverse("stripe-webhook"),
                data=json.dumps(jpy_fail),
                content_type="application/json",
            ).status_code
            == 200
        )
        assert Invoices.get(stripe_invoice_id="in_jpy_fail_1").amount == Decimal(
            "2500.00"
        )

    def test_inclusive_tax_uses_subtotal_excluding_tax_and_separates_credit_totals(
        self, api_client: Any
    ) -> None:
        """Findings 2 & 5: prefer subtotal_excluding_tax and separate total_amount from amount_paid/due."""
        # Finding 2: inclusive tax (subtotal=12000, subtotal_excluding_tax=10000, tax=2000, total=12000).
        inclusive_payload = {
            "id": "evt_inclusive_tax_1",
            "type": "invoice.paid",
            "created": int(timezone.now().timestamp()),
            "data": {
                "object": {
                    "id": "in_inclusive_1",
                    "customer": "cus_reg_123",
                    "amount_paid": 12000,
                    "total": 12000,
                    "subtotal": 12000,
                    "subtotal_excluding_tax": 10000,
                    "tax": 2000,
                    "currency": "usd",
                }
            },
        }
        assert (
            api_client.post(
                reverse("stripe-webhook"),
                data=json.dumps(inclusive_payload),
                content_type="application/json",
            ).status_code
            == 200
        )
        inc_inv = Invoices.get(stripe_invoice_id="in_inclusive_1")
        assert inc_inv.subtotal == Decimal("100.00")
        assert inc_inv.tax_amount == Decimal("20.00")
        api_client.force_authenticate(user=self.customer)
        inc_text = extract_pdf_text(
            _read_streaming_bytes(
                api_client.get(reverse("invoice-download", kwargs={"pk": inc_inv.pk}))
            )
        )
        assert "$100.00" in inc_text
        assert "$20.00" in inc_text
        assert "$120.00" in inc_text
        assert "Adjustments:" not in inc_text

        # Finding 5: credit applied (total=10000, amount_paid=7500).
        credit_payload = {
            "id": "evt_credit_paid_1",
            "type": "invoice.paid",
            "created": int(timezone.now().timestamp()) + 1,
            "data": {
                "object": {
                    "id": "in_credit_paid_1",
                    "customer": "cus_reg_123",
                    "amount_paid": 7500,
                    "total": 10000,
                    "subtotal_excluding_tax": 10000,
                    "currency": "usd",
                    "charge": "ch_credit_paid_1",
                }
            },
        }
        assert (
            api_client.post(
                reverse("stripe-webhook"),
                data=json.dumps(credit_payload),
                content_type="application/json",
            ).status_code
            == 200
        )
        cred_inv = Invoices.get(stripe_invoice_id="in_credit_paid_1")
        assert cred_inv.total_amount == Decimal("100.00")
        assert cred_inv.amount == Decimal("75.00")
        cred_text = extract_pdf_text(
            _read_streaming_bytes(
                api_client.get(reverse("invoice-download", kwargs={"pk": cred_inv.pk}))
            )
        )
        assert "Total Amount (USD): $100.00" in cred_text
        assert "Amount Paid: $75.00" in cred_text
        assert "Adjustments:" not in cred_text

    def test_late_webhook_retry_uses_durable_billing_org_not_new_membership(
        self, api_client: Any
    ) -> None:
        """Finding 3: late webhook retry must not assign invoice to customer's newly joined org."""
        Subscriptions.filter(pk=self.sub.pk).update(organization=self.org_a)
        # Customer moves to Org Beta before the invoice.paid webhook arrives.
        Memberships.filter(user=self.customer, organization=self.org_a).delete()
        Memberships.create(
            user=self.customer,
            organization=self.org_b,
            role=OrganizationMembership.ROLE_MEMBER,
        )
        Profiles.filter(user=self.customer).update(organization=self.org_b)

        payload = {
            "id": "evt_late_retry_org",
            "type": "invoice.paid",
            "created": int(timezone.now().timestamp()),
            "data": {
                "object": {
                    "id": "in_late_retry_org",
                    "customer": "cus_reg_123",
                    "amount_paid": 3000,
                    "total": 3000,
                    "currency": "usd",
                }
            },
        }
        assert (
            api_client.post(
                reverse("stripe-webhook"),
                data=json.dumps(payload),
                content_type="application/json",
            ).status_code
            == 200
        )
        inv = Invoices.get(stripe_invoice_id="in_late_retry_org")
        assert inv.organization_id == self.org_a.pk

        api_client.force_authenticate(user=self.admin_a)
        assert (
            api_client.get(
                reverse("invoice-download", kwargs={"pk": inv.pk})
            ).status_code
            == 200
        )
        api_client.force_authenticate(user=self.admin_b)
        assert (
            api_client.get(
                reverse("invoice-download", kwargs={"pk": inv.pk})
            ).status_code
            == 404
        )

    def test_already_paid_invoice_skips_line_pagination_and_existing_failed_skips_metadata(
        self, api_client: Any
    ) -> None:
        """Findings 4, 10, & 11: skip pagination for already-paid/existing invoices; paginate outside lock."""
        # Finding 4: already-paid invoice skips list_lines even when has_more=True.
        Invoices.create(
            user=self.customer,
            organization=self.org_a,
            stripe_invoice_id="in_already_paid_skip",
            amount=Decimal("30.00"),
            status="paid",
        )
        with patch(
            "apps.billing.services.stripe.Invoice.list_lines",
            side_effect=AssertionError("Should not paginate already paid invoice"),
        ):
            paid_dup = {
                "id": "evt_already_paid_new_id",
                "type": "invoice.paid",
                "created": int(timezone.now().timestamp()),
                "data": {
                    "object": {
                        "id": "in_already_paid_skip",
                        "customer": "cus_reg_123",
                        "amount_paid": 3000,
                        "currency": "usd",
                        "lines": {
                            "has_more": True,
                            "data": [{"id": "il_skip", "amount": 3000}],
                        },
                    }
                },
            }
            assert (
                api_client.post(
                    reverse("stripe-webhook"),
                    data=json.dumps(paid_dup),
                    content_type="application/json",
                ).status_code
                == 200
            )

        # Finding 10: second payment_failed event for existing open invoice skips metadata pagination.
        Invoices.create(
            user=self.customer,
            organization=self.org_a,
            stripe_invoice_id="in_existing_open_fail",
            amount=Decimal("30.00"),
            status="open",
        )
        with patch(
            "apps.billing.services.stripe.Invoice.list_lines",
            side_effect=AssertionError("Should not paginate existing failed invoice"),
        ):
            fail_again = {
                "id": "evt_fail_existing_2",
                "type": "invoice.payment_failed",
                "created": int(timezone.now().timestamp()) + 5,
                "data": {
                    "object": {
                        "id": "in_existing_open_fail",
                        "customer": "cus_reg_123",
                        "amount_due": 3000,
                        "currency": "usd",
                        "lines": {
                            "has_more": True,
                            "data": [{"id": "il_skip_2", "amount": 3000}],
                        },
                    }
                },
            }
            assert (
                api_client.post(
                    reverse("stripe-webhook"),
                    data=json.dumps(fail_again),
                    content_type="application/json",
                ).status_code
                == 200
            )

        # Finding 11: for a NEW failed invoice, list_lines runs BEFORE subscription select_for_update lock.
        call_order: list[str] = []
        from django.db.models.query import QuerySet

        orig_sfu = QuerySet.select_for_update

        def _order_sfu(qs_self: Any, *args: Any, **kwargs: Any) -> Any:
            if qs_self.model.__name__ == "CustomerSubscription":
                call_order.append("lock_sub")
            return orig_sfu(qs_self, *args, **kwargs)

        def _order_list_lines(*args: Any, **kwargs: Any) -> dict[str, Any]:
            call_order.append("list_lines")
            return {
                "has_more": False,
                "data": [
                    {
                        "id": "il_new_fail_2",
                        "description": "Extra Item",
                        "quantity": 1,
                        "amount": 1000,
                        "price": {"unit_amount": 1000},
                    }
                ],
            }

        with (
            patch.object(QuerySet, "select_for_update", _order_sfu),
            patch(
                "apps.billing.services.stripe.Invoice.list_lines",
                side_effect=_order_list_lines,
            ),
        ):
            new_fail = {
                "id": "evt_new_fail_paged",
                "type": "invoice.payment_failed",
                "created": int(timezone.now().timestamp()) + 10,
                "data": {
                    "object": {
                        "id": "in_new_fail_paged",
                        "customer": "cus_reg_123",
                        "amount_due": 4000,
                        "total": 4000,
                        "currency": "usd",
                        "lines": {
                            "has_more": True,
                            "data": [
                                {
                                    "id": "il_new_fail_1",
                                    "description": "Base Item",
                                    "quantity": 1,
                                    "amount": 3000,
                                    "price": {"unit_amount": 3000},
                                }
                            ],
                        },
                    }
                },
            }
            assert (
                api_client.post(
                    reverse("stripe-webhook"),
                    data=json.dumps(new_fail),
                    content_type="application/json",
                ).status_code
                == 200
            )
        assert call_order.index("list_lines") < call_order.index("lock_sub")

    def test_removing_last_membership_restricts_old_org_invoices_and_private_storage_cleanup(
        self, api_client: Any
    ) -> None:
        """Findings 8 & 9: removing last membership denies old org invoices; PDFs use private storage."""
        # Finding 8: user with no profile org loses last membership -> old org invoice restricted, null org retained.
        solo_user = _make_user("solo_former_member")
        Memberships.create(
            organization=self.org_a,
            user=solo_user,
            role=OrganizationMembership.ROLE_MEMBER,
        )
        old_org_inv = Invoices.create(
            user=solo_user,
            organization=self.org_a,
            stripe_invoice_id="in_solo_org_a",
            amount=Decimal("20.00"),
            status="paid",
        )
        personal_inv = Invoices.create(
            user=solo_user,
            organization=None,
            stripe_invoice_id="in_solo_null",
            amount=Decimal("10.00"),
            status="paid",
        )
        Memberships.filter(user=solo_user, organization=self.org_a).delete()

        api_client.force_authenticate(user=solo_user)
        list_payload = api_client.get(reverse("invoice-list")).json()
        items = (
            list_payload.get("results", list_payload)
            if isinstance(list_payload, dict)
            else list_payload
        )
        listed_ids = {item["id"] for item in items}
        assert personal_inv.pk in listed_ids
        assert old_org_inv.pk not in listed_ids
        assert (
            api_client.get(
                reverse("invoice-download", kwargs={"pk": old_org_inv.pk})
            ).status_code
            == 404
        )
        assert (
            api_client.get(
                reverse("invoice-download", kwargs={"pk": personal_inv.pk})
            ).status_code
            == 200
        )

        # Finding 9: PDFs use private storage (not public default_storage) and clean up legacy public copies.
        from django.core.files.base import ContentFile
        from django.core.files.storage import default_storage

        personal_inv.refresh_from_db()
        assert personal_inv.pdf_file.storage is not default_storage
        with pytest.raises(ValueError):
            _ = personal_inv.pdf_file.url

        legacy_name = f"invoices/legacy_public_{personal_inv.pk}.pdf"
        default_storage.save(legacy_name, ContentFile(b"%PDF-1.4\nlegacy"))
        assert default_storage.exists(legacy_name)
        Invoices.filter(pk=personal_inv.pk).update(
            pdf_file=legacy_name, pdf_version_hash="stale_v2_hash"
        )
        from django.test import TestCase

        with TestCase.captureOnCommitCallbacks(execute=True):
            assert (
                api_client.get(
                    reverse("invoice-download", kwargs={"pk": personal_inv.pk})
                ).status_code
                == 200
            )
        assert not default_storage.exists(legacy_name)
