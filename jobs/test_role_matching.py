"""Prompt 2, PR 1: what a student types finds roles, using the shipped CSV files."""
import io

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from config.member_client import MemberClient
from jobs.services import RoleDiscoveryService

DEGREES_NEEDING_THREE = [
    "Business", "International Business", "Business Management", "MSc International Business",
    "Computer Science", "Engineering", "Finance", "Accounting and Finance", "Marketing",
]
OTHER_DEGREES = [
    "Mechanical Engineering", "Civil Engineering", "Electrical Engineering", "Economics", "Data Science",
    "Human Resource Management",
]
SKILLS = [
    "Excel", "Microsoft Excel", "SQL", "Power BI", "Tableau", "Python", "Communication",
    "Project management", "Customer service", "Statistics", "Xero",
]


def codes(**kwargs):
    return [family.code for family in RoleDiscoveryService().discover(**kwargs)]


class RoleMatchingTests(TestCase):
    client_class = MemberClient

    @classmethod
    def setUpTestData(cls):
        call_command("load_soc", stdout=io.StringIO())

    def test_common_degrees_find_at_least_three_roles(self):
        for degree in DEGREES_NEEDING_THREE:
            with self.subTest(degree):
                self.assertGreaterEqual(len(codes(degree=degree)), 3)

    def test_every_listed_degree_and_skill_finds_something(self):
        for degree in OTHER_DEGREES:
            with self.subTest(degree):
                self.assertTrue(codes(degree=degree))
        for skill in SKILLS:
            with self.subTest(skill):
                self.assertTrue(codes(skills=skill))

    def test_case_spaces_punctuation_and_filler_words_are_ignored(self):
        expected = codes(degree="Computer Science")
        for typed in ("  computer   SCIENCE ", "BSc (Hons) Computer Science", "B.Sc. in Computer Science", "comp sci"):
            with self.subTest(typed):
                self.assertEqual(codes(degree=typed), expected)

    def test_same_input_gives_same_order(self):
        self.assertEqual(codes(degree="Engineering"), codes(degree="Engineering"))

    def test_an_exact_subject_is_not_drowned_by_a_shared_word(self):
        self.assertEqual(sorted(codes(degree="Mechanical Engineering")), ["2122", "2125", "2481"])
        self.assertEqual(sorted(codes(degree="Computer Science")), ["2133", "2134", "2135"])

    def test_a_subject_we_do_not_hold_borrows_only_from_a_meaningful_word(self):
        self.assertTrue(codes(degree="Software Development"))  # "software"
        self.assertEqual(codes(degree="Food Science"), [])  # "science" alone says nothing

    def test_a_broad_row_alone_does_not_link_a_longer_subject(self):
        for degree in ("Construction Management", "Hotel Management", "Waste Management"):
            with self.subTest(degree):
                self.assertEqual(codes(degree=degree), [])
        self.assertEqual(sorted(codes(degree="Project Management")), ["2125", "2133", "2431"])
        self.assertEqual(sorted(codes(degree="Human Resource Management")), ["1136", "3571"])
        self.assertIn("1136", codes(degree="Management"))

    def test_filler_only_input_finds_nothing(self):
        for typed in ("MSc", "MBA", "BSc (Hons)", "!!!"):
            with self.subTest(typed):
                self.assertEqual(codes(degree=typed), [])

    def test_c_plus_plus_and_c_sharp_keep_their_signs(self):
        self.assertEqual(codes(skills="C++"), ["2134"])
        self.assertEqual(codes(skills="c#"), ["2134"])
        self.assertEqual(codes(skills="C"), ["2124"])  # the whole word in "Embedded C"

    def test_alias_shows_the_reason_from_the_row_it_points_to(self):
        family = RoleDiscoveryService().discover(skills="ms excel")[0]
        self.assertIn("Excel", [skill for skill, _ in family.skill_reasons])

    def test_short_names_that_used_to_match_still_do(self):
        self.assertEqual(codes(skills="CAD"), ["3421"])
        self.assertEqual(codes(skills="Node"), ["2134"])

    def test_thin_results_say_so_and_full_results_do_not(self):
        url = reverse("jobs:role_discover")
        thin = self.client.get(url, {"skills": "Python"})
        self.assertContains(thin, "We found 1 role for this. Try a wider degree name, or add skills.")
        self.assertNotContains(self.client.get(url, {"degree": "Business"}), "for this. Try a wider")
