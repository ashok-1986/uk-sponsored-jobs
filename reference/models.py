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
