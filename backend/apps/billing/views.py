import logging
from datetime import timedelta
from io import BytesIO
from typing import Any

import stripe
from django.conf import settings
from django.db.models import Q
from django.http import FileResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import permissions, views, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.resilience import (
    ServiceTemporarilyUnavailableError,
    call_with_circuit_breaker,
)

from .models import (
    Bounty,
    BountyClaim,
    CustomerSubscription,
    Invoice,
    OrganizationSponsor,
    SubscriptionPlan,
)
from .pdf_service import ensure_invoice_pdf, safe_invoice_filename
from .permissions import (
    IsInvoiceOwnerOrAuthorisedAdmin,
    can_user_access_invoice,
    get_admin_organization_ids,
    get_user_member_organization_ids,
    get_user_profile_organization_id,
    is_global_billing_admin,
)
from .serializers import (
    BountyClaimSerializer,
    BountySerializer,
    CustomerSubscriptionSerializer,
    InvoiceSerializer,
    OrganizationSponsorSerializer,
    SubscriptionPlanSerializer,
)
from .services import payout_bounty

logger = logging.getLogger(__name__)

stripe.api_key = getattr(settings, "STRIPE_SECRET_KEY", "sk_test_mock")


class PlanListView(views.APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        plans = SubscriptionPlan.objects.all()
        serializer = SubscriptionPlanSerializer(plans, many=True)
        return Response(serializer.data)


class CheckoutSessionView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        plan_id = request.data.get("plan_id")
        try:
            plan = SubscriptionPlan.objects.get(id=plan_id)
        except SubscriptionPlan.DoesNotExist:
            return Response({"error": "Plan not found"}, status=404)

        # Check if in mock / testing mode
        is_mock = (
            getattr(settings, "TESTING", False)
            or stripe.api_key == "sk_test_mock"
            or not stripe.api_key
        )

        checkout_org_id = get_user_profile_organization_id(request.user)
        if is_mock:
            # Instantly update subscription status locally for seamless local development
            sub, _ = CustomerSubscription.objects.get_or_create(
                user=request.user,
                defaults={
                    "stripe_customer_id": f"cus_mock_{request.user.id}",
                    "organization_id": checkout_org_id,
                },
            )
            if not sub.stripe_customer_id:
                sub.stripe_customer_id = f"cus_mock_{request.user.id}"
            if sub.organization_id is None and checkout_org_id is not None:
                sub.organization_id = checkout_org_id
            sub.stripe_subscription_id = f"sub_mock_{request.user.id}"
            sub.plan = plan
            sub.active = True
            sub.status = "active"
            sub.current_period_end = timezone.now() + timedelta(days=30)
            sub.payment_failed_at = None
            sub.save()

            checkout_url = settings.FRONTEND_URL + "/settings/billing?success=true"
            return Response({"checkout_url": checkout_url})

        try:
            sub, _ = CustomerSubscription.objects.get_or_create(
                user=request.user,
                defaults={
                    "stripe_customer_id": "",
                    "organization_id": checkout_org_id,
                },
            )
            if sub.organization_id is None and checkout_org_id is not None:
                sub.organization_id = checkout_org_id
                sub.save(update_fields=["organization"])

            if not sub.stripe_customer_id:
                stripe_customer = call_with_circuit_breaker(
                    "stripe",
                    stripe.Customer.create,
                    email=request.user.email,
                    metadata={"user_id": request.user.id},
                )
                sub.stripe_customer_id = stripe_customer.id
                sub.save()

            session_metadata: dict[str, Any] = {
                "user_id": request.user.id,
                "plan_id": plan.id,
            }
            sub_org_id = sub.organization_id or checkout_org_id
            session_kwargs: dict[str, Any] = {}
            if sub_org_id is not None:
                session_metadata["organization_id"] = str(sub_org_id)
                session_kwargs["subscription_data"] = {
                    "metadata": {"organization_id": str(sub_org_id)}
                }

            # If user already has a subscription active on Stripe, they should use Customer Portal
            # but if they want to subscribe to a new plan, create a checkout session
            session = call_with_circuit_breaker(
                "stripe",
                stripe.checkout.Session.create,
                customer=sub.stripe_customer_id,
                allowed_payment_method_types=["card"],
                line_items=[
                    {
                        "price": plan.stripe_price_id,
                        "quantity": 1,
                    }
                ],
                mode="subscription",
                success_url=settings.FRONTEND_URL + "/settings/billing?success=true",
                cancel_url=settings.FRONTEND_URL + "/settings/billing?canceled=true",
                metadata=session_metadata,
                **session_kwargs,
            )
            return Response({"checkout_url": session.url})
        except ServiceTemporarilyUnavailableError as e:
            return Response({"error": str(e)}, status=503)
        except Exception as e:
            return Response({"error": str(e)}, status=400)


class StripePortalView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        is_mock = (
            getattr(settings, "TESTING", False)
            or stripe.api_key == "sk_test_mock"
            or not stripe.api_key
        )

        if is_mock:
            return Response({"url": settings.FRONTEND_URL + "/settings/billing"})

        try:
            sub = request.user.subscription
            if not sub.stripe_customer_id:
                return Response(
                    {"error": "No billing profile found. Please subscribe first."},
                    status=400,
                )

            session = call_with_circuit_breaker(
                "stripe",
                stripe.billing_portal.Session.create,
                customer=sub.stripe_customer_id,
                return_url=settings.FRONTEND_URL + "/settings/billing",
            )
            return Response({"url": session.url})
        except ServiceTemporarilyUnavailableError as e:
            return Response({"error": str(e)}, status=503)
        except CustomerSubscription.DoesNotExist:
            return Response({"error": "No billing profile found"}, status=400)
        except Exception as e:
            return Response({"error": str(e)}, status=400)


class SubscriptionStatusView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            sub = request.user.subscription
            serializer = CustomerSubscriptionSerializer(sub)
            return Response(serializer.data)
        except CustomerSubscription.DoesNotExist:
            return Response(
                {
                    "active": False,
                    "status": "inactive",
                    "current_period_end": None,
                    "plan_name": None,
                    "stripe_customer_id": None,
                }
            )


class CancelSubscriptionView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        try:
            sub = request.user.subscription
            if not sub.stripe_subscription_id and not (
                getattr(settings, "TESTING", False)
                or stripe.api_key == "sk_test_mock"
                or not stripe.api_key
            ):
                return Response(
                    {"error": "No active Stripe subscription found"}, status=400
                )

            is_mock = (
                getattr(settings, "TESTING", False)
                or stripe.api_key == "sk_test_mock"
                or not stripe.api_key
            )
            if is_mock:
                sub.status = "canceled"
                sub.active = False
                sub.save()
                return Response({"status": "canceled_locally"})

            # Cancel on Stripe at period end
            call_with_circuit_breaker(
                "stripe",
                stripe.Subscription.modify,
                sub.stripe_subscription_id,
                cancel_at_period_end=True,
            )

            sub.status = "canceled"
            sub.active = False
            sub.save()
            return Response({"status": "canceled_at_period_end"})
        except CustomerSubscription.DoesNotExist:
            return Response({"error": "No active subscription found"}, status=400)
        except Exception as e:
            return Response({"error": str(e)}, status=400)


class InvoiceViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [permissions.IsAuthenticated, IsInvoiceOwnerOrAuthorisedAdmin]
    serializer_class = InvoiceSerializer

    def get_queryset(self):
        user = self.request.user
        qs = Invoice.objects.select_related(
            "user",
            "user__user_profile",
            "user__user_profile__organization",
            "user__subscription",
            "user__subscription__plan",
            "organization",
        ).order_by("-created_at")

        if is_global_billing_admin(user):
            return qs

        admin_org_ids = get_admin_organization_ids(user)
        member_org_ids = get_user_member_organization_ids(user)

        own_q: Any = Q(user=user) & (
            Q(organization__isnull=True) | Q(organization_id__in=member_org_ids)
        )

        if self.action in ("retrieve", "download"):
            scope_org_ids = admin_org_ids | member_org_ids
            if scope_org_ids:
                org_q: Any = Q(organization_id__in=scope_org_ids)
                return qs.filter(own_q | org_q).distinct()
            return qs.filter(own_q)

        if admin_org_ids:
            admin_q: Any = Q(organization_id__in=admin_org_ids)
            return qs.filter(own_q | admin_q).distinct()
        return qs.filter(own_q)

    @extend_schema(
        responses={
            (200, "application/pdf"): OpenApiTypes.BINARY,
            401: OpenApiResponse(
                description="Authentication credentials were not provided."
            ),
            403: OpenApiResponse(description="Permission denied."),
            404: OpenApiResponse(description="Invoice not found."),
            500: OpenApiResponse(description="Invoice PDF generation failed."),
        }
    )
    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        invoice = self.get_object()
        try:
            pdf_bytes, rendered_invoice, _ = ensure_invoice_pdf(invoice)
        except Exception:
            logger.exception("Failed to generate PDF for invoice %s", invoice.pk)
            return Response({"error": "Invoice PDF generation failed"}, status=500)

        if not can_user_access_invoice(request.user, rendered_invoice):
            return Response(
                {"error": "You do not have permission to access this invoice."},
                status=403,
            )

        filename = safe_invoice_filename(rendered_invoice)
        response = FileResponse(
            BytesIO(pdf_bytes),
            content_type="application/pdf",
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        response["Content-Length"] = str(len(pdf_bytes))
        response["X-Content-Type-Options"] = "nosniff"
        return response


class OrganizationSponsorViewSet(viewsets.ModelViewSet):
    queryset = OrganizationSponsor.objects.all()
    serializer_class = OrganizationSponsorSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    def get_permissions(self):
        if self.request.method in permissions.SAFE_METHODS:
            return [permissions.AllowAny()]
        return [permissions.IsAdminUser()]


class BountyViewSet(viewsets.ModelViewSet):
    queryset = Bounty.objects.all()
    serializer_class = BountySerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    def get_permissions(self):
        if self.action == "claim":
            return [permissions.IsAuthenticated()]
        if self.request.method in permissions.SAFE_METHODS:
            return [permissions.AllowAny()]
        return [permissions.IsAdminUser()]

    @action(
        detail=True, methods=["post"], permission_classes=[permissions.IsAuthenticated]
    )
    def claim(self, request, pk=None):
        bounty = self.get_object()
        if not bounty.is_active:
            return Response({"error": "Bounty is no longer active."}, status=400)

        claim, created = BountyClaim.objects.get_or_create(
            bounty=bounty, user=request.user
        )
        if not created:
            return Response({"status": "already_claimed", "claim_id": claim.id})

        return Response({"status": "claimed", "claim_id": claim.id})


class BountyClaimViewSet(viewsets.ModelViewSet):
    queryset = BountyClaim.objects.all()
    serializer_class = BountyClaimSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_permissions(self):
        if self.action in ["update", "partial_update", "destroy", "approve_payout"]:
            return [permissions.IsAdminUser()]
        return [permissions.IsAuthenticated()]

    def get_queryset(self):
        if self.request.user.is_staff:
            return self.queryset
        return self.queryset.filter(user=self.request.user)

    @action(detail=True, methods=["post"], permission_classes=[permissions.IsAdminUser])
    def approve_payout(self, request, pk=None):
        claim = self.get_object()
        if claim.is_approved:
            return Response({"error": "Already approved."}, status=400)

        claim = payout_bounty(claim.user, claim.bounty)

        return Response({"status": "payout_processed", "payout_id": claim.payout_id})
