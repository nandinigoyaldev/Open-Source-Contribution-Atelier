from django.db import models


class A11yIssue(models.Model):
    SEVERITY_CHOICES = [
        ("critical", "Critical"),
        ("serious", "Serious"),
        ("moderate", "Moderate"),
        ("minor", "Minor"),
    ]

    STATUS_CHOICES = [
        ("open", "Open"),
        ("resolved", "Resolved"),
        ("ignored", "Ignored"),
    ]

    route = models.CharField(max_length=255)
    selector = models.TextField()
    violation_type = models.CharField(max_length=255)
    severity = models.CharField(max_length=20, choices=SEVERITY_CHOICES)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="open")
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.violation_type} on {self.route}"


class UserA11yPreferences(models.Model):
    user = models.OneToOneField(
        "auth.User",
        on_delete=models.CASCADE,
        related_name="a11y_preferences",
    )
    reduced_motion = models.BooleanField(default=False)
    larger_text = models.BooleanField(default=False)
    high_contrast = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"A11yPreferences({self.user_id})"
