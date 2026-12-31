import ast
import re
from datetime import date
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.contrib.sessions.models import Session
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse

from config.member_client import MemberClient

from .calc import BLURBS, life_path

BORN = "1999-11-29"


class LifePathTests(TestCase):
    def test_digits_are_added_down_to_one_or_a_master_number(self):
        self.assertEqual(life_path(date(1999, 11, 29)), 5)   # 41
        self.assertEqual(life_path(date(1990, 1, 9)), 11)    # 29
        self.assertEqual(life_path(date(1998, 1, 3)), 4)     # 31
        self.assertEqual(life_path(date(1997, 9, 5)), 4)     # 40
        self.assertEqual(life_path(date(1979, 9, 4)), 3)     # 39, then 12
        self.assertEqual(life_path(date(1993, 9, 9)), 4)     # 40
        self.assertEqual(life_path(date(1999, 9, 3)), 4)     # 40
        self.assertEqual(life_path(date(1999, 9, 29)), 3)    # 48, then 12

    def test_every_number_has_two_sentences_with_no_career_words(self):
        self.assertEqual(set(BLURBS), {*range(1, 10), 11, 22, 33})
        banned = re.compile(
            r"\b(you should|visa|sponsor\w*|job\w*|career\w*|work\w*|employ\w*|salary|manager|leader|teacher|nurse|"
            r"engineer|analyst|artist|designer|writer|lawyer|doctor|accountant)\b", re.I)
        for number, text in BLURBS.items():
            self.assertEqual(text.count("."), 2, number)
            self.assertIsNone(banned.search(text), number)


class OffByDefaultTests(TestCase):
    def test_the_page_is_not_there(self):
        self.assertFalse(settings.NUMEROLOGY_ENABLED)
        self.assertEqual(self.client.get(reverse("numerology")).status_code, 404)
        self.assertEqual(self.client.post(reverse("numerology"), {"birth_date": BORN}).status_code, 404)


@override_settings(NUMEROLOGY_ENABLED=True)
class PageTests(TestCase):
    def post(self, client=None, born=BORN):
        return (client or self.client).post(reverse("numerology"), {"birth_date": born})

    def test_the_banner_is_on_the_page_and_the_result(self):
        for response in (self.client.get(reverse("numerology")), self.post()):
            self.assertContains(response, "Entertainment only. Not career advice.")
        self.assertContains(self.post(), ">5</h2>")

    def test_a_missing_future_or_broken_date_is_refused(self):
        for born in ("", "soon", "1899-12-31", "2999-01-01"):
            self.assertContains(self.post(born=born), "Enter your date of birth")

    def test_the_date_is_not_stored_logged_cached_or_sent_back(self):
        with self.assertNoLogs(level="DEBUG"):
            response = self.post()
        self.assertNotContains(response, BORN)
        self.assertNotIn(BORN, str(response.headers) + str(response.cookies))
        self.assertIn("no-store", response["Cache-Control"])
        self.assertFalse(response.wsgi_request.session.modified)
        self.assertFalse(Session.objects.exists())
        with connection.cursor() as cursor:
            for model in apps.get_models(include_auto_created=True):
                table = connection.ops.quote_name(model._meta.db_table)
                cursor.execute(f"SELECT COUNT(*) FROM {table} AS t WHERE t::text LIKE %s", [f"%{BORN}%"])
                self.assertEqual(cursor.fetchone()[0], 0, table)


class WallTests(TestCase):
    def imports(self, package):
        for path in Path(settings.BASE_DIR, package).rglob("*.py"):
            if path.name.startswith("test"):
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    yield from (alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    yield node.module.split(".")[0]

    def test_numerology_and_role_matching_never_import_each_other(self):
        self.assertFalse({"quiz", "reference", "jobs"} & set(self.imports("numerology")))
        for package in ("quiz", "reference", "jobs"):
            self.assertNotIn("numerology", set(self.imports(package)), package)
