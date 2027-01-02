from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from reference.management.commands.load_soc import read_csv
from reference.models import GoingRate, SalaryThreshold


class Command(BaseCommand):
    help = "Replace the going rates and salary thresholds with the CSV files in data/pay."

    def add_arguments(self, parser):
        parser.add_argument("--dir", type=Path, default=settings.BASE_DIR / "data" / "pay")

    def handle(self, *args, **options):
        folder = options["dir"]
        rates = [GoingRate(soc_code=row["soc_code"], general_rate=int(row["general_rate"]),
                           new_entrant_rate=int(row["general_rate"]) * 70 // 100,
                           source_url=row["source_url"], checked_on=row["checked_on"])
                 for row in read_csv(folder / "going_rates.csv", ["soc_code", "general_rate", "source_url", "checked_on"])]
        floors = [SalaryThreshold(**row) for row in
                  read_csv(folder / "thresholds.csv", ["key", "amount", "source_url", "checked_on"])]
        with transaction.atomic():
            GoingRate.objects.all().delete()
            SalaryThreshold.objects.all().delete()
            GoingRate.objects.bulk_create(rates)
            SalaryThreshold.objects.bulk_create(floors)
        self.stdout.write(f"{len(rates)} going rates, {len(floors)} thresholds.")
