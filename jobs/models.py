"""
Jobs models: Vacancies, Saved roles, etc.
"""
from django.conf import settings
from django.db import models


class Vacancy(models.Model):
    """Live job vacancy from employer feeds."""

    class EmploymentType(models.TextChoices):
        FULL_TIME = "full_time"
        PART_TIME = "part_time"
        CONTRACT = "contract"
        INTERNSHIP = "internship"

    class RemoteType(models.TextChoices):
        ONSITE = "onsite"
        HYBRID = "hybrid"
        REMOTE = "remote"

    class Source(models.TextChoices):
        GREENHOUSE = "greenhouse"
        LEVER = "lever"
        ASHBY = "ashby"
        WORKDAY = "workday"
        RSS = "rss"
        MANUAL = "manual"

    external_id = models.CharField(max_length=200)
    source = models.CharField(max_length=20, choices=Source.choices)

    title = models.CharField(max_length=300)
    company_name = models.CharField(max_length=300)
    company_number = models.CharField(max_length=8, blank=True, null=True)

    description = models.TextField()
    location = models.CharField(max_length=200, blank=True)

    salary_min = models.PositiveIntegerField(null=True, blank=True)  # annual, in pence
    salary_max = models.PositiveIntegerField(null=True, blank=True)
    salary_currency = models.CharField(max_length=3, default="GBP")

    employment_type = models.CharField(max_length=20, choices=EmploymentType.choices, default=EmploymentType.FULL_TIME)
    remote_type = models.CharField(max_length=20, choices=RemoteType.choices, default=RemoteType.ONSITE)

    posted_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    apply_url = models.URLField()

    source = models.CharField(max_length=20, choices=Source.choices)
    raw_data = models.JSONField(default=dict, blank=True)

    posted_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "vacancies"
        unique_together = ["source", "external_id"]
        indexes = [
            models.Index(fields=["company_number"]),
            models.Index(fields=["posted_at"]),
            models.Index(fields=["location"]),
        ]

    def __str__(self):
        return f"{self.title} at {self.company_name}"


class SavedRole(models.Model):
    """User-saved roles from shortlist."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="saved_roles"
    )
    # Could link to Vacancy or just store role details
    role_title = models.CharField(max_length=300)
    soc_code = models.CharField(max_length=4, blank=True)
    location = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "saved_roles"
        unique_together = ["user", "role_title", "location"]

    def __str__(self):
        return f"{self.user.email} → {self.role_title}"


class AiUsage(models.Model):
    """AI calls per user per day. Counts only: no CV text is stored."""
    # The count outlives the account, without the link, so deleting a user cannot free up the daily cap.
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="ai_usage")
    day = models.DateField()
    calls = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "ai_usage"
        unique_together = ["user", "day"]