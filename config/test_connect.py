"""The door-aware menu, profile prefill, and the pages that were hidden or unplugged."""
import re
from datetime import date

from django.test import TestCase
from django.urls import reverse

from accounts.models import Profile, User
from config.member_client import MemberClient


def student(mode="full_time", **fields):
    user = User.objects.create_user(f"{mode}@example.test", "a-long-password-123")
    Profile.objects.create(user=user, mode=mode, **fields)
    return user


class MenuTests(TestCase):
    client_class = MemberClient

    def menu(self):
        html = self.client.get(reverse("home")).content.decode()
        nav = html.split('<nav class="masthead-nav"')[1].split("</nav>")[0]
        return re.findall(r">([^<>]+)</a>", nav)

    def test_a_visitor_sees_both_doors(self):
        self.assertEqual(self.menu(), ["Your roles", "Part-time", "Sponsors", "Check an employer", "How it works", "CV check"])

    def test_the_full_time_door(self):
        self.client.force_login(student())
        self.assertEqual(self.menu(), ["Your roles", "Check an employer", "Sponsors", "How it works", "CV check"])

    def test_the_part_time_door(self):
        self.client.force_login(student("part_time"))
        self.assertEqual(self.menu(), ["Part-time", "Your roles", "How it works", "CV check"])

    def test_an_account_with_no_profile_sees_everything(self):
        self.client.force_login(User.objects.create_user("staff@example.test", "a-long-password-123"))
        self.assertEqual(len(self.menu()), 6)

    def test_the_employer_check_marks_itself_current(self):
        self.assertContains(self.client.get(reverse("jobs:employer_check")), 'aria-current="page">Check an employer</a>')


class PrefillTests(TestCase):
    url = reverse("jobs:role_discover")

    def test_a_saved_degree_fills_the_form_and_searches(self):
        self.client.force_login(student(degree="Computer Science", skills="Python"))
        response = self.client.get(self.url)
        self.assertEqual((response.context["degree"], response.context["skills"]), ("Computer Science", "Python"))
        self.assertTrue(response.context["searched"])
        self.assertContains(response, "Filled from your profile")
        self.assertNotContains(response, "Save this degree")

    def test_skills_alone_fill_the_form_without_searching(self):
        self.client.force_login(student(skills="Python"))
        response = self.client.get(self.url)
        self.assertContains(response, 'value="Python"')
        self.assertFalse(response.context["searched"])
        self.assertNotContains(response, "No role families found")

    def test_the_url_wins_even_when_empty(self):
        self.client.force_login(student(degree="Computer Science"))
        self.assertEqual(self.client.get(self.url, {"degree": "Law"}).context["degree"], "Law")
        cleared = self.client.get(self.url, {"degree": "", "skills": ""})
        self.assertEqual(cleared.context["degree"], "")
        self.assertNotContains(cleared, "Filled from your profile")

    def test_a_different_degree_can_be_saved_and_nothing_else_changes(self):
        user = student(degree="Law", skills="Research", city="Leeds", visa_end_date=date(2027, 5, 1))
        self.client.force_login(user)
        self.assertContains(self.client.get(self.url, {"degree": "Economics"}), "Save this degree to your profile")
        response = self.client.post(reverse("jobs:save_degree"), {"degree": "Economics", "skills": "Excel"})
        self.assertRedirects(response, f"{self.url}?degree=Economics&skills=Excel")
        profile = Profile.objects.get(user=user)
        self.assertEqual(
            (profile.degree, profile.skills, profile.city, profile.visa_end_date),
            ("Economics", "Research", "Leeds", date(2027, 5, 1)),
        )

    def test_saving_needs_a_login_a_post_and_a_sensible_value(self):
        self.assertEqual(self.client.post(reverse("jobs:save_degree"), {"degree": "Law"}).status_code, 302)
        self.client.force_login(student(degree="Law"))
        for degree in ("", "x" * 201):
            self.assertEqual(self.client.post(reverse("jobs:save_degree"), {"degree": degree}).status_code, 400)
        self.assertEqual(self.client.get(reverse("jobs:save_degree")).status_code, 405)
        self.assertEqual(Profile.objects.get().degree, "Law")


class VisaPrefillTests(TestCase):
    client_class = MemberClient

    url = reverse("free_tools:visa_runway")

    def test_the_saved_date_fills_the_field_and_the_url_wins(self):
        self.client.force_login(student(visa_end_date=date(2031, 5, 1)))
        response = self.client.get(self.url)
        self.assertContains(response, 'value="2031-05-01"')
        self.assertGreater(response.context["result"]["days_left"], 0)
        self.assertContains(self.client.get(self.url, {"visa_expiry": "2030-01-02"}), 'value="2030-01-02"')
        applied = self.client.get(self.url, {"application_date": "2027-02-01"})
        self.assertNotContains(applied, 'value="2031-05-01"')
        self.assertContains(response, 'name="filled" value="2031-05-01"')
        # The form sends its own filled date back: ignored. The same date given by the student: kept.
        resent = self.client.get(self.url, {"visa_expiry": "2031-05-01", "filled": "2031-05-01",
                                            "application_date": "2027-02-01"})
        self.assertEqual(resent.context["result"]["days_left"], applied.context["result"]["days_left"])
        # No marker on that page, so typing the same date into it next is kept (the "given" request below).
        self.assertNotContains(resent, 'name="filled"')
        given = self.client.get(self.url, {"visa_expiry": "2031-05-01", "application_date": "2027-02-01"})
        self.assertContains(given, "Days left are counted to your expiry date, 2031-05-01.")
        typed = self.client.get(self.url, {"visa_expiry": "2030-01-02", "application_date": "2027-02-01"})
        self.assertContains(typed, "Days left are counted to your expiry date, 2030-01-02.")
        self.assertContains(typed, "Graduate visa ends:")

    def test_a_visitor_gets_an_empty_field(self):
        self.assertNotIn("days_left", self.client.get(self.url).context["result"])


class HiddenPageTests(TestCase):
    client_class = MemberClient

    def test_cv_help_is_not_offered_but_still_answers(self):
        self.client.force_login(student())
        for name in ("account", "jobs:part_time"):
            self.assertNotContains(self.client.get(reverse(name)), reverse("jobs:cv_pack"))
        self.assertEqual(self.client.get(reverse("jobs:cv_pack")).status_code, 200)

    def test_the_account_page_links_to_the_visa_runway(self):
        self.client.force_login(student())
        html = self.client.get(reverse("account")).content.decode()
        self.assertIn(reverse("free_tools:visa_runway"), html.split('<main id="main"')[1].split("</main>")[0])

    def test_nothing_links_to_vacancies_while_there_are_none(self):
        for name in ("home", "jobs:shortlist", "jobs:role_discover"):
            self.assertNotContains(self.client.get(reverse(name)), reverse("jobs:vacancy_list"))

    def test_the_empty_vacancy_page_says_why_and_points_to_the_directory(self):
        response = self.client.get(reverse("jobs:vacancy_list"), {"q": "python"})
        self.assertContains(response, "No live vacancies yet. Use the directory to find employers to approach.")
        main = response.content.decode().split('<main id="main"')[1].split("</main>")[0]
        self.assertIn(f'<a class="pill pill--primary" href="{reverse("jobs:search")}">Sponsor directory</a>', main)
        self.assertNotContains(response, 'name="employment_type"')
