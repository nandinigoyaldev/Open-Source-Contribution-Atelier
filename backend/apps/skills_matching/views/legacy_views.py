from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ..models import (
    ContributorProfile,
    IssueSkillTag,
    NewcomerFriendlinessScore,
    Recommendation,
    SkillGapAnalysis,
    SkillTag,
)
from ..serializers.legacy_serializers import (
    ContributorProfileSerializer,
    IssueSkillTagSerializer,
    NewcomerFriendlinessScoreSerializer,
    RecommendationSerializer,
    SkillGapAnalysisSerializer,
    SkillTagSerializer,
)
from ..services.skill_gap import ROLE_PROFILES, analyze_skill_gaps


class ContributorProfileViewSet(viewsets.ModelViewSet):
    queryset = ContributorProfile.objects.all()
    serializer_class = ContributorProfileSerializer
    permission_classes = [IsAuthenticated]


class SkillTagViewSet(viewsets.ModelViewSet):
    queryset = SkillTag.objects.all()
    serializer_class = SkillTagSerializer
    permission_classes = [IsAuthenticated]


class IssueSkillTagViewSet(viewsets.ModelViewSet):
    queryset = IssueSkillTag.objects.all()
    serializer_class = IssueSkillTagSerializer
    permission_classes = [IsAuthenticated]


class NewcomerFriendlinessScoreViewSet(viewsets.ModelViewSet):
    queryset = NewcomerFriendlinessScore.objects.all()
    serializer_class = NewcomerFriendlinessScoreSerializer
    permission_classes = [IsAuthenticated]


class RecommendationViewSet(viewsets.ModelViewSet):
    queryset = Recommendation.objects.all()
    serializer_class = RecommendationSerializer
    permission_classes = [IsAuthenticated]


class SkillGapAnalysisViewSet(viewsets.ModelViewSet):
    queryset = SkillGapAnalysis.objects.all()
    serializer_class = SkillGapAnalysisSerializer
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["get"], url_path="me")
    def me(self, request):
        """Return personalized skill gaps and suggested lessons for the current user."""
        role = request.query_params.get("role", "fullstack")
        try:
            analysis = analyze_skill_gaps(request.user, role=role)
        except ValueError:
            return Response(
                {
                    "error": "invalid_role",
                    "available_roles": sorted(ROLE_PROFILES.keys()),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(analysis, status=status.HTTP_200_OK)
