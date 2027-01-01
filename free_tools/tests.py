from django.test import TestCase
from django.urls import reverse
from config.member_client import MemberClient


class GraduateVisaLengthTests(TestCase):
    client_class = MemberClient

    """https://www.gov.uk/graduate-visa (read 10 December 2026): 2 years if you apply on or before
    31 December 2026, 18 months if you apply on or after 1 January 2027, 3 years with a doctorate."""

    def page(self, applied):
        return self.client.get(reverse("free_tools:visa_runway"), {"visa_type": "graduate", "application_date": applied})

    def end_date(self, applied):
        return self.page(applied).context["result"]["visa_end_date"]

    def test_applying_on_31_december_2026_gives_two_years(self):
        self.assertEqual(self.end_date("2026-12-31"), "2028-12-31")

    def test_applying_on_1_january_2027_gives_18_months(self):
        self.assertEqual(self.end_date("2027-01-01"), "2028-07-01")

    def test_a_month_end_stays_inside_the_month(self):
        self.assertEqual(self.end_date("2027-08-31"), "2029-02-28")

    def test_page_says_which_length_it_used_and_that_a_doctorate_differs(self):
        response = self.page("2027-01-01")
        self.assertContains(response, "Counted as 18 months from your application date")
        self.assertContains(response, "doctorate gets 3 years")
        self.assertNotContains(response, "Graduate (2 years)")


class HowItWorksSignUpTests(TestCase):
    def test_a_visitor_is_offered_an_account_twice_and_a_student_is_not(self):
        url = reverse("free_tools:how_it_works")
        # The hero button and the closing offer; the header and menu add their own buttons.
        response = self.client.get(url)
        self.assertContains(response, 'data-cta="hero"', count=1)
        self.assertContains(response, "Already have one? Log in", count=1)
        member = MemberClient()
        self.assertNotContains(member.get(url), "Create free account")
