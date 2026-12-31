"""Load data/roles/launch_roles.csv. Never marks a role reviewed."""
import hashlib
import json
from datetime import date
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from reference.management.commands.load_soc import read_csv
from reference.models import LaunchRole

HEADER = [
    "slug", "title", "main_soc", "other_socs", "sponsor_status", "sponsor_note", "going_rate_gbp",
    "new_entrant_min_gbp", "figures_basis", "interest_weights", "weights_verified", "onet_url",
    "nearest_sponsorable", "part_time_titles", "part_time_note", "source_url", "list_end_date", "checked_on",
]
OPTIONAL = {
    "other_socs", "going_rate_gbp", "new_entrant_min_gbp", "onet_url", "nearest_sponsorable",
    "part_time_note", "source_url", "list_end_date", "checked_on",
}


def split(value):
    return [part.strip() for part in value.split(";") if part.strip()]


class Command(BaseCommand):
    help = "Load the launch roles. New or changed roles are drafts until a person reviews them."

    def add_arguments(self, parser):
        parser.add_argument("--file", type=Path, default=settings.BASE_DIR / "data" / "roles" / "launch_roles.csv")

    def handle(self, *args, **options):
        path = options["file"]
        rows = read_csv(path, HEADER, optional=OPTIONAL)
        occupations = read_csv(settings.BASE_DIR / "data" / "soc" / "occupations.csv", ["code", "title"])
        known, taken, roles = {row["code"] for row in occupations}, set(), {}
        for line, row in enumerate(rows, start=2):
            def fail(problem):
                raise CommandError(f"{path.name} line {line}: {problem}")

            own = [row["main_soc"], *split(row["other_socs"])]
            for code in [*own, *split(row["nearest_sponsorable"])]:
                if code not in known:
                    fail(f"unknown SOC code {code!r}")
            if row["slug"] in roles:
                fail(f"slug {row['slug']!r} is used twice")
            if taken.intersection(own):
                fail("a SOC code already belongs to another role")
            taken.update(own)
            letters = row["interest_weights"]
            if not (1 <= len(letters) <= 3 and set(letters) <= set("RIASEC") and len(set(letters)) == len(letters)):
                fail("interest_weights must be 1 to 3 different letters from RIASEC, strongest first")
            if row["sponsor_status"] not in LaunchRole.Sponsor.values:
                fail(f"sponsor_status {row['sponsor_status']!r} is not one of {', '.join(LaunchRole.Sponsor.values)}")
            if row["figures_basis"] not in LaunchRole.Basis.values:
                fail(f"figures_basis {row['figures_basis']!r} is not one of {', '.join(LaunchRole.Basis.values)}")
            if row["sponsor_status"] in ("sponsorable", "shortage_list_only"):
                for column in ("source_url", "checked_on"):
                    if not row[column]:
                        fail(f"a sponsorable role needs {column}")
            if len(row["sponsor_note"]) > 300:
                fail("sponsor_note is over 300 characters")
            try:
                roles[row["slug"]] = {
                    "source_hash": hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest(),
                    "title": row["title"],
                    "main_soc_id": row["main_soc"],
                    "other_socs": own[1:],
                    "sponsor_status": row["sponsor_status"],
                    "sponsor_note": row["sponsor_note"],
                    "going_rate_gbp": int(row["going_rate_gbp"]) if row["going_rate_gbp"] else None,
                    "new_entrant_min_gbp": int(row["new_entrant_min_gbp"]) if row["new_entrant_min_gbp"] else None,
                    "figures_basis": row["figures_basis"],
                    "interest_weights": {letter: 3 - place for place, letter in enumerate(letters)},
                    "weights_verified": row["weights_verified"] == "yes",
                    "nearest_sponsorable": split(row["nearest_sponsorable"]),
                    "part_time_titles": split(row["part_time_titles"]),
                    "part_time_note": row["part_time_note"],
                    "source_url": row["source_url"],
                    "checked_on": date.fromisoformat(row["checked_on"]) if row["checked_on"] else None,
                    "list_end_date": date.fromisoformat(row["list_end_date"]) if row["list_end_date"] else None,
                }
            except ValueError as error:
                fail(str(error))

        with transaction.atomic():
            LaunchRole.objects.exclude(slug__in=roles).delete()
            for slug, values in roles.items():
                role = LaunchRole.objects.filter(slug=slug).first() or LaunchRole(slug=slug)
                # This runs at every start, so an unchanged role keeps the review a person gave it.
                if role.pk and all(getattr(role, name) == value for name, value in values.items()):
                    continue
                for name, value in values.items():
                    setattr(role, name, value)
                role.review_status, role.reviewed_by, role.reviewed_on = LaunchRole.Review.DRAFT, "", None
                role.save()
        self.stdout.write(f"Loaded {len(roles)} roles from {path.name}")
