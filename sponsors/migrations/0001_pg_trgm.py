from django.contrib.postgres.operations import TrigramExtension
from django.db import migrations


class Migration(migrations.Migration):
    """pg_trgm must exist before the trigram index on ch_company is created."""

    operations = [TrigramExtension()]
