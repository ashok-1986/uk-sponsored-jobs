from django.core.management.base import BaseCommand, CommandError

from sponsors.companies_house import MatchError, latest_snapshot, load_snapshot, match_and_report
from sponsors.models import CHCompany, SponsorIngest


class Command(BaseCommand):
    help = "Load the latest Companies House snapshot and match it to the active register version."

    def handle(self, *args, **options):
        try:
            path, snapshot_date = latest_snapshot()
            if not CHCompany.objects.filter(snapshot_date=snapshot_date).exists():
                self.stdout.write(f"Loading {path.name} (several minutes)...")
                self.stdout.write(f"Loaded {load_snapshot(path, snapshot_date):,} companies")

            def progress(done, total):
                if done == total or done % 5000 == 0:
                    self.stdout.write(f"Fuzzy matching {done:,}/{total:,} names")

            self.stdout.write(match_and_report(snapshot_date, progress))
        except SponsorIngest.DoesNotExist as exc:
            raise CommandError("No active register version. Run ingest_register first.") from exc
        except (MatchError, OSError) as exc:
            raise CommandError(f"Companies House match failed: {exc}") from exc
