from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from config.member_client import MemberClient
from reference.models import GoingRate, SocOccupation
from reference.pay import minimums


class PayTests(TestCase):
    client_class = MemberClient

    def setUp(self):
        call_command("load_pay", stdout=StringIO())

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
