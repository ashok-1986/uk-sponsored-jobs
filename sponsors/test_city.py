import importlib
import types

from django.apps import apps
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from accounts.models import Profile, User
from sponsors.models import Sponsor, SponsorIngest
from sponsors.normalise import clean_city


class CleanCityTests(SimpleTestCase):
    def test_cleaning(self):
        cases = {
            ",London": "London", "reading": "Reading", "  LEEDS. ": "Leeds", "London, UK": "London",
            "160 LONDON ROAD": "", "High Street": "", "Acorn House": "", "": "", ",": "",
            "BROADWAY": "Broadway", "CHESTER-LE-STREET": "Chester-le-Street", "KING'S LYNN": "King's Lynn", "STOKE-ON-TRENT": "Stoke-on-Trent",
            "newcastle upon tyne": "Newcastle upon Tyne",
            "Street": "Street", "Chester Le Street": "Chester-le-Street", "CHESTER LE STREET": "Chester-le-Street",
        }
        for raw, city in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(clean_city(raw), city)


class SponsorPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ingest = SponsorIngest.objects.create(source_url="x", sha256="a", status="active")
        cls.sponsors = [
            Sponsor.objects.create(ingest=cls.ingest, organisation_name=f"Firm {i}", normalised_name=f"FIRM {i}",
                                   town=",LEEDS" if i else "leeds", city="Leeds", route="Skilled Worker")
            for i in range(5)
        ]
        Sponsor.objects.create(ingest=cls.ingest, organisation_name="Lone", normalised_name="LONE",
                               town="York", city="York", route="Skilled Worker")
        cls.user = User.objects.create_user(email="a@example.test", password="pass-word-123")

    def test_detail_needs_login(self):
        url = reverse("jobs:sponsor_detail", args=[self.sponsors[0].pk])
        response = self.client.get(url)
        self.assertRedirects(response, f"{reverse('login')}?next={url}", fetch_redirect_response=False)

    def test_detail_page(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("jobs:sponsor_detail", args=[self.sponsors[0].pk]))
        self.assertContains(response, "A licence is not a job offer.")
        self.assertContains(response, "Skilled Worker")
        self.assertNotContains(response, "company-information")

    def test_city_filter_and_old_town_links(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("jobs:search"))
        self.assertEqual(response.context["cities"], ["Leeds"])  # York has one sponsor
        self.assertContains(response, reverse("jobs:sponsor_detail", args=[self.sponsors[0].pk]))
        for query in ("city=Leeds", "town=leeds", "town=%2CLondon"):
            with self.subTest(query=query):
                total = self.client.get(f"{reverse('jobs:search')}?{query}").context["total"]
                self.assertEqual(total, 0 if "London" in query else 5)

    def test_profile_city_fills_a_fresh_search_only(self):
        Profile.objects.create(user=self.user, mode="full_time", city="York")
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("jobs:search")).context["total"], 1)
        self.assertEqual(self.client.get(reverse("jobs:search") + "?city=").context["total"], 6)

    def test_old_town_link_survives_a_filter_change(self):
        Sponsor.objects.filter(pk=self.sponsors[0].pk).update(town="High Street", city="")
        self.client.force_login(self.user)
        response = self.client.get(f"{reverse('jobs:search')}?town=High+Street")
        self.assertIn("High Street", response.context["cities"])
        again = self.client.get(f"{reverse('jobs:search')}?city=High+Street&route=Skilled+Worker")
        self.assertEqual(again.context["total"], 1)

    def test_backfill_sets_city(self):
        Sponsor.objects.update(city="")
        migration = importlib.import_module("sponsors.migrations.0006_backfill_sponsor_city")
        migration.fill_city(apps, types.SimpleNamespace(connection=connection))
        self.assertEqual(Sponsor.objects.filter(city="Leeds").count(), 5)
