import csv
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from reference.matching import normalise
from reference.models import SocDegreeMap, SocOccupation, SocSicMap, SocSkillMap

FILES = {
    "occupations.csv": ["code", "title"],
    "degree_map.csv": ["degree_subject", "soc_code", "reason"],
    "skill_map.csv": ["skill", "soc_code", "reason"],
    "sic_codes.csv": ["code", "description"],
    "sic_map.csv": ["soc_code", "sic_prefix", "reason"],
    "degree_aliases.csv": ["alias", "canonical"],
    "skill_aliases.csv": ["alias", "canonical"],
}
# alias file -> (map file, column its "canonical" values must come from)
ALIAS_TARGETS = {
    "degree_aliases.csv": ("degree_map.csv", "degree_subject"),
    "skill_aliases.csv": ("skill_map.csv", "skill"),
}


def read_csv(path, header, optional=frozenset()):
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != header:
            raise CommandError(f"{path.name}: header must be {','.join(header)}")
        rows = [{key: (value or "").strip() for key, value in row.items()} for row in reader]
    for line, row in enumerate(rows, start=2):
        empty = [key for key, value in row.items() if not value and key not in optional]
        if empty:
            raise CommandError(f"{path.name} line {line}: empty {', '.join(empty)}")
    return rows


class Command(BaseCommand):
    help = "Replace the SOC mapping tables with the CSV files in data/soc."

    def add_arguments(self, parser):
        parser.add_argument("--dir", type=Path, default=settings.BASE_DIR / "data" / "soc")

    def handle(self, *args, **options):
        rows = {name: read_csv(options["dir"] / name, header) for name, header in FILES.items()}
        codes = {row["code"] for row in rows["occupations.csv"]}
        for name in ("degree_map.csv", "skill_map.csv", "sic_map.csv"):
            for line, row in enumerate(rows[name], start=2):
                if row["soc_code"] not in codes:
                    raise CommandError(f"{name} line {line}: unknown SOC code {row['soc_code']!r}")

        for name, (target, column) in ALIAS_TARGETS.items():
            known = {normalise(row[column]) for row in rows[target]}
            for line, row in enumerate(rows[name], start=2):
                if normalise(row["canonical"]) not in known:
                    raise CommandError(f"{name} line {line}: {row['canonical']!r} is not in {target}")

        # A prefix (2 to 5 digits) stands for every official SIC class that starts with it.
        sic_codes = [row["code"] for row in rows["sic_codes.csv"]]
        sic_rows = {}  # (soc_code, sic_code) -> reason; the first prefix to reach a class keeps it
        for line, row in enumerate(rows["sic_map.csv"], start=2):
            classes = [c for c in sic_codes if c.startswith(row["sic_prefix"])]
            if not classes:
                raise CommandError(f"sic_map.csv line {line}: SIC prefix {row['sic_prefix']!r} matches no code in sic_codes.csv")
            for sic in classes:
                sic_rows.setdefault((row["soc_code"], sic), row["reason"])

        with transaction.atomic():
            SocOccupation.objects.all().delete()  # cascades to both map tables
            SocOccupation.objects.bulk_create(
                SocOccupation(code=r["code"], title=r["title"]) for r in rows["occupations.csv"]
            )
            SocDegreeMap.objects.bulk_create(
                SocDegreeMap(degree_subject=r["degree_subject"], soc_id=r["soc_code"], reason=r["reason"])
                for r in rows["degree_map.csv"]
            )
            SocSkillMap.objects.bulk_create(
                SocSkillMap(skill=r["skill"], soc_id=r["soc_code"], reason=r["reason"])
                for r in rows["skill_map.csv"]
            )
            SocSicMap.objects.bulk_create(
                SocSicMap(soc_id=soc, sic_code=sic, reason=reason) for (soc, sic), reason in sic_rows.items()
            )
        counts = ", ".join(f"{len(rows[name])} from {name}" for name in FILES)
        self.stdout.write(f"Loaded {counts}")
