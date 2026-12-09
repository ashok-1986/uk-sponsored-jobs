from django.core.management.base import BaseCommand, CommandError

from sponsors.ingest import IngestError, ingest


class Command(BaseCommand):
    help = "Download the gov.uk sponsor register and make it the active version if it passes checks."

    def handle(self, *args, **options):
        try:
            version = ingest()
        except (IngestError, OSError) as exc:
            raise CommandError(f"Ingest failed, active version unchanged: {exc}") from exc
        if version is None:
            self.stdout.write("Register unchanged since the active version.")
        else:
            self.stdout.write(
                f"Version {version.id} active: {version.row_count} rows, "
                f"published {version.published_on}, ingested {version.ingested_at:%Y-%m-%d %H:%M} UTC"
            )
