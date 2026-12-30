"""Read the public job boards listed in VACANCY_FEEDS and store their roles. Run weekly by GitHub Actions."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from jobs.vacancy_services import AshbySource, GreenhouseSource, LeverSource, RSSSource, VacancyIngestionService

SOURCES = {"greenhouse": GreenhouseSource, "lever": LeverSource, "ashby": AshbySource, "rss": RSSSource}
SECONDS_BETWEEN_BOARDS = 2


class Command(BaseCommand):
    help = "Ingest vacancies from the public job boards in VACANCY_FEEDS"

    def add_arguments(self, parser):
        parser.add_argument("--source", choices=[*SOURCES, "all"], default="all")
        parser.add_argument("--company", help="Only this board name")
        parser.add_argument("--dry-run", action="store_true", help="List the boards without reading them")

    def handle(self, *args, **options):
        feeds = [
            (source, feed)
            for source, listed in settings.VACANCY_FEEDS.items()
            for feed in listed
            if options["source"] in ("all", source) and options["company"] in (None, feed["board"])
        ]
        if not feeds:
            self.stdout.write("No employer feeds are configured in VACANCY_FEEDS (config/settings.py). Nothing to do.")
            return
        if options["dry_run"]:
            for source, feed in feeds:
                self.stdout.write(f"Would read {source}: {feed['board']}")
            return

        service = VacancyIngestionService()
        for source, feed in feeds:
            board = SOURCES[source](feed["url"] if source == "rss" else feed["board"])
            board.company_name = feed["name"]
            board.company_number = feed.get("company_number")
            service.add_source(board)
        stats = service.ingest_all(delay=SECONDS_BETWEEN_BOARDS)
        self.stdout.write(
            f"Ingested: {stats['created']} created, {stats['updated']} updated, "
            f"{stats['errors']} errors, {stats['total']} total"
        )
        if stats["errors"]:
            raise CommandError("Some boards could not be read; see the log above.")
