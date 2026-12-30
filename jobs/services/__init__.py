"""Role discovery, shortlist ranking and entitlements."""
from billing.models import Tier
from jobs.services.discovery import RoleDiscoveryService, RoleFamily
from jobs.services.shortlist import ShortlistItem, ShortlistService


class EntitlementService:
    """Manages user entitlements and feature access."""

    # Keyed by Tier so they match what Entitlement.tier stores; ordered lowest to highest.
    # The old keys give the same features as the tier that replaced them, so old buyers lose nothing.
    _ENTRY = {"shortlist": True, "cv_pack": False, "rescans_days": 0}
    _DIRECTION = {"shortlist": True, "cv_pack": True, "rescans_days": 0}
    _CONVERSION = {"shortlist": True, "cv_pack": True, "rescans_days": 90}

    TIER_FEATURES = {
        Tier.FREE: {"shortlist": False, "cv_pack": False, "rescans_days": 0},
        Tier.SINGLE_SCAN: _ENTRY,
        Tier.ENTRY: _ENTRY,
        Tier.SCAN_CV_PACK: _DIRECTION,
        Tier.DIRECTION: _DIRECTION,
        Tier.ACCESS_90_DAY: _CONVERSION,
        Tier.CONVERSION: _CONVERSION,
    }

    # Only the current tiers are priced; nothing may go above 1999 (£19.99).
    TIER_PRICES = {
        Tier.FREE: 0,
        Tier.ENTRY: 999,        # £9.99 in pence
        Tier.DIRECTION: 1699,   # £16.99
        Tier.CONVERSION: 1999,  # £19.99
    }

    @classmethod
    def tier_for(cls, user) -> str:
        """The user's highest tier among their active entitlements; free if none or signed out."""
        if not user.is_authenticated:
            return Tier.FREE
        active =[e.tier for e in user.entitlements.all() if e.is_active()]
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
