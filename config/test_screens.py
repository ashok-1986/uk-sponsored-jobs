"""Shared pieces of the signed-in screens."""
from urllib.parse import parse_qs, urlsplit

from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse

from accounts.tests import PASSWORD, make_user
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

    def test_the_part_time_page_offers_only_real_search_links(self):
        response = self.client.get(reverse("jobs:part_time"), {"q": "Barista", "town": "Leeds"})
        cards = response.content.decode().split('class="results-list role-cards"')[1].split("</ul>")[0]
        self.assertEqual(cards.count("<li"), 1)
        self.assertIn("https://www.jobs.nhs.uk/candidate/search/results?keyword=barista", cards)
        self.assertNotIn("\u00a3", cards)


class QuickFitTests(TestCase):
    def test_a_signed_out_visitor_keeps_the_typed_values_through_the_login_gate(self):
        self.assertContains(self.client.get(reverse("home")), f'action="{reverse("jobs:role_discover")}"')
        response = self.client.get(reverse("jobs:role_discover"), {"degree": "Data", "city": "Leeds"})
        url = urlsplit(response["Location"])
        self.assertEqual(url.path, reverse("login"))
        self.assertEqual(parse_qs(url.query)["next"], [f"{reverse('jobs:role_discover')}?degree=Data&city=Leeds"])

    def test_logging_in_from_the_quick_fit_check_lands_on_the_role_results(self):
        make_user(email="fit@example.test")
        gate = self.client.get(reverse("jobs:role_discover"), {"degree": "Data", "city": "Leeds"})["Location"]
        response = self.client.post(gate, {"username": "fit@example.test", "password": PASSWORD})
        self.assertRedirects(response, f"{reverse('jobs:role_discover')}?degree=Data&city=Leeds",
                             fetch_redirect_response=False)


class ShortlistScreenTests(TestCase):
    client_class = MemberClient

    def test_there_is_no_status_or_remove_control_before_saved_employers_exist(self):
        html = self.client.get(reverse("jobs:shortlist"), {"role_code": "2134"}).content.decode()
        main = html.split('<main id="main"')[1].split("</main>")[0]
        self.assertNotIn('name="status"', main)
        self.assertNotIn("Remove", main)
