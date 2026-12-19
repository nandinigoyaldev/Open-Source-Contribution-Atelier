from django.urls import reverse
from rest_framework import serializers

from .models import (
    Bounty,
    BountyClaim,
    CustomerSubscription,
    Invoice,
    OrganizationSponsor,
    SubscriptionPlan,
)


class OrganizationSponsorSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrganizationSponsor
        fields = "__all__"


class BountySerializer(serializers.ModelSerializer):
    sponsor_name = serializers.CharField(source="sponsor.name", read_only=True)

    class Meta:
        model = Bounty
        fields = [
            "id",
            "sponsor",
            "sponsor_name",
            "title",
            "description",
            "amount",
            "currency",
            "is_active",
            "created_at",
        ]


class BountyClaimSerializer(serializers.ModelSerializer):
    class Meta:
        model = BountyClaim
        fields = "__all__"
        read_only_fields = ["user", "payout_id", "is_approved"]

    def create(self, validated_data):
        validated_data["user"] = self.context["request"].user
        return super().create(validated_data)


class SubscriptionPlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubscriptionPlan
        fields = ["id", "name", "price", "features", "stripe_price_id"]


class CustomerSubscriptionSerializer(serializers.ModelSerializer):
    plan_name = serializers.CharField(source="plan.name", read_only=True)

    class Meta:
        model = CustomerSubscription
        fields = [
            "active",
            "status",
            "current_period_end",
            "plan_name",
            "stripe_customer_id",
        ]


class InvoiceSerializer(serializers.ModelSerializer):
    pdf_url = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = [
            "id",
            "stripe_invoice_id",
            "amount",
            "status",
            "pdf_url",
            "created_at",
        ]

    def get_pdf_url(self, obj):
        if obj.pdf_file:
            url = reverse("invoice-download", kwargs={"pk": obj.pk})
            request = self.context.get("request")
            return request.build_absolute_uri(url) if request else url
        return None
