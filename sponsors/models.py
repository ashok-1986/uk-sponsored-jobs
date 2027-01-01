from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.db import models


class SponsorIngest(models.Model):
    """One downloaded version of the gov.uk register. At most one is active."""

    class Status(models.TextChoices):
        LOADING = "loading"
        ACTIVE = "active"
        SUPERSEDED = "superseded"
        FAILED = "failed"

    source_url = models.URLField(max_length=500)
    sha256 = models.CharField(max_length=64)
    published_on = models.DateField(null=True, blank=True)
    ingested_at = models.DateTimeField(auto_now_add=True)
    row_count = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=10, choices=Status, default=Status.LOADING)
    error = models.TextField(blank=True)

    class Meta:
        db_table = "sponsor_ingest"
        constraints = [
            models.UniqueConstraint(
                fields=["status"], condition=models.Q(status="active"), name="one_active_ingest"
            )
        ]


class Sponsor(models.Model):
    """One register row as published, plus our normalised name for matching."""

    ingest = models.ForeignKey(SponsorIngest, on_delete=models.CASCADE, related_name="sponsors")
    organisation_name = models.CharField(max_length=500)
    normalised_name = models.CharField(max_length=500)
    town = models.CharField(max_length=200, blank=True)
    city = models.CharField(max_length=200, blank=True, default="", db_default="")  # clean_city(town)
    county = models.CharField(max_length=200, blank=True)
    type_rating = models.CharField(max_length=200, blank=True)
    route = models.CharField(max_length=200, blank=True)

    class Meta:
        db_table = "sponsor_index"
        indexes = [models.Index(fields=["ingest", "normalised_name"])]


class CHCompany(models.Model):
    """Staging copy of the Companies House monthly snapshot (live companies only)."""

    company_number = models.CharField(max_length=8, primary_key=True)
    name = models.CharField(max_length=300)
    normalised_name = models.CharField(max_length=300)
    status = models.CharField(max_length=100, blank=True)
    postcode = models.CharField(max_length=20, blank=True)
    post_town = models.CharField(max_length=100, blank=True)
    sic_codes = ArrayField(models.CharField(max_length=10), default=list, blank=True)
    snapshot_date = models.DateField()

    class Meta:
        db_table = "ch_company"
        # The loader drops and rebuilds these around its bulk COPY.
        indexes = [
            models.Index(fields=["normalised_name"], name="ch_company_name_idx"),
            GinIndex(name="ch_company_name_trgm", fields=["normalised_name"], opclasses=["gin_trgm_ops"]),
        ]


class CompaniesHouseMatch(models.Model):
    """Best Companies House match for one register row. Unmatched rows are kept with blank fields."""

    class Method(models.TextChoices):
        EXACT = "exact"
        FUZZY = "fuzzy"
        NONE = "none"

    class Band(models.TextChoices):
        CLEAN = "clean"
        QUESTIONABLE = "questionable"
        UNMATCHED = "unmatched"

    sponsor = models.OneToOneField(Sponsor, on_delete=models.CASCADE, related_name="ch_match")
    company_number = models.CharField(max_length=8, blank=True)
    company_name = models.CharField(max_length=300, blank=True)
    company_status = models.CharField(max_length=100, blank=True)
    postcode = models.CharField(max_length=20, blank=True)
    post_town = models.CharField(max_length=100, blank=True)
    sic_codes = ArrayField(models.CharField(max_length=10), default=list, blank=True)
    match_score = models.PositiveSmallIntegerField()
    match_method = models.CharField(max_length=10, choices=Method)
    band = models.CharField(max_length=12, choices=Band)
    snapshot_date = models.DateField(null=True, blank=True)
    matched_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "companies_house_match"


class IndexRun(models.Model):
    """The dated facts of one match run.

    The site states these numbers instead of recounting them. Counting the
    Companies House snapshot takes seconds, and the figures only change when the
    monthly job runs, so they are recorded once and read from here.
    """

    ingest = models.OneToOneField(SponsorIngest, on_delete=models.CASCADE, related_name="index_run")
    snapshot_date = models.DateField()
    live_companies = models.PositiveIntegerField(default=0)
    register_rows = models.PositiveIntegerField(default=0)
    unique_entries = models.PositiveIntegerField(default=0)
    clean_rows = models.PositiveIntegerField(default=0)
    questionable_rows = models.PositiveIntegerField(default=0)
    unmatched_rows = models.PositiveIntegerField(default=0)
    # The register lists an organisation once per route. These count the
    # distinct organisations, which is what a reader is actually asking about.
    clean_entries = models.PositiveIntegerField(default=0)
    questionable_entries = models.PositiveIntegerField(default=0)
    unmatched_entries = models.PositiveIntegerField(default=0)
    exact_rows = models.PositiveIntegerField(default=0)
    fuzzy_rows = models.PositiveIntegerField(default=0)
    ran_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "index_run"
        ordering = ["-ran_at"]
