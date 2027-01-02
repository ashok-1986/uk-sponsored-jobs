"""
Jobs models: vacancies.
"""
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone


# The refresh runs weekly, so a role missing from the last run drops off within this long.
STALE_AFTER = timedelta(days=10)


class VacancyQuerySet(models.QuerySet):
    def live(self):
        now = timezone.now()
        return self.filter(
            models.Q(expires_at__isnull=True) | models.Q(expires_at__gte=now), updated_at__gte=now - STALE_AFTER
        )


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

    apply_url = models.URLField(max_length=1000)
    raw_data = models.JSONField(default=dict, blank=True)

    posted_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = VacancyQuerySet.as_manager()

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

    def salary_text(self):
        """Salaries are stored in pence; empty when the feed gave none."""
        pounds = [f"£{value // 100:,}" for value in (self.salary_min, self.salary_max) if value]
        return "–".join(pounds) + " per year" if pounds else ""


class AiUsage(models.Model):
    """AI calls per user per day. Counts only: no CV text is stored."""
    # The count outlives the account, without the link, so deleting a user cannot free up the daily cap.
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="ai_usage")
    day = models.DateField()
    calls = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "ai_usage"
        unique_together = ["user", "day"]


class SavedEmployer(models.Model):
    """An employer a student keeps. Keyed on name and town: register ids change at each load."""

    class Status(models.TextChoices):
        TO_APPROACH = "to_approach", "To approach"
        APPROACHED = "approached", "Approached"
        INTERVIEWING = "interviewing", "Interviewing"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_employers")
    name = models.CharField(max_length=500)
    normalised_name = models.CharField(max_length=500)
    town = models.CharField(max_length=200, blank=True, default="")
    status = models.CharField(max_length=12, choices=Status, default=Status.TO_APPROACH)
    next_step = models.CharField("next step", max_length=200, blank=True, default="")
    prep_done = models.JSONField("preparation steps ticked", default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "saved_employers"
        ordering = ["-created_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["user", "normalised_name", "town"], name="saved_employer_once")]
