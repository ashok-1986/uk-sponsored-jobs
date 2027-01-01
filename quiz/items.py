"""The questions, from data/quiz/items.csv. Read once; no database."""
import csv
from functools import lru_cache

from django.conf import settings


@lru_cache
def items():
    with (settings.BASE_DIR / "data" / "quiz" / "items.csv").open(newline="", encoding="utf-8") as f:
        return tuple(csv.DictReader(f))
