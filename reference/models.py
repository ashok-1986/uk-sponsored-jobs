from django.db import models

# The CSV files in data/soc are the source of truth; `manage.py load_soc` replaces these tables.


class SocOccupation(models.Model):
    code = models.CharField(max_length=4, primary_key=True)  # SOC 2020 unit group
    title = models.CharField(max_length=300)

    class Meta:
        db_table = "soc_occupation"


class SocDegreeMap(models.Model):
    degree_subject = models.CharField(max_length=200)
    soc = models.ForeignKey(
        SocOccupation, on_delete=models.CASCADE, db_column="soc_code", related_name="degree_maps"
    )
    reason = models.TextField()  # shown to the student in plain words (BR-06)

    class Meta:
        db_table = "soc_degree_map"
        constraints = [
            models.UniqueConstraint(fields=["degree_subject", "soc"], name="soc_degree_unique")
        ]


class SocSkillMap(models.Model):
    skill = models.CharField(max_length=200)
    soc = models.ForeignKey(
        SocOccupation, on_delete=models.CASCADE, db_column="soc_code", related_name="skill_maps"
    )
    reason = models.TextField()

    class Meta:
        db_table = "soc_skill_map"
        constraints = [models.UniqueConstraint(fields=["skill", "soc"], name="soc_skill_unique")]


class SocSicMap(models.Model):
    # One row per SIC 2007 class (5 digits, as Companies House writes it). `load_soc` expands the
    # prefixes in sic_map.csv into the official classes in sic_codes.csv.
    soc = models.ForeignKey(
        SocOccupation, on_delete=models.CASCADE, db_column="soc_code", related_name="sic_maps"
    )
    sic_code = models.CharField(max_length=5)
    reason = models.TextField()

    class Meta:
        db_table = "soc_sic_map"
        constraints = [models.UniqueConstraint(fields=["soc", "sic_code"], name="soc_sic_unique")]


class LaunchRole(models.Model):
    """A role we have researched. `load_roles` fills it from data/roles; only a person marks it reviewed."""

    class Sponsor(models.TextChoices):
        SPONSORABLE = "sponsorable", "Sponsorable"
        SHORTAGE_LIST_ONLY = "shortage_list_only", "Sponsorable only via shortage list"
        NOT_SPONSORABLE = "not_sponsorable", "Not sponsorable"
        NOT_CHECKED = "not_checked", "Not checked"

    class Review(models.TextChoices):
        DRAFT = "draft", "Draft"
        REVIEWED = "reviewed", "Reviewed"

    class Basis(models.TextChoices):
        READ = "read", "Read from the source"
        COMPUTED = "computed", "Computed"
        NONE = "none", "None"

    slug = models.SlugField(unique=True)
    title = models.CharField(max_length=200)
    # No database link: load_soc deletes and re-creates every occupation at each start, and a
    # cascade would take the review with it. load_roles checks the codes instead.
    main_soc = models.ForeignKey(
        SocOccupation, on_delete=models.DO_NOTHING, db_constraint=False, db_column="main_soc", related_name="+"
    )
    other_socs = models.JSONField(default=list, blank=True)
    sponsor_status = models.CharField(max_length=20, choices=Sponsor, default=Sponsor.NOT_CHECKED)
    review_status = models.CharField(max_length=10, choices=Review, default=Review.DRAFT)
    reviewed_by = models.CharField(max_length=254, blank=True)
    reviewed_on = models.DateField(null=True, blank=True)
    sponsor_note = models.CharField(max_length=300, blank=True)
    going_rate_gbp = models.PositiveIntegerField(null=True, blank=True)
    new_entrant_min_gbp = models.PositiveIntegerField(null=True, blank=True)
    figures_basis = models.CharField(max_length=10, choices=Basis, default=Basis.NONE)
    interest_weights = models.JSONField(default=dict, blank=True)
    weights_verified = models.BooleanField(default=False)
    nearest_sponsorable = models.JSONField(default=list, blank=True)
    part_time_titles = models.JSONField(default=list, blank=True)
    part_time_note = models.TextField(blank=True)
    source_url = models.URLField(max_length=500, blank=True)
    checked_on = models.DateField(null=True, blank=True)
    list_end_date = models.DateField(null=True, blank=True)
    source_hash = models.CharField(max_length=64, blank=True)  # of the whole CSV row, so any edit shows

    class Meta:
        db_table = "launch_role"
        ordering = ["slug"]

    def __str__(self):
        return self.title


class GoingRate(models.Model):
    """The gov.uk standard going rate for a SOC code. `load_pay` replaces the table from data/pay."""

    soc_code = models.CharField(max_length=4, primary_key=True)
    general_rate = models.PositiveIntegerField()
    new_entrant_rate = models.PositiveIntegerField()  # 70% of the going rate, before the threshold floor
    source_url = models.URLField(max_length=500)
    checked_on = models.DateField()

    class Meta:
        db_table = "going_rate"


class SalaryThreshold(models.Model):
    """The lowest salary whatever the going rate: "general" and "new_entrant"."""

    key = models.CharField(max_length=20, primary_key=True)
    amount = models.PositiveIntegerField()
    source_url = models.URLField(max_length=500)
    checked_on = models.DateField()

    class Meta:
        db_table = "salary_threshold"
