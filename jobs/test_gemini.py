"""Gemini skill extraction: scrubbing, quota, structured output and failure handling.

Every test passes in a fake client. Nothing here touches the network or a real key.
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings

from jobs.gemini import GeminiError, GeminiQuotaError, extract_skills, scrub_cv_text

FAKE_CV = """Jane Fake
Date of birth: 01/02/1999
Nationality: Fakeland
Address: 12 Fake Street, Fake Town
Visa number: ZZ1234567
Share code: W12 345 678
Based near Fake Town MK9 1AB.
Skills: Python, SQL
"""


def fake_reply(skills, tokens=120):
    return {
        "candidates": [{"content": {"parts": [{"text": json.dumps({"skills": skills})}]}}],
        "usageMetadata": {"totalTokenCount": tokens},
    }


class FakeClient:
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.payloads = reply or fake_reply(["python", "sql"]), error, []

    def __call__(self, payload):
        self.payloads.append(payload)
        if self.error:
            raise self.error
        return self.reply


@override_settings(
    GEMINI_API_KEY="fake-key", GEMINI_MODEL="fake-model", GEMINI_THINKING_BUDGET=0,
    GEMINI_MAX_OUTPUT_TOKENS=500, GEMINI_USER_DAILY_CALLS=2, GEMINI_DAILY_CALL_CAP=3,
)
class GeminiTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("fake-one@example.invalid", "fake-pass-123456")

    def test_scrub_removes_personal_details_and_keeps_skills(self):
        clean = scrub_cv_text(FAKE_CV)
        for private in ("01/02/1999", "Fakeland", "Fake Street", "ZZ1234567", "W12 345 678", "MK9 1AB"):
            self.assertNotIn(private, clean)
        self.assertIn("Python, SQL", clean)

    def test_scrub_masks_email_and_phone_but_keeps_date_ranges(self):
        clean = scrub_cv_text(
            "Contact: fake.person@example.invalid, +44 7700 900123 or (01234) 567 890\n"
            "Fake Co, Analyst, 2019 - 2021\nSkills: Python"
        )
        for private in ("fake.person", "example.invalid", "7700 900123", "567 890"):
            self.assertNotIn(private, clean)
        self.assertIn("2019 - 2021", clean)
        self.assertIn("Skills: Python", clean)

    def test_two_date_ranges_on_separate_lines_are_not_one_phone_number(self):
        clean = scrub_cv_text("Fake Co, 2019 - 2021\n2022 - 2024\nSkills: Python")
        self.assertIn("2019 - 2021", clean)
        self.assertIn("2022 - 2024", clean)

    def test_month_and_year_date_ranges_with_slashes_are_kept(self):
        self.assertIn("01/2019 - 06/2021", scrub_cv_text("Fake Co, 01/2019 - 06/2021\nSkills: Python"))

    def test_a_phone_number_with_unicode_spaces_is_masked(self):
        for space in ("\u00a0", "\u202f"):
            with self.subTest(space=hex(ord(space))):
                clean = scrub_cv_text(f"Contact: +44{space}7700{space}900123\nSkills: Python")
                self.assertNotIn("900123", clean)
                self.assertIn("Skills: Python", clean)

    def test_a_phone_number_with_a_slash_is_masked(self):
        clean = scrub_cv_text("Phone: 07700/900123\nSkills: Python")
        self.assertNotIn("900123", clean)
        self.assertIn("Skills: Python", clean)

    def test_an_email_with_a_quoted_local_part_is_masked(self):
        clean = scrub_cv_text('Contact: "jane.smith"@example.invalid\nSkills: Python')
        self.assertNotIn("jane.smith", clean)
        self.assertNotIn("example.invalid", clean)
        self.assertIn("Skills: Python", clean)

    def test_a_quoted_local_part_with_a_space_or_an_at_sign_is_masked(self):
        for address in ('"jane smith"@example.invalid', '"jane@home"@example.invalid'):
            with self.subTest(address=address):
                clean = scrub_cv_text(f"Contact: {address}\nSkills: Python")
                self.assertNotIn("jane", clean)
                self.assertNotIn("example.invalid", clean)
                self.assertIn("Skills: Python", clean)

    def test_a_long_run_of_quotes_does_not_stall_the_email_scrub(self):
        started = time.monotonic()
        scrub_cv_text('"a' * 20000)
        self.assertLess(time.monotonic() - started, 1)

    def test_a_reply_with_null_usage_metadata_still_returns_the_skills(self):
        reply = fake_reply(["python"])
        reply["usageMetadata"] = None
        self.assertEqual(extract_skills(FAKE_CV, self.user, client=FakeClient(reply)), ["python"])

    def test_a_long_word_does_not_stall_the_email_scrub(self):
        started = time.monotonic()
        scrub_cv_text("a" * 40000)
        self.assertLess(time.monotonic() - started, 1)

    def test_calls_of_a_deleted_user_still_count_towards_the_overall_cap(self):
        gone = get_user_model().objects.create_user("fake-gone@example.invalid", "fake-pass-123456")
        other = get_user_model().objects.create_user("fake-other@example.invalid", "fake-pass-123456")
        extract_skills(FAKE_CV, gone, client=FakeClient())
        extract_skills(FAKE_CV, gone, client=FakeClient())
        gone.delete()
        extract_skills(FAKE_CV, self.user, client=FakeClient())
        with self.assertRaises(GeminiQuotaError):
            extract_skills(FAKE_CV, other, client=FakeClient())

    def test_request_is_scrubbed_structured_and_low_thinking(self):
        client = FakeClient()
        skills = extract_skills(FAKE_CV, self.user, client=client)
        self.assertEqual(skills, ["python", "sql"])
        sent = json.dumps(client.payloads[0])
        self.assertNotIn("1999", sent)
        self.assertNotIn("ZZ1234567", sent)
        self.assertNotIn("fake-key", sent)
        config = client.payloads[0]["generationConfig"]
        self.assertEqual(config["responseMimeType"], "application/json")
        self.assertEqual(config["responseSchema"]["required"], ["skills"])
        self.assertEqual(config["thinkingConfig"], {"thinkingBudget": 0})
        self.assertEqual(config["maxOutputTokens"], 500)

    def test_user_daily_quota_stops_the_third_call_before_the_client(self):
        client = FakeClient()
        extract_skills(FAKE_CV, self.user, client=client)
        extract_skills(FAKE_CV, self.user, client=client)
        with self.assertRaises(GeminiQuotaError):
            extract_skills(FAKE_CV, self.user, client=client)
        self.assertEqual(len(client.payloads), 2)

    def test_overall_daily_cap_applies_across_users(self):
        client = FakeClient()
        others = [get_user_model().objects.create_user(f"fake-{n}@example.invalid", "fake-pass-123456") for n in (2, 3)]
        extract_skills(FAKE_CV, self.user, client=client)
        extract_skills(FAKE_CV, others[0], client=client)
        extract_skills(FAKE_CV, others[1], client=client)
        with self.assertRaises(GeminiQuotaError):
            extract_skills(FAKE_CV, self.user, client=client)

    def test_failure_is_logged_and_raised_not_hidden(self):
        client = FakeClient(error=RuntimeError("boom"))
        with self.assertLogs("jobs.gemini", level="ERROR") as logs:
            with self.assertRaises(GeminiError):
                extract_skills(FAKE_CV, self.user, client=client)
        self.assertNotIn("Fake Street", "".join(logs.output))

    def test_reply_that_breaks_the_schema_is_an_error(self):
        for n, reply in enumerate(({"candidates": []}, fake_reply("python"), fake_reply([1, 2]))):
            user = get_user_model().objects.create_user(f"fake-bad-{n}@example.invalid", "fake-pass-123456")
            client = FakeClient(reply=reply)
            with self.assertRaises(GeminiError) as caught:
                extract_skills(FAKE_CV, user, client=client)
            self.assertNotIsInstance(caught.exception, GeminiQuotaError)
            self.assertEqual(len(client.payloads), 1)  # the reply was really checked, not refused by quota

    def test_a_failed_quota_lookup_is_logged_and_raised_as_gemini_error(self):
        client = FakeClient()
        with mock.patch("jobs.gemini._reserve_call", side_effect=RuntimeError("db down")):
            with self.assertLogs("jobs.gemini", level="ERROR"):
                with self.assertRaises(GeminiError) as caught:
                    extract_skills(FAKE_CV, self.user, client=client)
        self.assertNotIsInstance(caught.exception, GeminiQuotaError)
        self.assertEqual(client.payloads, [])

    def test_an_empty_thinking_budget_variable_means_the_default(self):
        code = "import django.conf as c; print(c.settings.GEMINI_THINKING_BUDGET)"
        env = {**os.environ, "DJANGO_SETTINGS_MODULE": "config.settings", "GEMINI_THINKING_BUDGET": ""}
        done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, cwd=settings.BASE_DIR)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "0"), done.stderr[-300:])

    def test_quota_refusal_stays_a_quota_error(self):
        with mock.patch("jobs.gemini._reserve_call", side_effect=GeminiQuotaError("limit")):
            with self.assertRaises(GeminiQuotaError):
                extract_skills(FAKE_CV, self.user, client=FakeClient())

    def test_missing_key_or_model_refuses_without_calling_out(self):
        client = FakeClient()
        for missing in ("GEMINI_API_KEY", "GEMINI_MODEL"):
            with override_settings(**{missing: ""}):
                with self.assertRaises(GeminiError):
                    extract_skills(FAKE_CV, self.user, client=client)
        self.assertEqual(client.payloads, [])

    def test_no_openai_import_or_dependency_is_left(self):
        root = Path(settings.BASE_DIR)
        found = [
            str(path) for path in root.glob("*/*.py")
            if re.search(r"^\s*(import|from)\s+openai\b", path.read_text(encoding="utf-8"), re.M)
        ]
        self.assertEqual(found, [])
        self.assertNotIn("openai", (root / "pyproject.toml").read_text(encoding="utf-8").lower())


@override_settings(
    GEMINI_API_KEY="fake-key", GEMINI_MODEL="fake-model", GEMINI_THINKING_BUDGET=0,
    GEMINI_MAX_OUTPUT_TOKENS=500, GEMINI_USER_DAILY_CALLS=5, GEMINI_DAILY_CALL_CAP=3,
)
class GeminiCapRaceTests(TransactionTestCase):
    def test_a_caller_inside_a_transaction_is_refused_before_anything_is_sent(self):
        user = get_user_model().objects.create_user("fake-nested@example.invalid", "fake-pass-123456")
        client = FakeClient()
        with self.assertLogs("jobs.gemini", level="ERROR"), transaction.atomic():
            with self.assertRaises(GeminiError):
                extract_skills(FAKE_CV, user, client=client)
        self.assertEqual(client.payloads, [])

    def test_simultaneous_users_cannot_pass_the_overall_cap(self):
        users = [get_user_model().objects.create_user(f"fake-race-{n}@example.invalid", "fake-pass-123456") for n in range(8)]
        gate, outcomes = threading.Barrier(len(users)), []

        def call(user):
            try:
                gate.wait()
                extract_skills(FAKE_CV, user, client=FakeClient())
                outcomes.append("ok")
            except GeminiQuotaError:
                outcomes.append("refused")
            finally:
                connection.close()

        threads = [threading.Thread(target=call, args=(user,)) for user in users]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(outcomes.count("ok"), 3)
        self.assertEqual(outcomes.count("refused"), 5)
