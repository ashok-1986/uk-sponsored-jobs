from django.test import TestCase
from django.urls import reverse

from config.member_client import MemberClient


class PartTimeQuickFitTests(TestCase):
    client_class = MemberClient

    def test_part_time_with_no_strength_goes_to_the_part_time_searches(self):
        response = self.client.get(reverse("jobs:role_discover"), {"mode": "part_time", "degree": "Law"})
        self.assertRedirects(response, reverse("jobs:part_time"), fetch_redirect_response=False)
