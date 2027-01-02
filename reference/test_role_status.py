"""Prompt 2, PR 2: a role no person has reviewed is "Not checked" and names no employers."""
import csv
import io
import tempfile
from datetime import date
from pathlib import Path

from django.conf import settings
from django.contrib.admin.models import LogEntry
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from config.member_client import MemberClient
from reference.models import LaunchRole, SocSicMap
from reference.role_status import public_status
from sponsors.models import CompaniesHouseMatch, Sponsor, SponsorIngest

SHIPPED = settings.BASE_DIR / "data" / "roles" / "launch_roles.csv"


def load(name, **kwargs):
    call_command(name, stdout=io.StringIO(), **kwargs)


def review(*slugs):
    """Only tests and the admin action may do this."""
    LaunchRole.objects.filter(slug__in=slugs).update(review_status="reviewed")


def shipped_rows():
    with SHIPPED.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class Loaded(TestCase):
    client_class = MemberClient

    @classmethod
    def setUpTestData(cls):
        load("load_soc")
        load("load_roles")

    def load_changed(self, which=None, **changes):
        rows = shipped_rows()
        for row in rows:
            if row["slug"] == which:
                row.update(changes)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "roles.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        load("load_roles", file=path)


class LoaderTests(Loaded):
    def test_eight_roles_load_as_drafts(self):
        self.assertEqual(LaunchRole.objects.count(), 8)
        self.assertFalse(LaunchRole.objects.exclude(review_status="draft").exists())
        role = LaunchRole.objects.get(slug="business-analyst")
        self.assertEqual(role.interest_weights, {"C": 3, "I": 2, "E": 1})
        self.assertEqual((role.going_rate_gbp, role.new_entrant_min_gbp, role.figures_basis), (50200, 35140, "computed"))
        self.assertIsNone(role.list_end_date)

    def test_a_review_survives_a_restart(self):
        review("data-analyst")
        load("load_soc")  # deletes and re-creates every occupation, as each deploy does
        load("load_roles")
        self.assertEqual(public_status("3544"), "shortage_list_only")

    def test_a_changed_row_goes_back_to_draft(self):
        review("data-analyst", "finance-assistant")
        self.load_changed("data-analyst", going_rate_gbp="35000")
        self.assertEqual(public_status("3544"), "not_checked")
        self.assertEqual(public_status("4122"), "shortage_list_only")

    def test_an_edit_to_a_column_the_table_does_not_keep_is_still_a_change(self):
        review("data-analyst")
        self.load_changed("data-analyst", onet_url="https://example.test/")
        self.assertEqual(public_status("3544"), "not_checked")

    def test_bad_rows_are_rejected(self):
        for changes, message in (
            ({"main_soc": "0000"}, "unknown SOC code"),
            ({"nearest_sponsorable": "0000"}, "unknown SOC code"),
            ({"slug": "business-analyst"}, "used twice"),
            ({"other_socs": "2431"}, "already belongs"),
            ({"interest_weights": "CIZ"}, "interest_weights"),
            ({"interest_weights": "CICE"}, "interest_weights"),
            ({"sponsor_status": "maybe"}, "sponsor_status"),
            ({"source_url": ""}, "source_url"),
            ({"checked_on": ""}, "checked_on"),
        ):
            with self.subTest(changes), self.assertRaisesMessage(CommandError, message):
                self.load_changed("data-analyst", **changes)
        self.assertEqual(LaunchRole.objects.get(slug="data-analyst").going_rate_gbp, 34900)


class PublicStatusTests(Loaded):
    def test_every_code_that_can_show_employers_has_an_industry_link(self):
        codes = {
            code
            for role in LaunchRole.objects.filter(sponsor_status__in=("sponsorable", "shortage_list_only"))
            for code in (role.main_soc_id, *role.other_socs)
        }
        self.assertEqual(codes - set(SocSicMap.objects.values_list("soc_id", flat=True)), set())

    def test_drafts_and_unknown_codes_are_not_checked(self):
        for code in ("2431", "2121", "9999", ""):
            with self.subTest(code):
                self.assertEqual(public_status(code), "not_checked")

    def test_a_reviewed_role_answers_for_its_other_codes_too(self):
        review("project-engineer")
        self.assertEqual(public_status("2129"), "sponsorable")
        self.assertEqual(public_status("2121"), "sponsorable")


class PageTests(Loaded):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        ingest = SponsorIngest.objects.create(source_url="https://example.test/r.csv", sha256="0" * 64, status="active")
        sponsor = Sponsor.objects.create(
            ingest=ingest, organisation_name="Fake Consulting Ltd", normalised_name="FAKE CONSULTING",
            town="Leeds", route="Skilled Worker", type_rating="Worker (A rating)",
        )
        sic = SocSicMap.objects.filter(soc_id="2431").values_list("sic_code", flat=True).first()
        CompaniesHouseMatch.objects.create(
            sponsor=sponsor, match_score=0, match_method="none", band="unmatched", sic_codes=[sic]
        )

    def shortlist(self, *codes):
        return self.client.get(reverse("jobs:shortlist"), {"role_code": list(codes)})

    def discover(self):
        return self.client.get(reverse("jobs:role_discover"), {"degree": "Business"})

    def test_a_draft_role_names_no_employers(self):
        response = self.shortlist("2431")
        self.assertContains(response, "We have not checked this role yet, so we cannot show employers for it.")
        self.assertNotContains(response, "Fake Consulting Ltd")

    def test_a_reviewed_role_names_employers(self):
        review("business-analyst")
        self.assertContains(self.shortlist("2431"), "Fake Consulting Ltd")

    def test_a_reviewed_role_with_no_industry_link_does_not_say_not_checked(self):
        review("data-analyst")
        SocSicMap.objects.filter(soc_id="3544").delete()
        response = self.shortlist("3544")
        self.assertContains(response, "We have no list of industries for this role yet")
        self.assertNotContains(response, "We have not checked")

    def test_not_sponsorable_says_so_and_offers_only_reviewed_alternatives(self):
        review("administrator")
        response = self.shortlist("4159")
        self.assertContains(response, "cannot be sponsored as an entry role")
        self.assertContains(response, reverse("jobs:part_time"))
        self.assertNotContains(response, "Fake Consulting Ltd")
        self.assertNotContains(response, "?role_code=4122")
        review("finance-assistant")
        self.assertContains(self.shortlist("4159"), "?role_code=4122")

    def test_the_shortlist_states_the_shortage_list_condition(self):
        review("data-analyst")
        self.assertContains(self.shortlist("3544"), "Sponsorable only via shortage list: Data analysts.")

    def test_alternatives_show_for_a_secondary_code_too(self):
        LaunchRole.objects.filter(slug="administrator").update(other_socs=["4151"])
        review("administrator", "finance-assistant")
        self.assertContains(self.shortlist("4151"), "?role_code=4122")

    def test_role_cards_wear_a_badge_and_link_only_when_reviewed(self):
        response = self.discover()
        self.assertContains(response, "Not checked")
        self.assertContains(response, "We have not reviewed this role yet.")
        self.assertNotContains(response, "?role_code=")
        self.assertNotContains(response, "See employers for all these roles")

        review("business-analyst")
        response = self.discover()
        self.assertContains(response, "Sponsorable")
        self.assertContains(response, "?role_code=2431")
        self.assertContains(response, 'name="role_code" value="2431"')
        self.assertNotContains(response, "?role_code=3556")
        self.assertNotContains(response, 'name="role_code" value="3556"')

    def test_a_not_sponsorable_card_says_so_and_never_links_to_employers(self):
        review("customer-service-executive")
        response = self.client.get(reverse("jobs:role_discover"), {"skills": "Customer service"})
        self.assertContains(response, "Not sponsorable")
        self.assertNotContains(response, "?role_code=7211")

    def test_shortage_list_badge_says_the_list_can_change(self):
        review("hr-assistant")
        response = self.discover()
        self.assertContains(response, "Sponsorable only via shortage list")
        self.assertContains(response, "This list can change.")


class AdminTests(Loaded):
    client_class = TestCase.client_class

    def setUp(self):
        self.staff = User.objects.create_user(email="staff@example.test", password="a-long-test-passphrase")
        self.staff.is_staff = True
        self.staff.save()
        self.list_url = reverse("admin:reference_launchrole_changelist")

    def mark(self, *slugs, meanwhile=lambda: None):
        self.client.get(self.list_url)
        meanwhile()
        ids = list(LaunchRole.objects.filter(slug__in=slugs).values_list("pk", flat=True))
        return self.client.post(self.list_url, {"action": "mark_reviewed", "_selected_action": ids}, follow=True)

    def test_only_staff_get_in(self):
        response = self.client.get(self.list_url, follow=True)
        self.assertIn(reverse("login"), response.redirect_chain[-1][0])
        student = User.objects.create_user(email="s@example.test", password="a-long-test-passphrase")
        self.client.force_login(student)
        self.assertEqual(self.client.get(self.list_url, follow=True).status_code, 404)

    def test_admin_has_no_password_form_of_its_own(self):
        response = self.client.post(reverse("admin:login"), {"username": "staff@example.test", "password": "x"})
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_the_action_marks_and_records_who(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.mark("data-analyst").status_code, 200)
        role = LaunchRole.objects.get(slug="data-analyst")
        self.assertEqual(
            (role.review_status, role.reviewed_by, role.reviewed_on),
            ("reviewed", "staff@example.test", date.today()),
        )
        self.assertEqual(public_status("3544"), "shortage_list_only")
        self.assertEqual(LogEntry.objects.get().user, self.staff)

    def test_admin_has_no_password_change_form_either(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("admin:password_change"))
        self.assertRedirects(response, reverse("password_reset"), fetch_redirect_response=False)

    def test_the_action_refuses_a_role_with_no_source(self):
        LaunchRole.objects.filter(slug="administrator").update(source_url="")
        self.client.force_login(self.staff)
        self.assertContains(self.mark("administrator", "data-analyst"), "no source or check date")
        self.assertEqual(LaunchRole.objects.get(slug="administrator").review_status, "draft")
        self.assertEqual(LaunchRole.objects.get(slug="data-analyst").review_status, "reviewed")

    def test_a_role_that_changed_after_the_list_was_opened_is_not_marked(self):
        self.client.force_login(self.staff)
        response = self.mark("data-analyst", meanwhile=lambda: self.load_changed("data-analyst", sponsor_note="New."))
        self.assertContains(response, "changed since you opened the list")
        self.assertEqual(LaunchRole.objects.get(slug="data-analyst").review_status, "draft")

    def test_nobody_can_add_edit_or_delete_a_role_by_hand(self):
        self.client.force_login(self.staff)
        role = LaunchRole.objects.get(slug="data-analyst")
        self.assertEqual(self.client.get(reverse("admin:reference_launchrole_add")).status_code, 403)
        self.client.post(reverse("admin:reference_launchrole_change", args=[role.pk]), {"review_status": "reviewed"})
        self.assertEqual(self.client.get(reverse("admin:reference_launchrole_delete", args=[role.pk])).status_code, 403)
        role.refresh_from_db()
        self.assertEqual(role.review_status, "draft")
