"""Prompt 2, PR 3: the work-style quiz, behind QUIZ_ENABLED, for signed-in students only."""
from unittest import mock

from django.conf import settings
from django.contrib.sessions.models import Session
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from accounts.models import Profile, User
from quiz import scoring
from quiz.items import items
from reference.test_role_status import Loaded, review

START = reverse("quiz:start")
RESULT = reverse("quiz:result")
LINK = "Not sure which role? Take the 4 minute quiz."
HONESTY = "This shows what kind of work you may enjoy. It does not test your ability and it does not decide"


def question(number):
    return reverse("quiz:question", args=[number])


class ScoringTests(SimpleTestCase):
    def test_there_are_24_own_written_items_four_per_type(self):
        self.assertEqual(len(items()), 24)
        self.assertEqual({item["source"] for item in items()}, {"own-v1"})
        self.assertFalse([item for item in items() if item["source"].startswith("onet")])
        for letter in "RIASEC":
            self.assertEqual(sum(item["type"] == letter for item in items()), 4)

    def test_scores_and_the_fixed_tie_order(self):
        scores = scoring.type_scores({"C1": 2, "C2": 2, "I1": 1}, items())
        self.assertEqual(scores, {"R": 0, "I": 1, "A": 0, "S": 0, "E": 0, "C": 4})
        self.assertEqual(scoring.top_types(scores), ["C", "I", "R"])
        self.assertEqual(scoring.top_types(dict.fromkeys("RIASEC", 4)), ["R", "I", "A"])

    def test_too_few_or_identical_answers_give_no_result(self):
        self.assertFalse(scoring.enough({str(n): n % 3 for n in range(11)}))
        self.assertFalse(scoring.enough({str(n): 2 for n in range(24)}))
        self.assertTrue(scoring.enough({str(n): n % 3 for n in range(12)}))

    def test_roles_rank_by_weighted_score_then_slug(self):
        scores = {"R": 0, "I": 0, "A": 0, "S": 0, "E": 8, "C": 8}
        roles = [{"slug": s, "interest_weights": w} for s, w in [("b", {"C": 3}), ("a", {"E": 3}), ("z", {"C": 3, "E": 2})]]
        self.assertEqual([r["slug"] for r in scoring.top_roles(scores, roles)], ["z", "a", "b"])

    def test_the_fit_labels_share_one_scale_so_they_follow_the_order(self):
        self.assertEqual(scoring.fit({"C": 0}, {"C": 3}), "No close match")
        for total, label in [(48, "Strong fit"), (36, "Strong fit"), (35, "Good fit"), (24, "Good fit"), (23, "Possible fit")]:
            self.assertEqual(scoring.fit({"C": total}, {"C": 1}), label)


@override_settings(QUIZ_ENABLED=True)
class QuizTests(Loaded):
    def take(self, *liked):
        """Answer all 24: "like" for the liked types, "dislike" for the rest."""
        for number, item in enumerate(items(), start=1):
            response = self.client.post(question(number), {"answer": "2" if item["type"] in liked else "0"})
        return response

    def profile(self):
        return Profile.objects.get(user__email="member@example.test")

    def result(self, *liked):
        self.take(*liked)
        return self.client.get(RESULT)

    def test_a_question_screen(self):
        response = self.client.get(question(7))
        self.assertContains(response, "Question 7 of 24")
        self.assertContains(response, "Would you enjoy: ")
        self.assertContains(response, f'href="{question(6)}"')
        self.assertContains(response, f'href="{reverse("jobs:role_discover")}"')
        self.assertContains(response, 'type="submit" name="answer"', count=3)  # keyboard: three real buttons
        self.assertNotContains(response, "images/sketches")
        self.assertNotContains(response, "Your answer")

    def test_an_onet_item_would_carry_a_credit_line(self):
        self.assertNotContains(self.client.get(question(1)), "O*NET")
        borrowed = ({**items()[0], "source": "onet-test"},)
        with mock.patch("quiz.views.items", return_value=borrowed):
            self.assertContains(self.client.get(question(1)), "This question comes from O*NET.")

    def test_skip_is_on_every_screen(self):
        for url in [START, *(question(n) for n in range(1, 25))]:
            self.assertContains(self.client.get(url), "Skip, I know my role")

    def test_back_shows_the_answer_already_given(self):
        self.client.post(question(1), {"answer": "1"})
        self.assertContains(self.client.get(question(1)), "Your answer", count=1)

    def test_bad_answers_and_numbers_are_refused(self):
        self.assertEqual(self.client.post(question(1), {"answer": "9"}).status_code, 400)
        self.assertEqual(self.client.post(question(1)).status_code, 400)
        self.assertEqual(self.client.get(question(25)).status_code, 404)
        self.assertEqual(self.client.get(question(0)).status_code, 404)

    def test_only_six_scores_are_kept(self):
        self.assertRedirects(self.take("C", "E"), RESULT)
        profile = self.profile()
        self.assertEqual(profile.interest_scores, {"R": 0, "I": 0, "A": 0, "S": 0, "E": 8, "C": 8})
        self.assertIsNotNone(profile.interest_taken_at)
        for session in Session.objects.all():
            self.assertNotIn("quiz_answers", session.get_decoded())

    def test_the_same_answers_give_the_same_roles(self):
        first = [card["role"].slug for card in self.result("S", "E", "C").context["cards"]]
        second = [card["role"].slug for card in self.result("S", "E", "C").context["cards"]]
        self.assertEqual(first, second)
        self.assertEqual(first, ["customer-service-executive", "hr-assistant", "finance-assistant"])  # tied pairs

    def test_a_role_is_never_said_to_use_an_interest_it_does_not(self):
        response = self.result("A")
        for card in response.context["cards"]:
            self.assertEqual(card["fit"], "No close match")
            self.assertIn("which is not your strongest interest", card["why"])
        self.assertNotContains(response, "This role uses")

    def test_a_saved_result_can_be_deleted_with_the_flag_off(self):
        self.take("C")
        with self.settings(QUIZ_ENABLED=False):
            self.assertContains(self.client.get(reverse("account")), "Delete my quiz result")
            self.assertRedirects(self.client.post(reverse("quiz:delete")), reverse("account"))
            self.assertNotContains(self.client.get(reverse("account")), reverse("quiz:delete"))
        self.assertIsNone(self.profile().interest_scores)

    def test_draft_roles_say_not_checked_and_show_no_employers(self):
        response = self.result("C", "I")
        self.assertContains(response, "Not checked", count=3)
        self.assertContains(response, HONESTY)
        self.assertNotContains(response, "See employers")
        self.assertNotContains(response, reverse("jobs:shortlist"))
        self.assertNotContains(response, "Closest sponsorable roles")
        self.assertContains(response, f'class="pill pill--secondary" href="{reverse("jobs:employer_check")}"', count=3)

    def test_a_reviewed_sponsorable_role_links_to_its_employers(self):
        review("data-analyst")
        response = self.result("I", "C")
        self.assertContains(response, "See employers for this role", count=1)
        self.assertContains(response, f'href="{reverse("jobs:shortlist")}?role_code=3544"')
        self.assertNotContains(response, "Closest sponsorable roles")

    def test_the_closest_row_shows_only_reviewed_sponsorable_roles(self):
        review("business-analyst", "administrator")  # administrator cannot be sponsored
        response = self.result("S", "E", "C")
        self.assertContains(response, "Closest sponsorable roles")
        self.assertEqual([card["role"].slug for card in response.context["closest"]], ["business-analyst"])

    def test_the_part_time_door(self):
        review("data-analyst", "business-analyst")
        Profile.objects.create(user=User.objects.get_or_create(email="member@example.test")[0], mode="part_time")
        response = self.result("I", "C")
        self.assertNotContains(response, "See employers")
        self.assertNotContains(response, "Closest sponsorable roles")
        url = f'{reverse("jobs:part_time")}?role=data-analyst'
        self.assertContains(response, f'href="{url}"')
        page = self.client.get(url)
        self.assertContains(page, "reporting assistant")
        self.assertContains(page, 'name="role" value="data-analyst"')
        self.assertNotContains(page, "Software developer")

    def test_identical_answers_give_no_result_and_save_nothing(self):
        response = self.take()
        self.assertContains(response, "We cannot suggest roles from these answers")
        self.assertFalse(Profile.objects.filter(interest_scores__isnull=False).exists())
        self.assertRedirects(self.client.get(RESULT), START)

    def test_the_numerology_link_shows_only_when_switched_on(self):
        self.take("C")
        self.assertNotContains(self.client.get(RESULT), "life path number")
        with self.settings(NUMEROLOGY_ENABLED=True):
            self.assertContains(self.client.get(RESULT), reverse("numerology"))

    def test_delete_clears_both_fields(self):
        self.take("C")
        self.assertEqual(self.client.get(reverse("quiz:delete")).status_code, 405)
        self.assertRedirects(self.client.post(reverse("quiz:delete")), START)
        profile = self.profile()
        self.assertEqual((profile.interest_scores, profile.interest_taken_at), (None, None))

    def test_another_students_result_is_unreachable(self):
        self.take("C")
        self.client.force_login(User.objects.create(email="other@example.test"))
        self.assertRedirects(self.client.get(RESULT), START)

    def test_the_quiz_removes_no_role_from_discovery(self):
        url = reverse("jobs:role_discover") + "?degree=Economics"
        before = self.client.get(url).context["role_families"]
        self.assertTrue(before)
        self.take("A")
        self.assertEqual(self.client.get(url).context["role_families"], before)

    def test_home_links_to_the_quiz_for_signed_in_students_only(self):
        self.assertContains(self.client.get(reverse("home")), LINK)
        self.client.logout()
        self.assertNotContains(self.client.get(reverse("home")), LINK)

    def test_a_guest_is_asked_to_log_in(self):
        self.client.logout()
        for url in [START, question(1), RESULT]:
            self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}", fetch_redirect_response=False)

    @override_settings(QUIZ_ENABLED=False)
    def test_with_the_flag_off_there_is_no_quiz(self):
        for response in [self.client.get(START), self.client.get(question(1)), self.client.get(RESULT)]:
            self.assertEqual(response.status_code, 404)
        self.assertNotContains(self.client.get(reverse("home")), START)


class CopyTests(SimpleTestCase):
    def test_the_privacy_page_names_what_the_quiz_keeps(self):
        response = self.client.get(reverse("legal:privacy"))
        self.assertContains(response, "interest_scores")
        self.assertContains(response, "interest_taken_at")

    def test_no_banned_words(self):
        banned = ["psycho" + "metric", "personality " + "test", "apti" + "tude", "scientifically " + "proven"]
        base = settings.BASE_DIR
        files = [
            *base.glob("templates/**/*.html"), *base.glob("quiz/**/*.py"), *base.glob("data/quiz/*"),
            base / "content" / "legal_copy.toml",
        ]
        self.assertGreater(len(files), 20)
        for path in files:
            text = path.read_text(encoding="utf-8").lower()
            self.assertFalse([word for word in banned if word in text], path)
