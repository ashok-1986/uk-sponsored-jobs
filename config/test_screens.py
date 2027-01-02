"""Shared pieces of the signed-in screens."""
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

from django.template.loader import render_to_string
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile, User
from accounts.tests import PASSWORD, make_user
from billing.models import Order
from jobs.models import SavedEmployer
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

    @override_settings(SAVED_EMPLOYERS_ENABLED=False)
    def test_switched_off_there_is_no_status_or_remove_control(self):
        html = self.client.get(reverse("jobs:shortlist"), {"role_code": "2134"}).content.decode()
        main = html.split('<main id="main"')[1].split("</main>")[0]
        self.assertNotIn('name="status"', main)
        self.assertNotIn("Remove", main)


class YourDataTests(TestCase):
    def setUp(self):
        self.user = make_user(email="data@example.test")
        self.client.force_login(self.user)

    def test_the_export_is_the_students_own_details_as_a_file(self):
        response = self.client.get(reverse("export_data"))
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(response.json()["email"], "data@example.test")

    def test_deleting_needs_the_password(self):
        self.client.post(reverse("delete_account"), {"password": "wrong"})
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())
        self.client.post(reverse("delete_account"), {"password": PASSWORD})
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())

    def test_an_account_with_a_payment_record_is_not_deleted(self):
        Order.objects.create(user=self.user, tier="entry", amount_pence=999)
        self.assertContains(self.client.post(reverse("delete_account"), {"password": PASSWORD}), "payment record")
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())


class HoursTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user(email="hours@example.test"))

    def test_hours_are_shown_against_the_cap_for_the_course_level(self):
        self.client.post(reverse("save_hours"), {"course_level": "below_degree", "term_hours_per_week": "12"})
        response = self.client.get(reverse("account"))
        self.assertContains(response, "12 / 10")
        self.assertContains(response, "your visa may allow less, or none. That is over this limit.")

    @override_settings(HOURS_TRACKER_ENABLED=False)
    def test_switched_off_there_is_no_picker_and_no_save(self):
        self.assertNotContains(self.client.get(reverse("jobs:part_time")), "Save my hours")
        self.assertEqual(self.client.post(reverse("save_hours"), {}).status_code, 404)


class SavedEmployerTests(TestCase):
    def setUp(self):
        self.user = make_user(email="saved@example.test")
        self.client.force_login(self.user)

    def test_a_typed_employer_is_kept_once_updated_and_removed(self):
        for _ in range(2):
            self.client.post(reverse("jobs:save_employer"), {"name": "Made Up Ltd", "town": "Leeds"})
        employer = SavedEmployer.objects.get(user=self.user)
        self.assertContains(self.client.get(reverse("jobs:shortlist")), "Not found on the current register")
        url = reverse("jobs:update_saved", args=[employer.pk])
        self.client.post(url, {"status": "approached", "next_step": "Email them"})
        self.assertContains(self.client.get(reverse("account")), "Made Up Ltd, Approached")
        self.client.post(url, {"remove": "1"})
        self.assertFalse(SavedEmployer.objects.exists())

    def test_another_students_employer_cannot_be_changed(self):
        other = make_user(email="other@example.test")
        theirs = SavedEmployer.objects.create(user=other, name="Theirs", normalised_name="THEIRS")
        response = self.client.post(reverse("jobs:update_saved", args=[theirs.pk]), {"remove": "1"})
        self.assertEqual(response.status_code, 404)
        self.assertTrue(SavedEmployer.objects.filter(pk=theirs.pk).exists())

    def test_priority_actions_come_from_the_students_own_data(self):
        Profile.objects.update_or_create(user=self.user, defaults={"visa_end_date": timezone.localdate()
                                                                   + timedelta(days=30)})
        SavedEmployer.objects.create(user=self.user, name="Acme", normalised_name="ACME")
        response = self.client.get(reverse("account"))
        self.assertContains(response, "Finish your profile")
        self.assertContains(response, "Your visa has 30 days left")
        self.assertContains(response, "not approached yet: 1")

    def test_back_never_leaves_the_site(self):
        response = self.client.post(reverse("jobs:save_employer"), {"name": "Acme", "back": "https://example.test/x"})
        self.assertEqual(response["Location"], reverse("jobs:shortlist"))
