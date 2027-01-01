"""The one definition of tiers: key, display name, price, features and whether it can be bought."""
from dataclasses import dataclass

from django.conf import settings
from django.db import models


class Tier(models.TextChoices):
    """Tier keys and display names, from the BRD."""

    FREE = "free", "Free"
    ENTRY = "entry", "Entry"
    DIRECTION = "direction", "Direction"
    CONVERSION = "conversion", "Conversion"
    # Old keys stay so past orders and entitlements keep reading; they can no longer be bought.
    SINGLE_SCAN = "single_scan", "Single Scan (old)"
    SCAN_CV_PACK = "scan_cv_pack", "Scan + CV Pack (old)"
    ACCESS_90_DAY = "access_90_day", "90-Day Access (old)"


@dataclass(frozen=True)
class TierSpec:
    features: dict
    price_pence: int | None = None  # None: an old tier with no price
    buyable: bool = False
    points: tuple = ()  # the pricing page lines; list only what works, or mark it "coming"


# The old keys give the same features as the tier that replaced them, so old buyers lose nothing.
_FREE = {"shortlist": False, "cv_pack": False, "rescans_days": 0}
_ENTRY = {"shortlist": True, "cv_pack": False, "rescans_days": 0}
_DIRECTION = {"shortlist": True, "cv_pack": True, "rescans_days": 0}
_CONVERSION = {"shortlist": True, "cv_pack": True, "rescans_days": 90}

# Ordered lowest to highest. Nothing may be priced above 1999 (£19.99).
# Only Entry is delivered; Direction and Conversion wait for the AI features.
TIERS = {
    Tier.FREE: TierSpec(_FREE, price_pence=0, points=(
        "Your role list", "{free} employers on each shortlist", "Employer check by name",
        "Sponsor search and sponsor pages", "Your profile",
    )),
    Tier.SINGLE_SCAN: TierSpec(_ENTRY),
    Tier.ENTRY: TierSpec(_ENTRY, price_pence=999, buyable=True, points=(
        "Everything in Free", "Up to {paid} employers on each shortlist",
    )),
    Tier.SCAN_CV_PACK: TierSpec(_DIRECTION),
    Tier.DIRECTION: TierSpec(_DIRECTION, price_pence=1699, points=(
        "Everything in Entry", "CV check: match score", "CV check: missing skills", "CV check: tailored draft",
    )),
    Tier.ACCESS_90_DAY: TierSpec(_CONVERSION),
    Tier.CONVERSION: TierSpec(_CONVERSION, price_pence=1999, points=(
        "Everything in Direction", "Re-scans for 90 days (coming)", "Outreach email drafts (coming)",
    )),
}


def display_price(tier) -> str:
    return f"£{TIERS[tier].price_pence / 100:.2f}"


class EntitlementService:
    """Manages user entitlements and feature access."""

    TIER_FEATURES = {tier: spec.features for tier, spec in TIERS.items()}
    TIER_PRICES = {tier: spec.price_pence for tier, spec in TIERS.items() if spec.price_pence is not None}

    @classmethod
    def tier_for(cls, user) -> str:
        """The user's highest tier among their active entitlements; free if none or signed out."""
        if not user.is_authenticated:
            return Tier.FREE
        active = [e.tier for e in user.entitlements.all()
                  if e.is_active() and (settings.BETA_GRANTS or e.source != "beta")]
        return max(active, key=list(cls.TIER_FEATURES).index, default=Tier.FREE)

    @classmethod
    def get_features(cls, tier: str) -> dict:
        return cls.TIER_FEATURES.get(tier, cls.TIER_FEATURES["free"])

    @classmethod
    def get_price(cls, tier: str) -> int:
        return cls.TIER_PRICES.get(tier, 0)

    @classmethod
    def can_access(cls, tier: str, feature: str) -> bool:
        features = cls.get_features(tier)
        return features.get(feature, False)
