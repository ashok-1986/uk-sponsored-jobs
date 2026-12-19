from django.conf import settings
from django.db import models

# Schema only. No payment code until the merchant of record is chosen.


class Tier(models.TextChoices):
    """Tiers from the BRD. Prices live on each order, because pricing is still being tested."""

    FREE = "free", "Free"
    ENTRY = "entry", "Entry"
    DIRECTION = "direction", "Direction"
    CONVERSION = "conversion", "Conversion"
    # Old keys stay so past orders and entitlements keep reading; they can no longer be bought.
    SINGLE_SCAN = "single_scan", "Single Scan (old)"
    SCAN_CV_PACK = "scan_cv_pack", "Scan + CV Pack (old)"
    ACCESS_90_DAY = "access_90_day", "90-Day Access (old)"


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        PAID = "paid"
        REFUNDED = "refunded"
        FAILED = "failed"

    # PROTECT: financial records outlive accounts.
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orders")
    tier = models.CharField(max_length=20, choices=Tier)
    amount_pence = models.PositiveIntegerField()
    currency = models.CharField(max_length=3, default="GBP")
    status = models.CharField(max_length=10, choices=Status, default=Status.PENDING)
    provider = models.CharField(max_length=50, blank=True)
    provider_ref = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "orders"


class Entitlement(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="entitlements"
    )
    tier = models.CharField(max_length=20, choices=Tier)
    order = models.ForeignKey(Order, null=True, blank=True, on_delete=models.PROTECT)
    granted_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "entitlements"

    def is_active(self) -> bool:
        if self.expires_at is None:
            return True
        from django.utils import timezone
        return timezone.now() < self.expires_at


class Application(models.Model):
    """Track a user's job application through the pipeline."""

    class Status(models.TextChoices):
        SAVED = "saved"           # Saved to shortlist, not yet applied
        APPLIED = "applied"       # Submitted application
        IN_REVIEW = "in_review"   # Employer reviewing
        INTERVIEW = "interview"   # Interview scheduled/completed
        OFFER = "offer"           # Offer received
        REJECTED = "rejected"     # Rejected
        WITHDRAWN = "withdrawn"   # Candidate withdrew

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="applications"
    )
    sponsor = models.ForeignKey(
        "sponsors.Sponsor",
        on_delete=models.PROTECT,
        related_name="applications"
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.SAVED
    )
    # Optional: link to a specific job if we have job-level data later
    job_title = models.CharField(max_length=300, blank=True)
    job_description = models.TextField(blank=True)
    salary_min = models.PositiveIntegerField(null=True, blank=True)  # annual, in pence
    salary_max = models.PositiveIntegerField(null=True, blank=True)
    location = models.CharField(max_length=200, blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    status_changed_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # CV Pack integration
    cv_match_score = models.PositiveIntegerField(null=True, blank=True)  # 0-100
    cv_matched_skills = models.JSONField(default=list, blank=True)
    cv_missing_skills = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "applications"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "status"]),
            models.Index(fields=["sponsor", "status"]),
            models.Index(fields=["status", "created_at"]),
        ]

    def __str__(self):
        return f"{self.user.email} → {self.sponsor.organisation_name} ({self.status})"

    def advance_status(self, new_status: str):
        """Advance application status with timestamp."""
        if new_status in self.Status.values:
            self.status = new_status
            if new_status == self.Status.APPLIED and not self.applied_at:
                from django.utils import timezone
                self.applied_at = timezone.now()
            self.save(update_fields=["status", "status_changed_at", "applied_at"])
