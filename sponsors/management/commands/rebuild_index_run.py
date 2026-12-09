"""Record the facts of a match run without running the match again.

Useful when a database already holds a loaded and matched index, or when the
facts table needs rebuilding after a correction.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count, Max

from sponsors.models import CHCompany, CompaniesHouseMatch, IndexRun, Sponsor, SponsorIngest


class Command(BaseCommand):
    help = "Recount the loaded index and store the figures the site states."

    def handle(self, *args, **options):
        version = SponsorIngest.objects.filter(status=SponsorIngest.Status.ACTIVE).order_by("-published_on").first()
        if version is None:
            raise CommandError("No active register version. Run ingest_register first.")

        snapshot_date = CHCompany.objects.aggregate(date=Max("snapshot_date"))["date"]
        if snapshot_date is None:
            raise CommandError("No Companies House snapshot is loaded. Run match_companies_house first.")

        bands = {
            row["band"]: row["n"]
            for row in CompaniesHouseMatch.objects.filter(sponsor__ingest=version)
            .values("band")
            .annotate(n=Count("id"))
        }
        methods = {
            row["match_method"]: row["n"]
            for row in CompaniesHouseMatch.objects.filter(sponsor__ingest=version)
            .values("match_method")
            .annotate(n=Count("id"))
        }

        # The register repeats an organisation once per route, so unique entries
        # count distinct name and town pairs. The first row for a pair carries
        # the band, exactly as the match run records it.
        entries = {}
        rows = (
            CompaniesHouseMatch.objects.filter(sponsor__ingest=version)
            .order_by("sponsor_id")
            .values_list("sponsor__normalised_name", "sponsor__town", "band")
        )
        for name, town, band in rows.iterator():
            entries.setdefault((name, town.upper()), band)
        entry_bands = {}
        for band in entries.values():
            entry_bands[band] = entry_bands.get(band, 0) + 1

        run, _ = IndexRun.objects.update_or_create(
            ingest=version,
            defaults={
                "snapshot_date": snapshot_date,
                "live_companies": CHCompany.objects.count(),
                "register_rows": Sponsor.objects.filter(ingest=version).count(),
                "unique_entries": len(entries),
                "clean_rows": bands.get("clean", 0),
                "questionable_rows": bands.get("questionable", 0),
                "unmatched_rows": bands.get("unmatched", 0),
                "clean_entries": entry_bands.get("clean", 0),
                "questionable_entries": entry_bands.get("questionable", 0),
                "unmatched_entries": entry_bands.get("unmatched", 0),
                "exact_rows": methods.get("exact", 0),
                "fuzzy_rows": methods.get("fuzzy", 0),
            },
        )
        self.stdout.write(
            f"Recorded the facts of run {run.pk}: {run.register_rows:,} register rows, "
            f"{run.unique_entries:,} unique entries, {run.live_companies:,} live companies."
        )
