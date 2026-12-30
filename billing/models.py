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
