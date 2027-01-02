"""Send the opt-in alerts. Nothing is sent without --send. render.yaml runs it weekly."""
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from accounts.alerts import LISTED, new_sponsors, unsubscribe_link
from accounts.emails import send
from accounts.models import Profile


class Command(BaseCommand):
    help = "Email students who opted in. Without --send, only counts what would go."

    def add_arguments(self, parser):
        parser.add_argument("--send", action="store_true")
        parser.add_argument("--threshold-text", help="File with the threshold note, written by the owner.")

    def handle(self, *args, **options):
        if not settings.ALERTS_ENABLED:
            # Not an error: the cron job runs while alerts are still off.
            self.stdout.write("Alerts are switched off (ALERTS_ENABLED). Nothing sent.")
            return
        if options["send"] and not settings.SITE_URL:
            raise CommandError("Set SITE_URL first: every email needs a working unsubscribe link.")
        note = Path(options["threshold_text"]).read_text(encoding="utf-8").strip() if options["threshold_text"] else ""
        digests = notes = failed = 0
        people = Profile.objects.select_related("user").filter(
            Q(alert_new_sponsors=True) | Q(alert_threshold=True),
            user__is_active=True, user__email_verified_at__isnull=False)
        for profile in people.iterator():
            link = unsubscribe_link(profile.user)

            def deliver(subject, text):
                body = f"{text}\n\nStop these emails: {link}\n"
                return not options["send"] or send(subject, body, profile.user.email)

            if profile.alert_new_sponsors:
                names, covered = new_sponsors(profile)
                ok = True
                if names:
                    more = f"\nand {len(names) - LISTED} more" if len(names) > LISTED else ""
                    ok = deliver("New licensed sponsors in your cities",
                                 "New on the gov.uk sponsor register since our last email:\n\n"
                                 + "\n".join(names[:LISTED]) + more
                                 + "\n\nA sponsor licence is not a vacancy or a job offer.")
                    digests += ok
                    failed += not ok
                if ok and options["send"]:
                    Profile.objects.filter(pk=profile.pk).update(alerted_ingest_id=covered)
            if note and profile.alert_threshold:
                ok = deliver("Visa salary threshold update", note)
                notes += ok
                failed += not ok
        verb = "Sent" if options["send"] else "Would send"
        self.stdout.write(f"{verb}: {digests} sponsor emails, {notes} threshold notes. Failed: {failed}.")
