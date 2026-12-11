from django.test import SimpleTestCase
from django.urls import reverse

from sponsors.companies_house import CLEAN_MIN, QUESTIONABLE_MIN


class StoryTests(SimpleTestCase):
    def test_index_lists_only_written_notes(self):
        response = self.client.get(reverse("stories:index"))
        self.assertContains(response, reverse("stories:detail", args=["how-the-names-were-matched"]))
        self.assertContains(response, reverse("free_tools:register_plain"))  # covered by the plain-English guide
        self.assertNotContains(response, "Why a licence is not a job offer")  # not written yet

    def test_the_section_is_called_guides_everywhere_a_reader_looks(self):
        index = self.client.get(reverse("stories:index"))
        self.assertContains(index, "<title>Guides · UK Sponsorship Portal</title>")
        detail = self.client.get(reverse("stories:detail", args=["how-the-names-were-matched"]))
        self.assertContains(detail, "Back to all guides")
        for response in (index, detail):
            for old in ("Stories", ">Notes<", "Read the note", "all notes", "What we have written"):
                self.assertNotContains(response, old)

    def test_index_has_no_card_that_links_back_to_itself(self):
        self.assertNotContains(self.client.get(reverse("stories:index")), "Every note we have written")

    def test_note_shows_its_own_body_and_no_placeholder(self):
        response = self.client.get(reverse("stories:detail", args=["how-the-names-were-matched"]))
        self.assertContains(response, f"scores {CLEAN_MIN} or more")  # the copy states the thresholds the code uses
        self.assertContains(response, f"from {QUESTIONABLE_MIN} to {CLEAN_MIN - 1}")
        self.assertNotContains(response, "would go")

    def test_unknown_or_unwritten_note_is_404(self):
        for slug in ("does-not-exist", "what-the-register-says", "why-a-licence-is-not-a-job-offer"):
            with self.subTest(slug=slug):
                self.assertEqual(self.client.get(reverse("stories:detail", args=[slug])).status_code, 404)
