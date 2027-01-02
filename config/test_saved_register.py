from django.test import TestCase
from django.urls import reverse

from accounts.tests import make_user
from jobs.saved import with_register
from sponsors.models import Sponsor, SponsorIngest


class SavedFromRegisterTests(TestCase):
    def test_a_register_row_is_saved_and_found_again_by_town_or_city(self):
        ingest = SponsorIngest.objects.create(source_url="https://example.test/r.csv", sha256="1", status="active")
        row = Sponsor.objects.create(ingest=ingest, organisation_name="Made Up Ltd", normalised_name="MADE UP",
                                     town=",LEEDS", city="Leeds")
        user = make_user(email="register@example.test")
        self.client.force_login(user)
        self.client.post(reverse("jobs:save_employer"), {"sponsor": row.pk})
        kept = with_register(user.saved_employers.all())
        self.assertEqual([employer.sponsor for employer in kept], [row])
        self.assertContains(self.client.get(reverse("jobs:shortlist")),
                            reverse("jobs:sponsor_detail", args=[row.pk]))
        user.saved_employers.all().delete()
        self.client.post(reverse("jobs:save_employer"), {"name": "Made Up Ltd", "town": "Leeds"})
        self.assertEqual(with_register(user.saved_employers.all())[0].sponsor, row)
