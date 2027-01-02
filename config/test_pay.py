from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from config.member_client import MemberClient
from reference.models import GoingRate, SalaryThreshold, SocOccupation
from reference.pay import minimums


class LoadPayTests(TestCase):
    def test_the_real_files_load(self):
        call_command("load_pay", stdout=StringIO())
        self.assertTrue(GoingRate.objects.exists())
        self.assertEqual(SalaryThreshold.objects.count(), 2)


class PayTests(TestCase):
    client_class = MemberClient

    def setUp(self):
        # Made-up rows, so correcting a real figure in data/pay never breaks these.
        source = {"source_url": "https://example.test/rates", "checked_on": "2027-01-02"}
        for key, amount in (("general", 41700), ("new_entrant", 33400)):
            SalaryThreshold.objects.create(key=key, amount=amount, **source)
        for code in ("2431", "4122"):
            GoingRate.objects.create(soc_code=code, general_rate=1, new_entrant_rate=1, **source)

    def test_each_minimum_is_the_higher_of_the_going_rate_and_the_threshold(self):
        GoingRate.objects.filter(pk="2431").update(general_rate=60000, new_entrant_rate=42000)
        GoingRate.objects.filter(pk="4122").update(general_rate=30000, new_entrant_rate=21000)
        pay = minimums(["2431", "4122", "0000"])
        self.assertEqual((pay["2431"]["usual"], pay["2431"]["new"]), (60000, 42000))
        self.assertEqual((pay["4122"]["usual"], pay["4122"]["new"]), (41700, 33400))
        self.assertNotIn("0000", pay)

    def test_the_check_finds_a_role_by_title_and_shows_the_source(self):
        SocOccupation.objects.create(code="2431", title="Made up analysts")
        response = self.client.get(reverse("jobs:pay_check"), {"q": "made up"})
        self.assertContains(response, "New entrant minimum")
        self.assertContains(response, "Open Government Licence")

    @override_settings(PAY_CHECK_ENABLED=False)
    def test_switched_off(self):
        self.assertEqual(self.client.get(reverse("jobs:pay_check")).status_code, 404)
        self.assertEqual(minimums(["2431"]), {})
