from io import StringIO

from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.alerts import unsubscribe_link
from accounts.models import Profile
from accounts.tests import make_user
from sponsors.models import Sponsor, SponsorIngest


@override_settings(ALERTS_ENABLED=True, SITE_URL="https://example.test")
class AlertTests(TestCase):
    def setUp(self):
        self.user = make_user(email="alerts@example.test")
        self.user.email_verified_at = timezone.now()
        self.user.save()
        old, new = (SponsorIngest.objects.create(source_url="https://example.test/r.csv", sha256=str(n),
                                                 status=status) for n, status in enumerate(["superseded", "active"]))
        for ingest, names in ((old, ["Old Ltd"]), (new, ["Old Ltd", "New Ltd"])):
            for name in names:
                Sponsor.objects.create(ingest=ingest, organisation_name=name, normalised_name=name.upper(),
                                       town="Leeds")
        Profile.objects.update_or_create(user=self.user, defaults={"city": "Leeds", "alert_new_sponsors": True})

    def run_command(self, *args):
        call_command("send_alerts", *args, stdout=StringIO())

    @override_settings(ALERTS_ENABLED=False)
    def test_switched_off_sends_nothing_and_does_not_fail(self):
        self.run_command("--send")
        self.assertEqual(mail.outbox, [])

    def test_nothing_goes_without_send(self):
        self.run_command()
        self.assertEqual(mail.outbox, [])

    def test_only_new_sponsors_are_sent_once_with_a_way_out(self):
        self.run_command("--send")
        self.run_command("--send")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("New Ltd", mail.outbox[0].body)
        self.assertNotIn("Old Ltd", mail.outbox[0].body)
        self.assertIn("/account/unsubscribe/", mail.outbox[0].body)

    def test_unsubscribe_works_signed_out_and_only_on_post(self):
        url = unsubscribe_link(self.user).removeprefix("https://example.test")
        self.client.get(url)
        self.assertTrue(Profile.objects.get(user=self.user).alert_new_sponsors)
        self.client.post(url)
        self.assertFalse(Profile.objects.get(user=self.user).alert_new_sponsors)
        self.assertEqual(self.client.get(reverse("unsubscribe", args=["bad"])).status_code, 404)
