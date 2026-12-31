import tomllib
from functools import cache

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

REQUIRED_KEYS = ("licence_only", "not_advice", "not_complete", "profile_data", "quiz_data", "feedback_data", "refund_draft", "independent")


@cache
def legal_copy():
    """All legal wording lives in content/legal_copy.toml so it is reviewed in one place."""
    with open(settings.BASE_DIR / "content" / "legal_copy.toml", "rb") as f:
        copy = tomllib.load(f)
    missing = [key for key in REQUIRED_KEYS if not copy.get(key)]
    if missing:
        raise ImproperlyConfigured(f"content/legal_copy.toml is missing: {', '.join(missing)}")
    return copy


def context(request):
    return {"legal": legal_copy()}
