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
from apps.billing.models import CustomerSubscription, Invoice, SubscriptionPlan
from apps.billing.pdf_service import ensure_invoice_pdf, render_invoice_pdf
from apps.organizations.models import Organization, OrganizationMembership
from apps.rbac.models import Role, UserRole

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
            self.staff_admin,
            self.superuser,
        ):
            api_client.force_authenticate(user=actor)
            response = api_client.get(url)
            assert response.status_code == 200, f"Expected 200 for {actor.username}"
            assert response["Content-Type"] == "application/pdf"
            text = extract_pdf_text(_read_streaming_bytes(response))
            assert "INV-2026-0001" in text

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

            # 4. Update issuer organization settings
            with override_settings(BILLING_ORGANIZATION_NAME="Atelier Global 2.0"):
                resp = api_client.get(url)
                assert spy_render.call_count == 5
                text = extract_pdf_text(_read_streaming_bytes(resp))
                assert "Atelier Global 2.0" in text
                self.invoice.refresh_from_db()
                assert self.invoice.pdf_version_hash != prev_hash

            # 5. Update customer details
            User.objects.filter(pk=self.owner.pk).update(first_name="Alicia")
            resp = api_client.get(url)
            assert spy_render.call_count == 6
            self.invoice.refresh_from_db()
            assert self.invoice.pdf_version_hash

            # 6. Update invoice status
            Invoices.filter(pk=self.invoice.pk).update(status="void")
            resp = api_client.get(url)
            assert spy_render.call_count == 7
            assert "VOID" in extract_pdf_text(_read_streaming_bytes(resp))

            # Repeat unchanged request -> NO regeneration
            api_client.get(url)
            assert spy_render.call_count == 7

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
