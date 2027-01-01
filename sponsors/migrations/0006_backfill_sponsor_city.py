from django.db import migrations

from sponsors.normalise import clean_city


def fill_city(apps, schema_editor):
    """Set city on the active register version, the only one the site reads, in one UPDATE."""
    Sponsor = apps.get_model("sponsors", "Sponsor")
    towns = Sponsor.objects.filter(ingest__status="active").values_list("town", flat=True).distinct()
    pairs = [(town, city) for town in towns if (city := clean_city(town))]
    if not pairs:
        return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            "UPDATE sponsor_index AS s SET city = m.city "
            "FROM unnest(%s::text[], %s::text[]) AS m(town, city), sponsor_ingest AS i "
            "WHERE s.town = m.town AND s.ingest_id = i.id AND i.status = 'active'",
            [[town for town, _ in pairs], [city for _, city in pairs]],
        )


class Migration(migrations.Migration):
    dependencies = [("sponsors", "0005_sponsor_city")]
    operations = [migrations.RunPython(fill_city, migrations.RunPython.noop)]
