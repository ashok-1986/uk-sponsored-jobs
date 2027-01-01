"""Entitlement lookup, the CV Pack gate and uploads, the vacancy page, and vacancy source wiring."""
import io
import zipfile
from datetime import date, timedelta
from unittest import mock

from asgiref.sync import async_to_sync
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from docx import Document

from accounts.models import Profile, User
from accounts.tests import make_user
from billing.models import Entitlement, Tier
from config.test_landing import BANNED_PHRASES
from jobs.cv_services import CVParser, SkillExtractor
from jobs.models import Vacancy
from jobs.part_time import ROLES, clean_town, nhs_url
from jobs.services import EntitlementService, RoleDiscoveryService
from jobs.vacancy_services import RSSSource, VacancyIngestionService
from reference.legal import legal_copy
from reference.models import LaunchRole, SocDegreeMap, SocOccupation, SocSicMap, SocSkillMap
from sponsors.models import CHCompany, CompaniesHouseMatch, Sponsor, SponsorIngest
from config.member_client import MemberClient


def tiny_pdf(text):
    """A one-page PDF showing `text`, built by hand so the test needs no PDF writer."""
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 144] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)


def docx_bytes(text):
    buffer = io.BytesIO()
    document = Document()
    document.add_paragraph(text)
    document.save(buffer)
    return buffer.getvalue()


class PartTimeLinkTests(SimpleTestCase):
    def test_links_follow_nhs_jobs_own_part_time_urls(self):
        self.assertEqual(
            nhs_url("HR assistant", "Milton Keynes"),
            "https://www.jobs.nhs.uk/candidate/search/results"
            "?keyword=hr+assistant&workingPattern=part-time&location=Milton+Keynes&distance=20",
        )
        self.assertEqual(
            nhs_url("Data analyst"),
            "https://www.jobs.nhs.uk/candidate/search/results?keyword=data+analyst&workingPattern=part-time",
        )

    def test_town_is_cleaned_before_it_reaches_a_link(self):
        self.assertEqual(clean_town("  Milton   Keynes "), "Milton Keynes")
        self.assertEqual(clean_town(" !! "), "")
        self.assertEqual(len(clean_town("a" * 100)), 60)

    def test_a_hostile_town_cannot_change_the_site_or_the_path(self):
        url = nhs_url("Administrator", "../evil.test/?x=1#")
        self.assertTrue(url.startswith("https://www.jobs.nhs.uk/candidate/search/results?"), url)
        self.assertIn("location=..%2Fevil.test%2F%3Fx%3D1%23", url)


class PartTimePageTests(TestCase):
    client_class = MemberClient

    def get(self, **params):
        return self.client.get(reverse("jobs:part_time"), params)

    def test_page_is_public_and_offers_every_role_on_nhs_jobs(self):
        response = self.get()
        self.assertEqual(response.status_code, 200)
        for role in ROLES:
            with self.subTest(role=role):
                self.assertContains(response, escape(nhs_url(role)))

    def test_town_is_carried_into_the_links(self):
        response = self.get(town="Milton Keynes")
        self.assertContains(response, escape(nhs_url("Administrator", "Milton Keynes")))
        self.assertContains(response, 'value="Milton Keynes"')

    def test_a_hostile_town_is_escaped(self):
        self.assertNotContains(self.get(town='"><script>alert(1)</script>'), "<script>alert")

    def test_states_the_student_hours_rule_and_the_disclaimer(self):
        response = self.get()
        self.assertContains(response, "up to 20 hours a week in term time")
        self.assertContains(response, legal_copy()["not_advice"])

    def test_never_promises_a_job_or_a_sponsorship(self):
        lowered = self.get().content.decode().lower()
        for phrase in BANNED_PHRASES:
            with self.subTest(phrase=phrase):
                self.assertNotIn(phrase, lowered)

    def test_shows_no_ranking_or_score(self):
        self.client.force_login(make_user(mode=Profile.Mode.PART_TIME))
        lowered = self.get().content.decode().lower()
        for word in ("match score", "ranked", "best match", "top match"):
            with self.subTest(word=word):
                self.assertNotIn(word, lowered.replace("we do not run", ""))

    def test_visitors_get_no_account_controls(self):
        self.assertNotContains(self.get(), reverse("switch_door"))

    def test_masthead_links_to_the_page_and_marks_it_current(self):
        self.assertContains(self.get(), f'href="{reverse("jobs:part_time")}" aria-current="page">Part-time</a>')


class CVParserTests(SimpleTestCase):
    def test_reads_pdf_docx_and_text(self):
        self.assertIn("Python developer", CVParser.parse(tiny_pdf("Python developer"), "cv.pdf"))
        self.assertIn("SQL analyst", CVParser.parse(docx_bytes("SQL analyst"), "cv.docx"))
        self.assertEqual(CVParser.parse(b"Excel modelling", "cv.txt"), "Excel modelling")

    def test_content_must_match_the_extension(self):
        for data, name in ((b"not a pdf", "cv.pdf"), (b"not a zip", "cv.docx"), (b"bin\x00ary", "cv.txt")):
            with self.assertRaises(ValueError, msg=name):
                CVParser.parse(data, name)

    def test_old_doc_format_is_refused(self):
        with self.assertRaises(ValueError):
            CVParser.parse(b"\xd0\xcf\x11\xe0", "cv.doc")

    def test_docx_that_unpacks_huge_is_refused(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("word/document.xml", b"\x00" * (CVParser.MAX_DOCX_UNPACKED + 1))
        with self.assertRaises(ValueError):
            CVParser.parse(buffer.getvalue(), "cv.docx")


class CvUploadTests(TestCase):
    def setUp(self):
        user = make_user()
        Entitlement.objects.create(user=user, tier=Tier.DIRECTION)
        self.client.force_login(user)

    def upload(self, data, name):
        return self.client.post(reverse("jobs:cv_pack"), {
            "cv_file": SimpleUploadedFile(name, data), "job_description": "We need Python and SQL.",
        })

    def test_a_readable_cv_gets_a_result(self):
        self.assertTemplateUsed(self.upload(tiny_pdf("Python and SQL"), "cv.pdf"), "jobs/cv_pack_result.html")

    def test_without_a_provider_key_the_cv_stays_on_the_keyword_logic(self):
        self.assertFalse(getattr(settings, "OPENAI_API_KEY", None))
        with mock.patch("jobs.cv_services.OpenAI") as provider, mock.patch("socket.socket.connect") as connect:
            response = self.upload(b"Python and SQL", "cv.txt")
        self.assertEqual(sorted(response.context["matched_skills"]), ["python", "sql"])
        with mock.patch("jobs.cv_services.OpenAI") as llm_provider:
            self.assertEqual(async_to_sync(SkillExtractor.extract_with_llm)("Python and SQL"), ["python", "sql"])
        for call in (provider, llm_provider, connect):
            call.assert_not_called()

    def test_oversized_file_is_refused(self):
        response = self.upload(b"a" * (5 * 1024 * 1024 + 1), "cv.txt")
        self.assertContains(response, "over 5 MB", status_code=400)

    def test_unreadable_file_is_refused_not_a_server_error(self):
        response = self.upload(b"MZ\x90\x00 not really a pdf", "cv.pdf")
        self.assertContains(response, "couldn&#x27;t read that file", status_code=400)


class SocDataTests(SimpleTestCase):
    """Every SOC code the app uses must be an official SOC 2020 code from data/soc/occupations.csv."""

    def test_mappings_and_part_time_list_use_known_codes(self):
        import csv
        from django.conf import settings
        from jobs.services import RoleDiscoveryService

        soc = settings.BASE_DIR / "data" / "soc"
        read = lambda name: list(csv.DictReader(open(soc / name, encoding="utf-8")))
        codes = {row["code"] for row in read("occupations.csv")}
        for name in ("degree_map.csv", "skill_map.csv"):
            self.assertEqual({row["soc_code"] for row in read(name)} - codes, set(), name)
        self.assertEqual(RoleDiscoveryService.PART_TIME_FRIENDLY_SOCS - codes, set())


class VacancySourceTests(SimpleTestCase):
    def test_add_rss_passes_the_feed_url(self):
        service = VacancyIngestionService()
        service.add_rss("https://jobs.example.test/feed.xml", "Example Ltd")
        source = service.sources[0]
        self.assertIsInstance(source, RSSSource)
        self.assertEqual(source.feed_url, "https://jobs.example.test/feed.xml")


class TierForTests(TestCase):
    def test_highest_active_tier_wins_and_expired_ones_do_not_count(self):
        user = make_user()
        self.assertEqual(EntitlementService.tier_for(user), Tier.FREE)
        Entitlement.objects.create(user=user, tier=Tier.ENTRY)
        Entitlement.objects.create(user=user, tier=Tier.CONVERSION, expires_at=timezone.now() - timedelta(days=1))
        self.assertEqual(EntitlementService.tier_for(user), Tier.ENTRY)
        Entitlement.objects.create(user=user, tier=Tier.DIRECTION)
        self.assertEqual(EntitlementService.tier_for(user), Tier.DIRECTION)

    def test_old_tier_keys_still_rank_and_unlock_like_their_successors(self):
        user = make_user()
        Entitlement.objects.create(user=user, tier=Tier.SCAN_CV_PACK)
        self.assertTrue(EntitlementService.can_access(EntitlementService.tier_for(user), "cv_pack"))
        Entitlement.objects.create(user=user, tier=Tier.ACCESS_90_DAY)
        self.assertEqual(EntitlementService.get_features(EntitlementService.tier_for(user))["rescans_days"], 90)


class RoleReasonTests(TestCase):
    def setUp(self):
        role = SocOccupation.objects.create(code="2431", title="Business analysts")
        for subject in ("Accounting", "Biology", "Chemistry", "Economics"):
            SocDegreeMap.objects.create(soc=role, degree_subject=subject, reason=f"{subject} reason")
        for skill in ("Excel", "Jira", "SQL", "Tableau"):
            SocSkillMap.objects.create(soc=role, skill=skill, reason=f"{skill} reason")

    def test_reasons_name_only_what_the_student_typed(self):
        family = RoleDiscoveryService().discover(degree="economics", skills="sql, tableau")[0]
        self.assertEqual(family.degree_reasons, [("Economics", "Economics reason")])
        self.assertEqual(sorted(family.skill_reasons), [("SQL", "SQL reason"), ("Tableau", "Tableau reason")])

    def test_a_blank_input_gives_no_reason_from_it(self):
        family = RoleDiscoveryService().discover(skills="excel")[0]
        self.assertEqual(family.degree_reasons, [])
        self.assertEqual(family.skill_reasons, [("Excel", "Excel reason")])


class CvPackGateTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)

    def test_free_user_is_told_it_is_not_on_sale_yet(self):
        # Only Entry is sold, and it does not include CV Pack, so no checkout is offered.
        response = self.client.get(reverse("jobs:cv_pack"))
        self.assertContains(response, "not available to buy yet")
        self.assertNotContains(response, "checkout")
        self.assertNotContains(response, 'name="cv_file"')

    def test_paid_user_gets_the_upload_form(self):
        Entitlement.objects.create(user=self.user, tier=Tier.DIRECTION)
        self.assertContains(self.client.get(reverse("jobs:cv_pack")), 'name="cv_file"')


def software_role():
    SocOccupation.objects.create(code="9991", title="Fake software role")
    SocSicMap.objects.create(soc_id="9991", sic_code="62090", reason="Fake reason for tests")
    reviewed_role("9991")


def reviewed_role(code):
    """Employers show only for a reviewed role. Outside tests, only the admin action marks one."""
    LaunchRole.objects.create(
        slug=f"fake-{code}", title="Fake role", main_soc_id=code,
        sponsor_status="sponsorable", review_status="reviewed",
    )


class ShortlistPageTests(TestCase):
    client_class = MemberClient

    def test_shortlist_with_results_renders(self):
        # It used to 500: each row posted to a save_role route that was never added.
        ingest = SponsorIngest.objects.create(source_url="https://example.test/register.csv", sha256="0" * 64, status="active")
        sponsor = Sponsor.objects.create(
            ingest=ingest, organisation_name="Example Analytics Ltd", normalised_name="EXAMPLE ANALYTICS",
            town="London", route="Skilled Worker", type_rating="Worker (A rating)",
        )
        CompaniesHouseMatch.objects.create(sponsor=sponsor, match_score=0, match_method="none", band="unmatched", sic_codes=["62090"])
        software_role()
        self.assertContains(self.client.get(reverse("jobs:shortlist"), {"role_code": "9991"}), "Example Analytics Ltd")

    def test_old_dashboard_address_is_gone(self):
        self.client.force_login(make_user())
        self.assertEqual(self.client.get("/jobs/dashboard/").status_code, 404)


class ShortlistCapTests(TestCase):
    """PRD 8.1: free gets the match count and 3 named employers; Entry and above get more."""
    client_class = MemberClient


    def setUp(self):
        ingest = SponsorIngest.objects.create(source_url="https://example.test/register.csv", sha256="0" * 64, status="active")
        software_role()
        for letter in "ABCDE":
            # Two register rows each (one per route).
            for route in ("Skilled Worker", "Creative Worker"):
                sponsor = Sponsor.objects.create(
                    ingest=ingest, organisation_name=f"Fake {letter} Ltd", normalised_name=f"FAKE {letter}",
                    town="London", route=route, type_rating="Worker (A rating)",
                )
                CompaniesHouseMatch.objects.create(
                    sponsor=sponsor, match_score=0, match_method="none", band="unmatched", sic_codes=["62090"],
                )

    def page(self, tier=None):
        if tier is not None:
            user = make_user()
            if tier != Tier.FREE:
                Entitlement.objects.create(user=user, tier=tier)
            self.client.force_login(user)
        return self.client.get(reverse("jobs:shortlist"), {"role_code": "9991"})

    def names(self, response):
        return [item.organisation_name for item in response.context["shortlist_items"]]

    def test_signed_out_visitor_gets_the_count_and_three_different_employers(self):
        response = self.page()
        self.assertEqual(response.context["total"], 5)
        shown = self.names(response)
        self.assertEqual(len(set(shown)), 3)
        for hidden in {f"Fake {letter} Ltd" for letter in "ABCDE"} - set(shown):
            self.assertNotContains(response, hidden)
        self.assertEqual(shown, self.names(self.page()))  # a reload must not reveal other names
        self.assertNotContains(response, "Creative Worker")
        self.assertContains(response, "You are seeing 3 of 5 matching employers. The £9.99 plan shows up to 50.")

    def test_free_account_is_capped_too(self):
        self.assertEqual(len(self.names(self.page(Tier.FREE))), 3)

    def test_a_capped_free_student_is_offered_entry(self):
        response = self.page(Tier.FREE)
        self.assertContains(response, f'action="{reverse("billing:checkout_start", args=[Tier.ENTRY])}"')
        self.assertContains(response, "Unlock up to 50 employers, £9.99")

    def test_the_feedback_question_follows_a_shortlist_with_employers(self):
        self.assertContains(self.page(Tier.FREE), "Was this useful?")
        self.assertNotContains(self.client.get(reverse("jobs:shortlist"), {"role_code": "0000"}), "Was this useful?")

    def test_an_entry_holder_sees_no_buy_button(self):
        self.assertNotContains(self.page(Tier.ENTRY), "Unlock up to")

    def test_entry_sees_every_match(self):
        response = self.page(Tier.ENTRY)
        self.assertEqual(len(self.names(response)), 5)
        self.assertNotContains(response, "You are seeing")

    def test_a_free_student_with_three_matches_or_fewer_is_not_sold_an_upgrade(self):
        Sponsor.objects.filter(normalised_name__in=["FAKE D", "FAKE E"]).delete()
        response = self.page(Tier.FREE)
        self.assertEqual(response.context["total"], 3)
        self.assertNotContains(response, "You are seeing")
        self.assertNotContains(response, "Unlock up to")

    def test_an_old_single_scan_buyer_still_sees_every_match(self):
        self.assertEqual(len(self.names(self.page(Tier.SINGLE_SCAN))), 5)


class ShortlistRoleLinkTests(TestCase):
    """The register has no occupation data, so a role reaches employers through their industry codes."""
    client_class = MemberClient


    def setUp(self):
        ingest = SponsorIngest.objects.create(source_url="https://example.test/register.csv", sha256="0" * 64, status="active")
        for name, sic_codes in [
            ("Fake Software Ltd", ["62090"]),
            ("Fake Vets Ltd", ["75000"]),
            ("Fake Silent Ltd", []),  # matched, but Companies House gives it no industry code
        ]:
            sponsor = Sponsor.objects.create(
                ingest=ingest, organisation_name=name, normalised_name=name.upper(), route="Skilled Worker",
                type_rating="Worker (A rating)",
            )
            CompaniesHouseMatch.objects.create(
                sponsor=sponsor, match_score=95, match_method="exact", band="clean", sic_codes=sic_codes,
            )
        SocOccupation.objects.create(code="9991", title="Fake software role")
        SocOccupation.objects.create(code="9992", title="Fake role with no industry link")
        SocSicMap.objects.create(soc_id="9991", sic_code="62090", reason="Fake reason for tests")
        reviewed_role("9991")

    def names(self, *role_codes):
        from jobs.services import ShortlistService
        return [item.organisation_name for item in ShortlistService().build_shortlist(list(role_codes))]

    def test_a_role_keeps_only_employers_in_its_linked_industries(self):
        self.assertEqual(self.names("9991"), ["Fake Software Ltd"])

    def test_a_role_with_no_linked_industry_returns_nobody(self):
        self.assertEqual(self.names("9992"), [])  # it must not fall back to every sponsor

    def test_page_says_how_employers_are_linked_to_the_role(self):
        response = self.client.get(reverse("jobs:shortlist"), {"role_code": "9991"})
        self.assertContains(response, "Fake Software Ltd")
        self.assertNotContains(response, "Fake Vets Ltd")
        self.assertContains(response, "industry codes")  # the link is our draft, so the page says so


class ShortlistOrderTests(TestCase):
    """Only A-rated Skilled Worker sponsors; main business first; no alphabet order inside a group."""

    def setUp(self):
        self.ingest = SponsorIngest.objects.create(source_url="https://example.test/register.csv", sha256="0" * 64, status="active")
        SocOccupation.objects.create(code="9991", title="Fake software role")
        SocSicMap.objects.create(soc_id="9991", sic_code="62090", reason="Fake reason for tests")
        reviewed_role("9991")

    def add(self, name, sic_codes=("62090",), band="clean", route="Skilled Worker", rating="Worker (A rating)"):
        sponsor = Sponsor.objects.create(
            ingest=self.ingest, organisation_name=name, normalised_name=name.upper(),
            town="London", route=route, type_rating=rating,
        )
        CompaniesHouseMatch.objects.create(
            sponsor=sponsor, match_score=95, match_method="exact", band=band, sic_codes=list(sic_codes),
        )

    def names(self):
        from jobs.services import ShortlistService
        return [item.organisation_name for item in ShortlistService().build_shortlist(["9991"])]

    def test_only_a_rated_skilled_worker_sponsors(self):
        self.add("Fake Good Ltd")
        self.add("Fake Creative Ltd", route="Creative Worker")
        self.add("Fake B Rated Ltd", rating="Worker (B rating)")
        self.assertEqual(self.names(), ["Fake Good Ltd"])

    def test_premium_and_sme_plus_a_ratings_are_kept(self):
        self.add("Fake Premium Ltd", rating="Worker (A (Premium))")
        self.add("Fake Sme Ltd", rating="Worker (A (SME+))")
        self.add("Fake B Rated Ltd", rating="Worker (B rating)")
        self.assertEqual(sorted(self.names()), ["Fake Premium Ltd", "Fake Sme Ltd"])

    def test_main_business_with_a_clean_match_comes_first(self):
        self.add("Fake A Questionable Ltd", band="questionable")
        self.add("Fake B Side Ltd", sic_codes=("75000", "62090"))
        self.add("Fake C Main Ltd")
        self.assertEqual(self.names(), ["Fake C Main Ltd", "Fake B Side Ltd", "Fake A Questionable Ltd"])

    def test_order_is_not_alphabetical_and_does_not_change_on_reload(self):
        for letter in "ABCDEFGHIJKL":
            self.add(f"Fake {letter} Ltd")
        first = self.names()
        self.assertNotEqual(first, sorted(first))
        self.assertEqual(first, self.names())


class VacancyDetailTests(TestCase):
    client_class = MemberClient

    def test_vacancy_page_is_public_and_renders(self):
        vacancy = Vacancy.objects.create(
            external_id="ex-1", source=Vacancy.Source.MANUAL, title="Graduate Data Analyst",
            company_name="Example Analytics Ltd", description="Fake vacancy for tests.",
        )
        response = self.client.get(reverse("jobs:vacancy_detail", args=[vacancy.pk]))
        self.assertContains(response, "Graduate Data Analyst")

    def test_missing_vacancy_is_404(self):
        self.assertEqual(self.client.get(reverse("jobs:vacancy_detail", args=[999999])).status_code, 404)


class SearchByTownTests(TestCase):
    client_class = MemberClient

    def test_the_one_search_field_finds_a_sponsor_by_its_town(self):
        ingest = SponsorIngest.objects.create(sha256="t" * 64, published_on=date(2026, 12, 4), row_count=1, status=SponsorIngest.Status.ACTIVE)
        Sponsor.objects.create(ingest=ingest, organisation_name="Acme Ltd", normalised_name="acme", town="Leeds", route="Skilled Worker")
        self.assertContains(self.client.get(reverse("jobs:search") + "?q=leeds"), "Acme Ltd")

        Sponsor.objects.bulk_create(
            Sponsor(ingest=ingest, organisation_name=f"Firm {n}", normalised_name=f"firm {n}", town="Leeds", route="Skilled Worker")
            for n in range(50)
        )
        Sponsor.objects.create(ingest=ingest, organisation_name="Zed Leeds Ltd", normalised_name="zed leeds", town="York", route="Skilled Worker")
        results = self.client.get(reverse("jobs:search") + "?q=leeds").context["results"]
        self.assertEqual(results[0].organisation_name, "Zed Leeds Ltd")  # a name match is never cut off by town matches


class ShortlistSavedRolesTests(TestCase):
    client_class = MemberClient

    def setUp(self):
        SocOccupation.objects.create(code="9991", title="Fake software role")
        self.user = make_user("student9@example.test")

    def saved(self):
        return Profile.objects.get(user=self.user).role_codes

    def test_signed_in_choice_is_kept_on_the_profile_and_used_later(self):
        self.client.force_login(self.user)
        self.client.get(reverse("jobs:shortlist"), {"role_code": ["9991", "nonsense"]})
        self.assertEqual(self.saved(), ["9991"])
        self.client.logout()
        self.client.force_login(self.user)  # a new session: only the profile remembers
        response = self.client.get(reverse("jobs:shortlist"))
        self.assertEqual([r.code for r in response.context["selected_roles"]], ["9991"])
        self.assertContains(self.client.get(reverse("account")), "Fake software role")


def make_vacancy(n, **fields):
    fields = {"company_name": "Example Analytics Ltd", "title": f"Role {n:02d}", **fields}
    return Vacancy.objects.create(
        external_id=f"v{n}", source=Vacancy.Source.LEVER, description="Fake.",
        apply_url="https://jobs.example.test/apply", **fields,
    )


class VacancyListTests(TestCase):
    client_class = MemberClient

    EMPTY = "No open roles yet. We are adding employers."

    def test_no_rows_shows_the_empty_state_and_no_links_in(self):
        self.assertContains(self.client.get(reverse("jobs:vacancy_list")), self.EMPTY)
        self.assertNotContains(self.client.get(reverse("jobs:shortlist")), reverse("jobs:vacancy_list"))

    def test_list_pages_filters_and_labels_each_role(self):
        for n in range(21):
            make_vacancy(n, location="Leeds" if n == 0 else "York", salary_min=3_000_000)
        response = self.client.get(reverse("jobs:vacancy_list"))
        self.assertEqual(len(response.context["page_obj"]), 20)
        for text in ("Sponsor licence: unconfirmed", "Source: Lever", "£30,000 per year", "?page=2"):
            self.assertContains(response, text)
        filtered = self.client.get(reverse("jobs:vacancy_list"), {"location": "Leeds"})
        self.assertEqual([v.title for v in filtered.context["page_obj"]], ["Role 00"])
        self.assertContains(self.client.get(reverse("jobs:shortlist")), reverse("jobs:vacancy_list"))
        nothing = self.client.get(reverse("jobs:vacancy_list"), {"q": "zzzz"})
        self.assertContains(nothing, "No open roles found. Not every employer is listed here.")

    def test_stale_and_expired_roles_are_hidden(self):
        make_vacancy(1, expires_at=timezone.now() - timedelta(days=1))
        old = make_vacancy(2)
        Vacancy.objects.filter(pk=old.pk).update(updated_at=timezone.now() - timedelta(days=11))
        self.assertContains(self.client.get(reverse("jobs:vacancy_list")), self.EMPTY)
        self.assertEqual(self.client.get(reverse("jobs:vacancy_detail", args=[old.pk])).status_code, 404)

    def test_company_page_shows_its_roles_only_when_it_has_some(self):
        CHCompany.objects.create(company_number="01234567", name="Example Analytics Ltd", snapshot_date=date.today())
        url = reverse("jobs:company_detail", args=["01234567"])
        self.assertNotContains(self.client.get(url), "Open roles at this employer")
        make_vacancy(1, company_number="01234567")
        self.assertContains(self.client.get(url), "Role 01")


class IngestVacanciesTests(TestCase):
    @override_settings(VACANCY_FEEDS={"rss": [
        {"board": "one", "url": "https://one.example.test/jobs.xml", "name": "One Ltd"},
        {"board": "two", "url": "https://two.example.test/jobs.xml", "name": "Two Ltd"},
    ]})
    def test_rss_feeds_keep_each_employers_roles_apart(self):
        item = "<item><guid>1</guid><title>Analyst</title><link>https://jobs.example.test/1</link><description>&lt;p&gt;Work&lt;/p&gt;</description></item>"
        response = mock.Mock(content=f'<rss version="2.0"><channel>{item}</channel></rss>'.encode())
        with mock.patch("jobs.vacancy_services.requests.get", return_value=response), mock.patch("jobs.vacancy_services.time.sleep"):
            call_command("ingest_vacancies", stdout=io.StringIO())
        self.assertEqual(
            sorted(Vacancy.objects.values_list("company_name", "description", "source")),
            [("One Ltd", "Work", "rss"), ("Two Ltd", "Work", "rss")],
        )

    def test_empty_config_says_so(self):
        out = io.StringIO()
        call_command("ingest_vacancies", stdout=out)
        self.assertIn("No employer feeds are configured", out.getvalue())

    @override_settings(VACANCY_FEEDS={"lever": [{"board": "example", "name": "Example Ltd", "company_number": "01234567"}]})
    def test_a_configured_board_is_read_and_cleaned(self):
        jobs = [
            {"id": "a", "text": "Analyst", "hostedUrl": "https://jobs.example.test/a", "createdAt": 1767000000000,
             "description": "<p>One</p><p>Two</p>", "categories": {"commitment": "Part-time"}},
            {"id": "b", "text": "Bad link", "hostedUrl": "javascript:alert(1)", "categories": {}},
        ]
        response = mock.Mock(json=mock.Mock(return_value=jobs))
        with mock.patch("jobs.vacancy_services.requests.get", return_value=response):
            call_command("ingest_vacancies", stdout=io.StringIO())
        role = Vacancy.objects.get()
        self.assertEqual(
            (role.title, role.company_name, role.company_number, role.employment_type, role.description),
            ("Analyst", "Example Ltd", "01234567", "part_time", "One\nTwo"),
        )



class ShortlistUnmappedRoleTests(TestCase):
    """A role we have not linked to industry codes must never list the register."""
    client_class = MemberClient


    NOT_CHECKED = "We have not checked this role yet, so we cannot show employers for it."

    def setUp(self):
        ShortlistRoleLinkTests.setUp(self)

    def page(self, *codes):
        return self.client.get(reverse("jobs:shortlist"), {"role_code": list(codes)})

    def check_nothing_is_listed(self, response):
        self.assertEqual(response.context["total"], 0)
        self.assertEqual(list(response.context["shortlist_items"]), [])
        for name in ("Fake Software Ltd", "Fake Vets Ltd", "Fake Silent Ltd"):
            self.assertNotContains(response, name)

    def test_unknown_and_unlinked_codes_show_the_message_and_nobody(self):
        for code in ("2425", "9999", "9992", "nonsense"):
            with self.subTest(code=code):
                response = self.page(code)
                self.check_nothing_is_listed(response)
                self.assertContains(response, self.NOT_CHECKED)

    def test_the_location_filter_does_not_open_the_register_either(self):
        response = self.client.get(reverse("jobs:shortlist"), {"role_code": "9999", "location": "a"})
        self.check_nothing_is_listed(response)

    def test_no_role_asks_for_one(self):
        response = self.client.get(reverse("jobs:shortlist"))
        self.check_nothing_is_listed(response)
        self.assertContains(response, "Pick a role first.")
        self.assertContains(response, f'href="{reverse("jobs:role_discover")}">Your roles</a>')
        from jobs.services import ShortlistService
        self.assertEqual(ShortlistService().build_shortlist([]), [])
        self.assertEqual(ShortlistService().count_employers([]), 0)

    def test_a_checked_role_beside_an_unchecked_one_says_so(self):
        response = self.page("9991", "9992")
        self.assertContains(response, "Fake Software Ltd")
        self.assertNotContains(response, "Fake Vets Ltd")
        self.assertContains(response, "We have not checked Fake role with no industry link yet")

    def test_an_unknown_code_beside_a_checked_one_is_mentioned_without_echoing_it(self):
        response = self.page("9991", "made-up-text")
        self.assertContains(response, "Fake Software Ltd")
        self.assertContains(response, "a role code we do not know")
        self.assertNotContains(response, "made-up-text")
        self.assertNotContains(self.page("9991"), "a role code we do not know")

    def test_unknown_codes_are_saved_nowhere(self):
        student = User.objects.create_user(email="saver@example.test", password="a-long-test-passphrase")
        profile = Profile.objects.create(user=student)
        self.client.force_login(student)
        for codes in (("9991", "9999"), ("9999",)):
            self.page(*codes)
            profile.refresh_from_db()
            self.assertEqual(profile.role_codes, ["9991"])
