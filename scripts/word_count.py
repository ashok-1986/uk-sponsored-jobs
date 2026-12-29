"""Visible words in the sections the sketch work changes. Run: uv run scripts/word_count.py

Uses a throwaway test database and fixed match-run figures, so before and after are comparable.
"""

import os
import sys
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.template.loader import render_to_string  # noqa: E402
from django.test import Client, override_settings  # noqa: E402
from django.test.utils import get_runner, setup_test_environment  # noqa: E402
from django.conf import settings  # noqa: E402
from django.utils import timezone  # noqa: E402

VOID = {"area", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class Words(HTMLParser):
    """Counts words inside elements whose attributes satisfy `wanted`, skipping hidden ones."""

    def __init__(self, wanted):
        super().__init__()
        self.wanted, self.stack, self.count = wanted, [], 0

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            return
        a = dict(attrs)
        inside, hidden = self.stack[-1][1:] if self.stack else (False, False)
        hidden = hidden or tag in {"script", "style", "svg"} or "visually-hidden" in (a.get("class") or "")
        self.stack.append((tag, inside or self.wanted(tag, a), hidden))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if self.stack and self.stack[-1][1] and not self.stack[-1][2]:
            self.count += sum(any(c.isalnum() for c in w) for w in data.split())


def count(html, wanted):
    parser = Words(wanted)
    parser.feed(html)
    return parser.count


def by_id(value):
    return lambda tag, a: a.get("id") == value or a.get("aria-labelledby") == value


def by_class(value):
    return lambda tag, a: value in (a.get("class") or "").split()


def main():
    setup_test_environment()
    runner = get_runner(settings)(verbosity=0, interactive=False)
    databases = runner.setup_databases()
    try:
        from accounts.models import Profile, User

        day = timezone.now().date()
        facts = {
            "register_published_on_label": str(day), "register_published_on_long": "1 December 2026",
            "register_source_url": "https://www.gov.uk/", "register_rows_label": "142,600",
            "unique_entries_label": "125,000", "snapshot_date_label": str(day), "live_companies_label": "5,400,000",
            "exact_rows_label": "100,000", "fuzzy_rows_label": "20,000", "unmatched_rows": 22600,
            "ran_on_label": str(day),
        }
        for key in ("clean", "questionable", "unmatched"):
            facts[f"{key}_entries"], facts[f"{key}_percent"] = 1000, 33.3
        user = User.objects.create_user("count@example.test", "count-only-password-1")
        user.email_verified_at = timezone.now()
        user.save()
        Profile.objects.create(user=user, mode=Profile.Mode.choices[0][0])

        anon, member = Client(), Client()
        member.force_login(user)

        def page(client, url, status=200):
            response = client.get(url, secure=True)
            assert response.status_code == status, f"{url}: {response.status_code}"
            return response.content.decode()

        with mock.patch("config.views.index_facts", return_value=facts):
            home = page(anon, "/")
        with override_settings(INVITE_CODE=""):
            register = page(anon, "/register/")
        roles = page(member, "/jobs/discover/")
        shortlist = page(member, "/jobs/shortlist/")
        cv = page(member, "/jobs/cv-pack/")
        search = page(member, "/jobs/?q=zzzzzzzz")
        missing = page(anon, "/no-such-page/", status=404)
        error = render_to_string("500.html")

        rows = [
            ("Homepage: What you can do here", count(home, by_id("pillars-title"))),
            ("Homepage: The stakes", count(home, by_id("stakes"))),
            ("Homepage: What you can check", count(home, by_id("check"))),
            ("Homepage: How the match works", count(home, by_id("method"))),
            ("Homepage: Dated evidence", count(home, by_id("proof"))),
            ("Sign-up: whole form panel", count(register, by_class("panel"))),
            ("Role discovery: start state", count(roles, lambda t, a: t == "section" and "hero-screen" not in (a.get("class") or ""))),
            ("Shortlist: no roles chosen", count(shortlist, by_class("chapter--closing"))),
            ("CV pack: hero", count(cv, by_class("hero"))),
            ("Sponsor search: empty result", count(search, by_class("result-item--empty"))),
            ("404: hero", count(missing, by_class("hero"))),
            ("500: hero", count(error, by_class("hero"))),
        ]
        for label, words in rows:
            print(f"| {label} | {words} |")
    finally:
        runner.teardown_databases(databases)


if __name__ == "__main__":
    main()
