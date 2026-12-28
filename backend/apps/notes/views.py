from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Note
from .serializers import NoteSerializer


class NotePagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200


class NoteViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = NoteSerializer
    pagination_class = NotePagination

    def get_queryset(self):
        return Note.objects.filter(user=self.request.user)

    def create(self, request, *args, **kwargs):
        client_id = request.data.get("client_id")
        if client_id:
            existing = Note.objects.filter(
                user=request.user, client_id=client_id
            ).first()
            if existing:
                serializer = self.get_serializer(existing)
                return Response(serializer.data, status=status.HTTP_200_OK)
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        expected_version = request.data.get("expected_version") or request.data.get(
            "version"
        )
        if expected_version is not None and int(expected_version) != instance.version:
            return Response(
                {
                    "error": "conflict",
                    "message": "Note has been modified by another device or session.",
                    "conflict_type": "version_mismatch",
                    "server_version": instance.version,
                    "server_data": self.get_serializer(instance).data,
                    "server_updated_at": instance.updated_at.isoformat(),
                },
                status=status.HTTP_409_CONFLICT,
            )
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        instance.version += 1
        self.perform_update(serializer)
        return Response(serializer.data)

    def perform_destroy(self, instance):
        """Soft-delete the note instead of hard-deleting."""
        instance.delete(deleted_by=self.request.user)

    @action(detail=False, methods=["get"], url_path="trash")
    def trash(self, request):
        """List soft-deleted notes owned by the authenticated user."""
        qs = Note.deleted_objects.filter(user=request.user).order_by("-deleted_at")
        page = self.paginate_queryset(qs)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(qs, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=["post"], url_path="restore")
    def restore(self, request, pk=None):
        """Restore a soft-deleted note owned by the user within the retention window."""
        instance = get_object_or_404(Note.deleted_objects, pk=pk, user=request.user)
        if not instance.is_within_retention_window():
            return Response(
                {
                    "error": "retention_expired",
                    "message": "Note retention window has expired and it can no longer be restored.",
                },
                status=status.HTTP_410_GONE,
            )
        instance.restore()
        serializer = self.get_serializer(instance)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["delete"], url_path="purge")
    def purge(self, request, pk=None):
        """Permanently delete a note owned by the authenticated user."""
        instance = get_object_or_404(Note.all_objects, pk=pk, user=request.user)
        instance.hard_delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
