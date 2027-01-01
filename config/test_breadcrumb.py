import re

from django.test import TestCase
from django.urls import reverse

from accounts.tests import make_user
from sponsors.models import Sponsor, SponsorIngest


class BreadcrumbTests(TestCase):
    def test_each_inner_page_has_a_trail_ending_in_unlinked_text(self):
        self.client.force_login(make_user())
        ingest = SponsorIngest.objects.create(source_url="x", sha256="a", status="active")
        sponsor = Sponsor.objects.create(ingest=ingest, organisation_name="Acme", normalised_name="ACME")
        pages = [reverse(name) for name in (
            "jobs:shortlist", "jobs:employer_check", "jobs:part_time", "profile", "free_tools:cv_check", "pricing",
        )] + [reverse("jobs:sponsor_detail", args=[sponsor.pk])]
        for url in pages:
            with self.subTest(url=url):
                html = self.client.get(url).content.decode()
                trail = re.search(r'aria-label="Breadcrumb">(.*?)</nav>', html, re.DOTALL)[1]
                self.assertIn(f'href="{reverse("home")}">Home</a>', trail)
                self.assertRegex(trail, r'<li aria-current="page">[^<]+</li>')
