import io
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase

from reference.legal import REQUIRED_KEYS, legal_copy
from reference.models import SocDegreeMap, SocOccupation, SocSicMap, SocSkillMap

FAKE_CSVS = {
    "occupations.csv": "code,title\n9991,Test occupation one\n9992,Test occupation two\n",
    "degree_map.csv": "degree_subject,soc_code,reason\nTest Studies,9991,Fake reason for tests\n",
    "skill_map.csv": "skill,soc_code,reason\nTest skill,9992,Fake reason for tests\n",
    "sic_codes.csv": "code,description\n11111,Fake industry one\n11112,Fake industry two\n22222,Fake industry three\n",
    "sic_map.csv": "soc_code,sic_prefix,reason\n9991,111,Fake reason for tests\n",
    "degree_aliases.csv": "alias,canonical\nTesting,Test Studies\n",
    "skill_aliases.csv": "alias,canonical\nTskill,test SKILL\n",
}


class LoadSocTests(TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def load(self, **overrides):
        for name, text in {**FAKE_CSVS, **overrides}.items():
            (Path(self.dir.name) / name).write_text(text, encoding="utf-8")
        call_command("load_soc", dir=Path(self.dir.name), stdout=io.StringIO())

    def test_loads_fake_rows(self):
        self.load()
        self.assertEqual(SocOccupation.objects.count(), 2)
        self.assertEqual(SocDegreeMap.objects.get().soc_id, "9991")
        self.assertEqual(SocSkillMap.objects.get().reason, "Fake reason for tests")

    def test_reload_replaces_everything(self):
        self.load()
        self.load(**{
            "occupations.csv": "code,title\n9991,Renamed\n",
            "skill_map.csv": "skill,soc_code,reason\n",
            "skill_aliases.csv": "alias,canonical\n",
        })
        self.assertEqual(list(SocOccupation.objects.values_list("title", flat=True)), ["Renamed"])
        self.assertEqual(SocSkillMap.objects.count(), 0)

    def test_unknown_code_is_rejected_and_tables_untouched(self):
        self.load()
        with self.assertRaisesMessage(CommandError, "unknown SOC code '0000'"):
            self.load(**{"degree_map.csv": "degree_subject,soc_code,reason\nX,0000,Y\n"})
        self.assertEqual(SocOccupation.objects.count(), 2)

    def test_alias_pointing_at_nothing_is_rejected_and_tables_untouched(self):
        self.load()
        for name in ("degree_aliases.csv", "skill_aliases.csv"):
            with self.subTest(name), self.assertRaisesMessage(CommandError, f"{name} line 2: 'Nowhere' is not in"):
                self.load(**{name: "alias,canonical\nX,Nowhere\n"})
        self.assertEqual(SocOccupation.objects.count(), 2)

    def test_bad_header_and_empty_reason_are_rejected(self):
        with self.assertRaisesMessage(CommandError, "header must be"):
            self.load(**{"occupations.csv": "soc,title\n"})
        with self.assertRaisesMessage(CommandError, "line 2: empty reason"):
            self.load(**{"skill_map.csv": "skill,soc_code,reason\nTest skill,9992,\n"})

    def test_sic_prefix_expands_to_every_official_class_under_it(self):
        self.load()
        self.assertEqual(set(SocSicMap.objects.filter(soc_id="9991").values_list("sic_code", flat=True)), {"11111", "11112"})

    def test_overlapping_prefixes_give_one_row_per_class_and_keep_the_first_reason(self):
        self.load(**{"sic_map.csv": "soc_code,sic_prefix,reason\n9991,111,First\n9991,11111,Second\n"})
        self.assertEqual(SocSicMap.objects.count(), 2)
        self.assertEqual(SocSicMap.objects.get(sic_code="11111").reason, "First")

    def test_sic_prefix_matching_no_official_code_is_rejected(self):
        self.load()
        with self.assertRaisesMessage(CommandError, "SIC prefix '999' matches no code"):
            self.load(**{"sic_map.csv": "soc_code,sic_prefix,reason\n9991,999,Fake reason for tests\n"})
        self.assertEqual(SocSicMap.objects.count(), 2)  # tables untouched

    def test_sic_map_with_unknown_soc_code_is_rejected(self):
        with self.assertRaisesMessage(CommandError, "unknown SOC code '0000'"):
            self.load(**{"sic_map.csv": "soc_code,sic_prefix,reason\n0000,111,Fake reason for tests\n"})

    def test_shipped_sic_map_links_every_occupation_role_discovery_can_return(self):
        call_command("load_soc", stdout=io.StringIO())
        reachable = set(SocDegreeMap.objects.values_list("soc_id", flat=True)) | set(SocSkillMap.objects.values_list("soc_id", flat=True))
        linked = set(SocSicMap.objects.values_list("soc_id", flat=True))
        # These four were added to discovery without industry links on purpose: nobody has checked them, so
        # their shortlist says "not checked" and names no employers. Any other unlinked code is a mistake.
        self.assertEqual(reachable - linked, {"3544", "3554", "4122", "7211"})
        self.assertEqual(SocSicMap.objects.count(), 1137)

    def test_shipped_csvs_load(self):
        call_command("load_soc", stdout=io.StringIO())
        # Every SOC 2020 unit group from GOV.UK, plus the re-coded editorial maps (see data/soc/README.md)
        self.assertEqual(SocOccupation.objects.count(), 412)
        self.assertEqual(SocDegreeMap.objects.count(), 73)
        self.assertEqual(SocSkillMap.objects.count(), 227)
        # Titles as GOV.UK's Skilled Worker eligible-occupations table gives them
        self.assertEqual(SocOccupation.objects.get(code="2133").title, "IT business analysts, architects and systems designers")
        self.assertEqual(SocOccupation.objects.get(code="2134").title, "Programmers and software development professionals")
        self.assertTrue(SocDegreeMap.objects.filter(degree_subject="Computer Science", soc_id="2134").exists())
        self.assertTrue(SocSkillMap.objects.filter(skill="Python", soc_id="2134").exists())


class LegalCopyTests(SimpleTestCase):
    def test_required_keys_are_present(self):
        copy = legal_copy()
        for key in REQUIRED_KEYS:
            self.assertTrue(copy[key].strip(), key)
