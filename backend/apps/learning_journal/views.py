"""DRF views for the Learning Journal app."""

from __future__ import annotations

import re
from typing import Union

from django.db import transaction
from django.db.models import F
from django.http import Http404
from django.utils import timezone
from rest_framework import generics, permissions, status, views
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from .models import (
    JournalComment,
    JournalEntry,
    JournalReaction,
    JournalTemplate,
    ReflectionPrompt,
    UserReflectionStreak,
    WeeklyReflection,
)
from .serializers import (
    JournalCommentSerializer,
    JournalEntrySerializer,
    JournalReactionSerializer,
    JournalStatsSerializer,
    JournalTemplateSerializer,
    PromptResponseSerializer,
    ReflectionPromptSerializer,
    SocialFeedSerializer,
    StreakResponseSerializer,
    UserReflectionStreakSerializer,
    WeeklyReflectionSerializer,
    WeeklySummaryResponseSerializer,
)
from .services import (
    compute_journal_streak,
    generate_weekly_summary,
    get_journal_stats,
    get_reflection_prompt,
    get_social_feed,
)

# ---------------------------------------------------------------------------
#  Journal Entries CRUD
# ---------------------------------------------------------------------------


class JournalEntryListCreateView(generics.ListCreateAPIView):
    """List or create journal entries."""

    serializer_class = JournalEntrySerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = JournalEntry.objects.filter(
            user=self.request.user,
        ).order_by("-date", "-created_at")

        raw_tags = self.request.query_params.getlist("tags")
        selected_tags = []
        for item in raw_tags:
            for part in item.split(","):
                cleaned = part.strip().lstrip("#").lower()
                if cleaned and cleaned not in selected_tags:
                    selected_tags.append(cleaned)

        for tag in selected_tags:
            qs = qs.filter(tags__icontains=f'"{tag}"')

        return qs

    def create(self, request, *args, **kwargs):
        client_id = request.data.get("client_id")
        if client_id:
            existing = JournalEntry.objects.filter(
                user=request.user, client_id=client_id
            ).first()
            if existing:
                serializer = self.get_serializer(existing)
                return Response(serializer.data, status=status.HTTP_200_OK)
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        entry = serializer.save(user=self.request.user)
        # Award XP based on word count
        xp = min(50, max(5, entry.word_count // 10))
        entry.xp_earned = xp
        entry.save(update_fields=["xp_earned"])

        # Update streak
        compute_journal_streak(self.request.user)


_ENTITY_TAG = re.compile(r'^(?:W/)?"(\d+)"$')


def _etag(version: int) -> str:
    """Entity tag of one entry version. Compression may send it weak (W/"3")."""
    return f'"{version}"'


def _requested_version(request) -> Union[int, Response]:
    """
    The entry version the client last read, or the error response to send instead.

    Taken from ``If-Match`` when present (``"3"`` or ``W/"3"``), else from the body's
    ``version`` (``expected_version`` is the older name). A request that names no
    version gets 428: saving blindly is exactly how two tabs overwrite each other.
    """
    header = request.headers.get("If-Match")
    if header is not None:
        match = _ENTITY_TAG.match(header.strip())
        if match is None:
            return Response(
                {
                    "error": "invalid_precondition",
                    "message": 'If-Match must be one entity tag such as "3", '
                    "as sent in this entry's ETag.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return int(match.group(1))

    raw = request.data.get("version", request.data.get("expected_version"))
    if raw is None or raw == "":
        return Response(
            {
                "error": "precondition_required",
                "message": "Send the version of the entry you last read, as an "
                "If-Match header or a version field.",
            },
            status=status.HTTP_428_PRECONDITION_REQUIRED,
        )
    if isinstance(raw, bool) or not str(raw).isdigit() or int(raw) < 1:
        return Response(
            {
                "error": "invalid_precondition",
                "message": "version must be a positive integer.",
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    return int(raw)


class JournalEntryDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Retrieve, update, or delete a journal entry.

    Updates use optimistic concurrency (issue #3734): GET returns the entry's
    ``version`` and an ``ETag``; PUT/PATCH must send that version back and are
    refused with 409 plus the current entry when someone saved in between.
    """

    serializer_class = JournalEntrySerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return JournalEntry.objects.filter(user=self.request.user)

    def retrieve(self, request, *args, **kwargs):
        serializer = self.get_serializer(self.get_object())
        return Response(
            serializer.data, headers={"ETag": _etag(serializer.data["version"])}
        )

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        expected = _requested_version(request)
        if isinstance(expected, Response):
            return expected

        with transaction.atomic():
            # Compare-and-swap in a single UPDATE: of two writers holding the same
            # version the database lets exactly one through, and the row stays
            # locked until this transaction ends.
            claimed = (
                self.get_queryset()
                .filter(pk=instance.pk, version=expected)
                .update(version=expected + 1)
            )
            if not claimed:
                current = self.get_queryset().filter(pk=instance.pk).first()
                if current is None:  # deleted in another tab meanwhile
                    raise Http404
                return self._conflict(current, expected)

            # Apply the edit to the row as it is now, not as it was read before the
            # swap. A validation error rolls the version bump back.
            instance.refresh_from_db()
            serializer = self.get_serializer(
                instance, data=request.data, partial=partial
            )
            serializer.is_valid(raise_exception=True)
            self.perform_update(serializer)

        return Response(serializer.data, headers={"ETag": _etag(instance.version)})

    def _conflict(self, current: JournalEntry, client_version: int) -> Response:
        """409 carrying the server's entry, so the editor can reload it or keep its own."""
        return Response(
            {
                "error": "conflict",
                "message": "Journal entry has been modified by another device or session.",
                "conflict_type": "version_mismatch",
                "client_version": client_version,
                "server_version": current.version,
                "server_data": self.get_serializer(current).data,
                "server_updated_at": current.updated_at.isoformat(),
            },
            status=status.HTTP_409_CONFLICT,
            headers={"ETag": _etag(current.version)},
        )


# ---------------------------------------------------------------------------
#  Today's Entry
# ---------------------------------------------------------------------------


class TodayEntryView(views.APIView):
    """Get or create today's journal entry."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        today = timezone.now().date()
        entry = JournalEntry.objects.filter(
            user=request.user,
            date=today,
        ).first()

        if entry:
            return Response(JournalEntrySerializer(entry).data)

        # Check for a prompt
        prompt = get_reflection_prompt(request.user)

        return Response(
            {
                "exists": False,
                "date": today.isoformat(),
                "prompt": prompt,
            }
        )

    def post(self, request):
        today = timezone.now().date()
        existing = JournalEntry.objects.filter(
            user=request.user,
            date=today,
        ).first()

        if existing:
            return Response(
                {"error": "Entry already exists for today. Use PUT to update."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = request.data.copy()
        data["date"] = today.isoformat()
        serializer = JournalEntrySerializer(data=data)
        serializer.is_valid(raise_exception=True)
        entry = serializer.save(user=request.user)

        # Award XP
        xp = min(50, max(5, entry.word_count // 10))
        entry.xp_earned = xp
        entry.save(update_fields=["xp_earned"])

        compute_journal_streak(request.user)

        return Response(
            JournalEntrySerializer(entry).data,
            status=status.HTTP_201_CREATED,
        )


# ---------------------------------------------------------------------------
#  Comments
# ---------------------------------------------------------------------------


class JournalCommentListCreateView(generics.ListCreateAPIView):
    """List or add comments to a journal entry."""

    serializer_class = JournalCommentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return JournalComment.objects.filter(
            entry_id=self.kwargs["entry_id"],
        ).select_related("user")

    def perform_create(self, serializer):
        serializer.save(
            user=self.request.user,
            entry_id=self.kwargs["entry_id"],
        )


# ---------------------------------------------------------------------------
#  Reactions
# ---------------------------------------------------------------------------


class JournalReactionView(views.APIView):
    """Toggle a reaction on a journal entry."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, entry_id):
        reaction_type = request.data.get("reaction_type")
        if not reaction_type:
            return Response(
                {"error": "reaction_type is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        reaction, created = JournalReaction.objects.get_or_create(
            entry_id=entry_id,
            user=request.user,
            reaction_type=reaction_type,
        )

        if not created:
            reaction.delete()
            return Response({"removed": True})

        return Response(
            {"added": True, "reaction_type": reaction_type},
            status=status.HTTP_201_CREATED,
        )


# ---------------------------------------------------------------------------
#  Streak
# ---------------------------------------------------------------------------


class JournalStreakView(views.APIView):
    """Get your journaling streak."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        streak = compute_journal_streak(request.user)
        return Response(StreakResponseSerializer(streak).data)


# ---------------------------------------------------------------------------
#  Stats
# ---------------------------------------------------------------------------


class JournalStatsView(views.APIView):
    """Get comprehensive journal statistics."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        stats = get_journal_stats(request.user)
        return Response(JournalStatsSerializer(stats).data)


# ---------------------------------------------------------------------------
#  Weekly Summary
# ---------------------------------------------------------------------------


class WeeklySummaryView(views.APIView):
    """Generate or retrieve your weekly reflection summary."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        week_start_str = request.query_params.get("week_start")
        if week_start_str:
            from datetime import date

            try:
                week_start = date.fromisoformat(week_start_str)
            except ValueError:
                return Response(
                    {"error": "Invalid date format."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            today = timezone.now().date()
            week_start = today - timedelta(days=today.weekday())

        summary = generate_weekly_summary(request.user, week_start)
        return Response(WeeklySummaryResponseSerializer(summary).data)


# ---------------------------------------------------------------------------
#  Social Feed
# ---------------------------------------------------------------------------


class JournalSocialFeedView(views.APIView):
    """Get public journal entries from the community."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        limit = int(request.query_params.get("limit", 20))
        limit = max(1, min(50, limit))
        entries = get_social_feed(request.user, limit=limit)
        return Response(
            SocialFeedSerializer({"entries": entries, "count": len(entries)}).data
        )


# ---------------------------------------------------------------------------
#  Prompts
# ---------------------------------------------------------------------------


class ReflectionPromptView(views.APIView):
    """Get a reflection prompt."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        prompt = get_reflection_prompt(request.user)
        return Response(PromptResponseSerializer(prompt).data)


# ---------------------------------------------------------------------------
#  Templates
# ---------------------------------------------------------------------------


class JournalTemplateListCreateView(generics.ListCreateAPIView):
    """List or create journal templates."""

    serializer_class = JournalTemplateSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        from django.db.models import Q

        return JournalTemplate.objects.filter(
            Q(created_by=self.request.user) | Q(is_public=True)
        )

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


# ---------------------------------------------------------------------------
#  Weekly Reflections List
# ---------------------------------------------------------------------------


class WeeklyReflectionListView(generics.ListAPIView):
    """List your weekly reflection summaries."""

    serializer_class = WeeklyReflectionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return WeeklyReflection.objects.filter(
            user=self.request.user,
        ).order_by("-week_start")


# Needed for timedelta
from datetime import timedelta
