from django.urls import path

from .adaptive_views import AdaptiveDifficultySettingsView
from .views import ExportNotesView  # ✅ ADDED
from .views import QuizNonceView  # NEW: Imported the Nonce View
from .views import (
    ActivityTimelineView,
    BadgeExportView,
    BadgeListView,
    BadgePreviewView,
    BadgeVerificationView,
    BufferMetricsView,
    BulkProgressUpdateView,
    BulkSyncProgressView,
    CertificateVerificationView,
    ClaimMultiTierRewardView,
    CodeSubmissionView,
    CommunityFeedView,
    CommunityStatsView,
    ContributorTimelineView,
    DailyLessonStatsView,
    GitHubLeaderboardView,
    HeatmapCSVExportView,
    HeatmapView,
    HelpRequestListCreateView,
    LeaderboardView,
    LessonBookmarkView,
    MentorHelpRequestListView,
    MyCertificateView,
    MyProgressView,
    PeerReviewView,
    ProgressBufferDeadLetterDetailView,
    ProgressBufferDeadLetterListView,
    QuizAttemptView,
    ReadingProgressView,
    RecommendationsView,
    StreakFreezeClaimView,
    StreakFreezeView,
    StreakRecoveryView,
    StreakStatusView,
    UserProgressPDFExportView,
    WeeklyGoalView,
    XPBreakdownView,
)

urlpatterns = [
    path("activity/", ActivityTimelineView.as_view(), name="activity-timeline"),
    # Badges
    path("leaderboard/", LeaderboardView.as_view(), name="leaderboard"),
    path(
        "leaderboard/github/",
        GitHubLeaderboardView.as_view(),
        name="github-leaderboard",
    ),
    path("weekly-goal/", WeeklyGoalView.as_view(), name="weekly-goal"),
    path("buffer-metrics/", BufferMetricsView.as_view(), name="buffer-metrics"),
    path(
        "admin/progress-dlq/",
        ProgressBufferDeadLetterListView.as_view(),
        name="progress-dlq-list",
    ),
    path(
        "admin/progress-dlq/<int:pk>/",
        ProgressBufferDeadLetterDetailView.as_view(),
        name="progress-dlq-detail",
    ),
    path("heatmap/", HeatmapView.as_view(), name="heatmap"),
    path("heatmap/export/", HeatmapCSVExportView.as_view(), name="heatmap-export-csv"),
    path("xp-breakdown/", XPBreakdownView.as_view(), name="xp-breakdown"),
    path("streak/", StreakStatusView.as_view(), name="streak-status"),
    path("streak/recovery/", StreakRecoveryView.as_view(), name="streak-recovery"),
    path("streak/freezes/", StreakFreezeView.as_view(), name="streak-freezes"),
    path(
        "streak/freezes/claim-weekly/",
        StreakFreezeClaimView.as_view(),
        name="streak-freezes-claim-weekly",
    ),
    path("export/pdf/", UserProgressPDFExportView.as_view(), name="export-pdf"),
    path("badges/", BadgeListView.as_view(), name="badges"),
    path(
        "badges/verify/<str:badge_uuid>/",
        BadgeVerificationView.as_view(),
        name="badge-verify",
    ),
    path(
        "badges/<uuid:badge_uuid>/export/",
        BadgeExportView.as_view(),
        name="badge-export",
    ),
    path(
        "badges/<uuid:badge_uuid>/preview/",
        BadgePreviewView.as_view(),
        name="badge-preview",
    ),
    # Progress
    path("me/", MyProgressView.as_view(), name="my-progress"),
    path("bulk-sync/", BulkSyncProgressView.as_view(), name="bulk-sync"),
    path("bulk-update/", BulkProgressUpdateView.as_view(), name="bulk-update"),
    path(
        "rewards/claim/",
        ClaimMultiTierRewardView.as_view(),
        name="claim-multi-tier-reward",
    ),  # Recommendations
    path("recommendations/", RecommendationsView.as_view(), name="recommendations"),
    path(
        "certificate/verify/<str:hash>/",
        CertificateVerificationView.as_view(),
        name="certificate-verify",
    ),
    path("daily-stats/", DailyLessonStatsView.as_view(), name="daily-stats"),
    path("feed/", CommunityFeedView.as_view(), name="community-feed"),
    path("community-feed/", CommunityFeedView.as_view(), name="community-feed-alias"),
    path("community-stats/", CommunityStatsView.as_view(), name="community-stats"),
    # Help Requests
    path("help-requests/", HelpRequestListCreateView.as_view(), name="help-requests"),
    path(
        "mentor/help-requests/",
        MentorHelpRequestListView.as_view(),
        name="mentor-help-requests",
    ),
    # Timeline
    path("timeline/", ContributorTimelineView.as_view(), name="contributor-timeline"),
    path(
        "contributor-timeline/",
        ContributorTimelineView.as_view(),
        name="contributor-timeline-alias",
    ),
    # Quizzes
    path(
        "quiz-nonce/", QuizNonceView.as_view(), name="quiz-nonce"
    ),  # NEW: Routing for the Nonce API
    path("quiz-attempts/", QuizAttemptView.as_view(), name="quiz-attempts"),
    # Certificates
    path("certificate/", MyCertificateView.as_view(), name="my-certificate"),
    path(
        "verify/<str:hash>/",
        CertificateVerificationView.as_view(),
        name="verify-certificate",
    ),
    # Bookmarks
    path("bookmarks/", LessonBookmarkView.as_view(), name="lesson-bookmarks"),
    path(
        "bookmarks/<str:slug>/",
        LessonBookmarkView.as_view(),
        name="lesson-bookmark-detail",
    ),
    # Code Submissions & Reviews
    path(
        "bookmarks/<str:slug>/",
        LessonBookmarkView.as_view(),
        name="lesson-bookmark-detail",
    ),
    path("code-submissions/", CodeSubmissionView.as_view(), name="code-submissions"),
    path(
        "code-submissions/<int:submission_id>/reviews/",
        PeerReviewView.as_view(),
        name="peer-reviews",
    ),
    # ✅ ADDED: Notes Export
    path("notes/export/", ExportNotesView.as_view(), name="notes-export"),
    path("reading-position/", ReadingProgressView.as_view(), name="reading-position"),
    path(
        "adaptive-difficulty/",
        AdaptiveDifficultySettingsView.as_view(),
        name="adaptive-difficulty",
    ),
]
