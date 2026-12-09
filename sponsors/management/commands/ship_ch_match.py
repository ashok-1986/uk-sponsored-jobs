import os

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from sponsors.companies_house import MatchError
from sponsors.ship import LOCAL_HOSTS, pull_register, push_results, remote_state


class Command(BaseCommand):
    help = (
        "Match the remote's active register to Companies House on a scratch local database, then write "
        "only the matches back. Needs REMOTE_DATABASE_URL (the remote's direct, unpooled URL)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--only-if-unmatched", action="store_true",
            help="Do nothing when the remote's active register version already has a match run.",
        )

    def handle(self, *args, only_if_unmatched=False, **options):
        remote = os.environ.get("REMOTE_DATABASE_URL")
        if not remote:
            raise CommandError("Set REMOTE_DATABASE_URL to the remote database's direct (unpooled) URL.")
        if (connection.settings_dict["HOST"] or "localhost") not in LOCAL_HOSTS:
            raise CommandError(
                "Refusing to run: this empties the register tables and the local database is not on localhost."
            )
        state = remote_state(remote)
        if state is None:
            raise CommandError("No active register version on the remote. Run ingest_register first.")
        version_id, matched = state
        if matched and only_if_unmatched:
            self.stdout.write(f"Register version {version_id} is already matched; nothing to do.")
            return
        self.stdout.write(f"Pulling register version {version_id}")
        pull_register(remote, version_id)
        call_command("match_companies_house", stdout=self.stdout)
        try:
            shipped = push_results(remote, version_id)
        except MatchError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Shipped {shipped:,} match rows for register version {version_id}")
