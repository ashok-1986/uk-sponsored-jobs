"""Shared pieces of the signed-in screens."""
from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse

from config.member_client import MemberClient


class ScreenPieceTests(TestCase):
    client_class = MemberClient

    def test_the_stat_strip_hides_a_cell_with_no_value(self):
        html = render_to_string("includes/stat_strip.html", {"stats": [
            ("Shown", 0, "zero is real"), ("Missing", None, "no data"), ("Blank", "", "no data"),
        ]})
        self.assertIn("Shown", html)
        self.assertNotIn("Missing", html)
        self.assertNotIn("Blank", html)

    def test_both_sponsor_tabs_render_and_mark_the_open_one(self):
        for name, other in (("jobs:search", "jobs:vacancy_list"), ("jobs:vacancy_list", "jobs:search")):
            response = self.client.get(reverse(name))
            self.assertContains(response, f'<a href="{reverse(name)}" aria-current="page">')
            self.assertContains(response, f'<a href="{reverse(other)}">')

    def test_a_role_code_in_search_goes_to_the_shortlist_not_the_directory(self):
        self.assertContains(self.client.get(reverse("jobs:search")), f'action="{reverse("jobs:shortlist")}"')
