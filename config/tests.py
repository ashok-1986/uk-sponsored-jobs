import importlib
import os
import re
import struct
import sys
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.template.loader import get_template
from django.test import Client, SimpleTestCase, TestCase
from django.urls import get_resolver, reverse
from config.member_client import MemberClient
from sponsors.models import CHCompany, CompaniesHouseMatch, Sponsor, SponsorIngest


def routes(patterns, prefix=""):
    for p in patterns:
        if hasattr(p, "url_patterns"):
            yield from routes(p.url_patterns, prefix + (f"{p.namespace}:" if p.namespace else ""))
        else:
            yield prefix + (p.name or str(p.pattern)), p.callback


class DenyByDefaultTests(SimpleTestCase):
    # Every page not listed here must require login. Adding a public page means adding it here, on purpose.
    PUBLIC = {
        "home", "health",
        "register", "login", "check_email", "verify_email",
        "password_reset", "password_reset_done", "password_reset_confirm", "password_reset_complete",
        "free_tools:how_it_works", "free_tools:cv_check", "pricing", "numerology", "legal:privacy", "legal:terms",
        "billing:sumup_webhook",  # SumUp calls it with no session
        "unsubscribe",  # the signed link in an alert email must work signed out
        "admin:login",  # never reached: config.urls answers that address first (reference.test_role_status)
    }

    def test_login_is_required_unless_a_view_opts_out(self):
        self.assertIn("django.contrib.auth.middleware.LoginRequiredMiddleware", settings.MIDDLEWARE)
        public = {name for name, view in routes(get_resolver().url_patterns) if getattr(view, "login_required", True) is False}
        self.assertEqual(public, self.PUBLIC)


class PlatformTests(TestCase):
    client_class = MemberClient

    def test_health_is_public_and_ok(self):
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_security_headers_on_every_response(self):
        for url in ("/", "/api/health/", "/does-not-exist/"):
            with self.subTest(url=url):
                response = self.client.get(url)
                csp = response["Content-Security-Policy"]
                self.assertIn("default-src 'none'", csp)
                self.assertIn("frame-ancestors 'none'", csp)
                self.assertIn("base-uri 'none'", csp)
                self.assertNotIn("unsafe", csp)
                self.assertIn("script-src 'self'", csp)
                self.assertEqual(response["X-Frame-Options"], "DENY")
                self.assertEqual(response["X-Content-Type-Options"], "nosniff")
                self.assertEqual(response["Referrer-Policy"], "same-origin")
                self.assertEqual(response["Cross-Origin-Opener-Policy"], "same-origin")
                self.assertIn("camera=()", response["Permissions-Policy"])

    def test_fonts_are_our_own_files_and_the_csp_names_no_google_host(self):
        response = self.client.get("/")
        csp = response["Content-Security-Policy"]
        self.assertNotIn("fonts.googleapis.com", csp)
        self.assertNotIn("fonts.gstatic.com", csp)
        self.assertRegex(csp, r"style-src 'self'(;|$)")
        self.assertRegex(csp, r"font-src 'self'(;|$)")
        self.assertNotContains(response, "fonts.g")
        css_dir = Path(settings.BASE_DIR, "static", "css")
        tokens = (css_dir / "tokens.css").read_text(encoding="utf-8")
        for family in ("Instrument Serif", "Plus Jakarta Sans"):
            self.assertRegex(tokens, rf"@font-face\s*{{\s*font-family:\s*\"{family}\"")
        files = re.findall(r"url\(\"?([^)\"]+\.woff2)\"?\)", tokens)
        self.assertEqual(len(files), 2)
        for name in files:
            self.assertTrue((css_dir / name).is_file(), name)

    def test_templates_need_nothing_the_csp_blocks(self):
        for path in Path(settings.BASE_DIR, "templates").rglob("*.html"):
            text = path.read_text(encoding="utf-8")
            with self.subTest(template=path.name):
                for tag in re.findall(r"<script\b[^>]*>", text):
                    self.assertIn("src=", tag)  # external files only
                self.assertNotRegex(text, r"\son[a-z]+=")  # no inline event handlers
                self.assertNotRegex(text, r"\sstyle=")  # no inline styles

    def test_menu_works_without_javascript(self):
        response = self.client.get("/")
        self.assertContains(response, 'popovertarget="account-sheet"')  # native popover opens it
        self.assertContains(response, 'id="account-sheet"')
        self.assertContains(response, 'type="module"')

    def test_nav_labels_say_what_each_page_is(self):
        response = self.client.get("/")
        self.assertContains(response, f'<a class="masthead-link" data-icon="roles" href="{reverse("jobs:role_discover")}">Your roles</a>')
        self.assertContains(response, f'<a class="masthead-link" data-icon="building" href="{reverse("jobs:search")}">Sponsors</a>')
        self.assertNotContains(response, ">Guides</a>")
        self.assertNotContains(response, ">Jobs</a>")  # the register lists licences, not jobs

    def test_log_in_sits_beside_create_account(self):
        self.client.logout()
        header = self.client.get("/").content.decode().split("</header>")[0]
        action = header.split('class="masthead-action"')[1]
        self.assertIn(f'href="{reverse("login")}"', action)
        self.assertLess(action.index(reverse("login")), action.index(reverse("register")))
        self.assertEqual(header.count(f'href="{reverse("login")}"'), 1)

    def test_pages_dropped_from_the_nav_are_still_linked(self):
        self.assertContains(self.client.get(reverse("jobs:company_index")), "No company pages yet.")
        ingest = SponsorIngest.objects.create(source_url="https://example.test/r.csv", sha256="0" * 64, status="active")
        sponsor = Sponsor.objects.create(ingest=ingest, organisation_name="Example Ltd", normalised_name="EXAMPLE")
        CompaniesHouseMatch.objects.create(sponsor=sponsor, company_number="00000001", match_score=100, match_method="exact", band="clean")
        CHCompany.objects.create(company_number="00000001", name="Example Ltd", normalised_name="EXAMPLE", snapshot_date="2026-01-01")
        self.assertContains(self.client.get(reverse("jobs:role_discover")), f'href="{reverse("disciplines:index")}"')

    def test_nothing_links_to_the_companies_list_but_it_still_opens(self):
        ingest = SponsorIngest.objects.create(source_url="https://example.test/r.csv", sha256="0" * 64, status="active")
        sponsor = Sponsor.objects.create(ingest=ingest, organisation_name="Example Ltd", normalised_name="EXAMPLE")
        CompaniesHouseMatch.objects.create(sponsor=sponsor, company_number="00000001", match_score=100, match_method="exact", band="clean")
        CHCompany.objects.create(company_number="00000001", name="Example Ltd", normalised_name="EXAMPLE", snapshot_date="2026-01-01")
        link = f'href="{reverse("jobs:company_index")}"'
        for url in (
            "/", reverse("jobs:search"), reverse("jobs:company_detail", args=["00000001"]),
            reverse("jobs:company_detail", args=["99999999"]),
        ):
            with self.subTest(url=url):
                self.assertNotContains(self.client.get(url), link)
        self.assertContains(self.client.get(reverse("jobs:company_index")), "Example Ltd")

    def test_current_page_is_marked_on_namespaced_routes(self):
        response = self.client.get(reverse("jobs:search"))
        self.assertContains(response, f'href="{reverse("jobs:search")}" aria-current="page"')

    def test_old_occupation_pages_redirect_to_disciplines(self):
        self.assertRedirects(self.client.get(reverse("free_tools:occupation_index")), reverse("disciplines:index"), status_code=301)
        self.assertRedirects(
            self.client.get(reverse("free_tools:occupation_detail", args=["2134"])),
            reverse("disciplines:occupation_detail", args=["2134"]), status_code=301, fetch_redirect_response=False,
        )

    def test_disciplines_do_not_claim_the_register_lists_occupations(self):
        response = self.client.get(reverse("disciplines:index"))
        self.assertContains(response, "not an official list")
        self.assertNotContains(response, "on the sponsor register")  # the register has no occupation codes

    def test_home_has_no_giant_wordmark_and_no_placeholder_office(self):
        response = self.client.get("/")
        self.assertNotContains(response, "data-tech-text")  # the name lives in the top bar; the hero starts the page
        self.assertContains(response, 'alt="Bridgenauts"', count=2)  # the logo, in the header and the footer
        self.assertNotContains(response, "hero-office")

    def test_footer_links_the_free_tools(self):
        footer = self.client.get("/").content.decode().split('class="footer-links"', 1)[1]
        for name in ("free_tools:how_it_works", "free_tools:visa_runway"):
            self.assertIn(f'href="{reverse(name)}"', footer, name)

    def test_phone_menu_carries_the_section_links(self):
        sheet = self.client.get("/").content.decode().split('id="account-sheet"', 1)[1].split("</nav>", 1)[0]
        for name in ("jobs:role_discover", "jobs:search"):
            self.assertIn(f'href="{reverse(name)}"', sheet, name)


class PageBasicsTests(TestCase):
    client_class = MemberClient

    PAGES = [
        "/", "/jobs/", "/jobs/discover/", "/jobs/shortlist/", "/jobs/companies/", "/disciplines/",
        "/how-it-works/", "/legal/privacy/", "/legal/terms/", "/tools/visa-runway/",
        "/login/", "/register/",
    ]

    def test_every_public_page_has_its_own_title_and_one_h1(self):
        titles = {}
        for url in self.PAGES:
            client = Client() if url in ("/login/", "/register/") else self.client
            html = client.get(url, follow=True).content.decode()
            title = re.search(r"<title>(.*?)</title>", html, re.S).group(1).strip()
            titles.setdefault(title, []).append(url)
            self.assertEqual(len(re.findall(r"<h1[\s>]", html)), 1, url)
        clashes = {t: u for t, u in titles.items() if len(u) > 1}
        self.assertEqual(clashes, {})

    def test_every_page_has_social_meta_tags_with_absolute_urls(self):
        url = reverse("jobs:part_time")
        html = self.client.get(url).content.decode()
        title = "Part-time roles while you study · Bridgenauts"
        self.assertIn(f"<title>{title}</title>", html)
        self.assertIn(f'<meta property="og:title" content="{title}">', html)
        self.assertIn(f'<meta property="og:url" content="http://testserver{url}">', html)
        for name in ("og:image", "twitter:image"):
            self.assertIn(f'{name}" content="http://testserver/static/images/social-preview.png">', html)
        for name in ('name="description"', 'property="og:description"', 'property="og:type"', 'name="twitter:card"'):
            self.assertIn(name, html)

    def test_the_preview_image_is_1200_by_630(self):
        header = (Path(settings.BASE_DIR) / "static/images/social-preview.png").read_bytes()[:24]
        self.assertEqual(struct.unpack(">II", header[16:24]), (1200, 630))

    def test_the_500_page_renders_without_a_request(self):
        self.assertIn("<title>Bridgenauts</title>", get_template("500.html").render())

    def test_buttons_and_labels_are_15_2px(self):
        tokens = (Path(settings.BASE_DIR) / "static/css/tokens.css").read_text(encoding="utf8")
        for name in ("action", "eyebrow", "utility", "proof-date"):
            with self.subTest(name=name):
                self.assertRegex(tokens, rf"--type-{name}: 400 0\.95rem/")

    def test_headings_are_not_left_at_the_browser_bold(self):
        css = (Path(settings.BASE_DIR) / "static/css/components.css").read_text(encoding="utf8")
        self.assertRegex(css, r"h1, h2, h3, h4, h5, h6 \{ font-weight: 400; \}")


class DatabaseUrlTests(SimpleTestCase):
    """PRD 2.1: the web process uses Neon's pooled URL, worker commands use the direct one."""

    POOLED = "postgresql://u:p%40ss@ep-x-pooler.example.neon.tech/db?sslmode=require"
    DIRECT = "postgresql://u:p%40ss@ep-x.example.neon.tech/db?sslmode=require"

    def tearDown(self):
        importlib.reload(importlib.import_module("config.settings"))  # back to the real environment

    def database_for(self, argv):
        env = {"DATABASE_URL": self.POOLED, "DIRECT_DATABASE_URL": self.DIRECT}
        with mock.patch.dict(os.environ, env), mock.patch.object(sys, "argv", argv):
            module = importlib.reload(importlib.import_module("config.settings"))
        return module.DATABASES["default"]

    def test_web_process_uses_the_pooled_url(self):
        db = self.database_for(["gunicorn"])
        self.assertEqual(db["HOST"], "ep-x-pooler.example.neon.tech")
        self.assertEqual(db["PASSWORD"], "p@ss")
        self.assertEqual(db["OPTIONS"]["sslmode"], "require")
        self.assertTrue(db["DISABLE_SERVER_SIDE_CURSORS"])

    def test_workers_use_the_direct_url(self):
        for command in ("migrate", "ingest_register", "match_companies_house", "load_soc", "load_roles"):
            self.assertEqual(self.database_for(["manage.py", command])["HOST"], "ep-x.example.neon.tech", command)


class EmailBackendTests(SimpleTestCase):
    """Render's free plan blocks SMTP ports, so prod sends through Resend's HTTPS API."""

    PROD_ENV = {
        "APP_ENV": "prod", "SECRET_KEY": "x" * 50, "ALLOWED_HOSTS": "portal.invalid",
        "DB_NAME": "p", "DB_USER": "p", "DB_PASSWORD": "p", "DB_HOST": "p", "DB_PORT": "5432",
        "DEFAULT_FROM_EMAIL": "no-reply@portal.invalid", "SUMUP_API_KEY": "p", "SUMUP_MERCHANT_CODE": "p",
        "INVITE_CODE": "p", "DATABASE_URL": "", "DIRECT_DATABASE_URL": "", "DEBUG": "0",  # a developer's .env may set DEBUG=1
    }

    def tearDown(self):
        importlib.reload(importlib.import_module("config.settings"))  # back to the real environment

    def prod_settings(self, **extra):
        with mock.patch.dict(os.environ, {**self.PROD_ENV, **extra}):
            return importlib.reload(importlib.import_module("config.settings"))

    def test_prod_sends_through_resend_with_the_key_from_the_environment(self):
        module = self.prod_settings(RESEND_API_KEY="re_test_dummy")
        self.assertEqual(module.EMAIL_BACKEND, "anymail.backends.resend.EmailBackend")
        self.assertEqual(module.ANYMAIL["RESEND_API_KEY"], "re_test_dummy")
        self.assertFalse(hasattr(module, "EMAIL_HOST"))

    def test_prod_refuses_to_start_without_the_key(self):
        with mock.patch.dict(os.environ, self.PROD_ENV), self.assertRaisesMessage(ImproperlyConfigured, "RESEND_API_KEY"):
            os.environ.pop("RESEND_API_KEY", None)
            importlib.reload(importlib.import_module("config.settings"))

    def test_prod_starts_with_the_invite_gate_off(self):
        env = {**self.PROD_ENV, "RESEND_API_KEY": "re_test_dummy"}
        for value in ("", "  ", None):
            with self.subTest(value=value), mock.patch.dict(os.environ, env):
                if value is None:
                    os.environ.pop("INVITE_CODE")
                else:
                    os.environ["INVITE_CODE"] = value
                self.assertEqual(importlib.reload(importlib.import_module("config.settings")).INVITE_CODE, "")

    def test_prod_refuses_an_empty_key_or_sender(self):
        for name in ("RESEND_API_KEY", "DEFAULT_FROM_EMAIL"):
            with self.subTest(name=name), self.assertRaisesMessage(ImproperlyConfigured, name):
                self.prod_settings(**{"RESEND_API_KEY": "re_test_dummy", name: ""})


class RequestSizeTests(SimpleTestCase):
    """Django has no cap on upload size, and the CSRF check parses the body before login is checked."""

    def post(self, length):
        return self.client.post(reverse("jobs:cv_pack"), {}, CONTENT_LENGTH=str(length))

    def test_a_body_over_the_cap_is_refused_before_anything_parses_it(self):
        response = self.post(settings.MAX_REQUEST_BYTES + 1)
        self.assertEqual(response.status_code, 413)

    def test_the_refusal_still_carries_the_security_headers(self):
        response = self.post(settings.MAX_REQUEST_BYTES + 1)
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertIn("default-src", response["Content-Security-Policy"])
        self.assertIn("camera=()", response["Permissions-Policy"])

    def test_a_body_at_the_cap_still_reaches_the_app(self):
        response = self.post(settings.MAX_REQUEST_BYTES)
        self.assertEqual(response.status_code, 302)  # on to the login page, not refused


class NoPopoverTests(SimpleTestCase):
    def test_the_menu_sheet_is_hidden_where_popovers_do_not_exist(self):
        css = (settings.BASE_DIR / "static/css/components.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"@supports not selector\(:popover-open\)\s*\{\s*\.sheet, \.sheet-scrim \{ display: none; \}")


class FontDisclosureTests(TestCase):
    def test_the_privacy_notice_no_longer_names_google_fonts(self):
        response = self.client.get(reverse("legal:privacy"))
        self.assertNotContains(response, "Google Fonts")
        self.assertNotContains(response, "fonts.g")
        self.assertContains(response, "Our fonts are served from our own site")


class SketchTests(TestCase):
    client_class = MemberClient

    def test_each_page_shows_its_own_sketch_with_alt_text(self):
        html = self.client.get(reverse("jobs:part_time")).content.decode()
        for part, alt in (("back", ""), ("middle", "Sketch of [^\"]+"), ("front", "")):
            with self.subTest(layer=part):
                self.assertRegex(html, rf'src="/static/images/sketches/street-{part}-800\.webp"[^>]*\salt="{alt}"')
