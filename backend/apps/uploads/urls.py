from django.urls import path

from . import resumable, views

app_name = "uploads"

urlpatterns = [
    path("", views.DirectUploadView.as_view(), name="direct_upload"),
    path(
        "presigned-url/",
        views.PresignedUploadUrlView.as_view(),
        name="presigned_upload_url",
    ),
    path("start/", views.StartUploadView.as_view(), name="start_upload"),
    path(
        "resumable/",
        resumable.ResumableUploadCreateView.as_view(),
        name="resumable_create",
    ),
    path(
        "resumable/<uuid:session_id>/",
        resumable.ResumableUploadDetailView.as_view(),
        name="resumable_detail",
    ),
    path(
        "resumable/<uuid:session_id>/finalize/",
        resumable.ResumableUploadFinalizeView.as_view(),
        name="resumable_finalize",
    ),
    path(
        "chunk/<uuid:session_id>/", views.UploadChunkView.as_view(), name="upload_chunk"
    ),
    path(
        "complete/<uuid:session_id>/",
        views.CompleteUploadView.as_view(),
        name="complete_upload",
    ),
    path(
        "status/<uuid:session_id>/",
        views.UploadStatusView.as_view(),
        name="upload_status",
    ),
    path(
        "<uuid:session_id>/download/",
        views.DownloadUploadView.as_view(),
        name="download_upload",
    ),
    path(
        "download/<uuid:session_id>/",
        views.DownloadUploadView.as_view(),
        name="download_upload_alias",
    ),
    path(
        "<uuid:session_id>/retry/",
        views.RetryScanView.as_view(),
        name="retry_scan",
    ),
]
