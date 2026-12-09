"""
Management command: ingest vacancies from employer feeds.

This command is run periodically (via cron) to fetch and ingest
vacancies from employer job board feeds (Greenhouse, Lever, Ashby, RSS).
"""
import logging
from django.core.management.base import BaseCommand
from django.utils import timezone
from django.db import transaction

from jobs.models import Vacancy
from jobs.vacancy_services import VacancyIngestionService

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Ingest vacancies from employer job board feeds"

    def add_arguments(self, parser):
        parser.add_argument(
            "--source",
            choices=["greenhouse", "lever", "ashby", "rss", "all"],
            default="all",
            help="Specific source to ingest from",
        )
        parser.add_argument(
            "--company",
            type=str,
            help="Specific company to ingest (for greenhouse/lever/ashby)",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show what would be done without saving",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=1000,
            help="Max vacancies to process per source",
        )

    def handle(self, *args, **options):
        source_filter = options["source"]
        company = options["company"]
        dry_run = options["dry_run"]
        limit = options["limit"]

        from jobs.vacancy_services import (
            VacancyIngestionService,
            GreenhouseSource,
            LeverSource,
            AshbySource,
            RSSSource,
        )

        service = VacancyIngestionService()

        # Add sources based on filter
        if source_filter in ("all", "greenhouse"):
            if not hasattr(settings, "GREENHOUSE_COMPANIES"):
                self.stdout.write("No GREENHOUSE_COMPANIES configured, skipping Greenhouse")
            else:
                for company_name, token in settings.GREENHOUSE_COMPANIES.items():
                    if company and company != company_name:
                        continue
                    service.add_source(GreenhouseSource(company_name, token))

        if source_filter in ("all", "lever"):
            if not hasattr(settings, "LEVER_COMPANIES"):
                self.stdout.write("No LEVER_COMPANIES configured, skipping Lever")
            else:
                for company_name in settings.LEVER_COMPANIES:
                    if company and company != company_name:
                        continue
                    service.add_source(LeverSource(company_name))

        if source_filter in ("all", "ashby"):
            if not hasattr(settings, "ASHBY_COMPANIES"):
                self.stdout.write("No ASHBY_COMPANIES configured, skipping Ashby")
            else:
                for company_name in settings.ASHBY_COMPANIES:
                    if company and company != company_name:
                        continue
                    service.add_source(AshbySource(company_name))

        if source_filter in ("all", "rss"):
            if not hasattr(settings, "RSS_FEEDS"):
                self.stdout.write("No RSS_FEEDS configured, skipping RSS")
            else:
                for feed_url, company_name in settings.RSS_FEEDS.items():
                    if company and company != company_name:
                        continue
                    service.add_source(RSSSource(feed_url, company_name))

        if not dry_run:
            stats = service.ingest_all()
            self.stdout.write(
                self.style.SUCCESS(
                    f"Ingested: {stats['created']} created, {stats['updated']} updated, "
                    f"{stats['errors']} errors, {stats['total']} total"
                )
            )
        else:
            self.stdout.write("Dry run - no changes saved")


# NOTE: Add to config/settings.py:
# GREENHOUSE_COMPANIES = {"company-name": "api-token"}  # or None for public
# LEVER_COMPANIES = ["company-name"]
# ASHBY_COMPANIES = ["company-name"]
# RSS_FEEDS = {"https://example.com/jobs.rss": "Company Name"}