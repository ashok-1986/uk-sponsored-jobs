"""Strict employer-name matching. Names are public-style company names only; no personal data, no network."""
from django.test import SimpleTestCase

from sponsors.matching import CANDIDATE_CAP, clean_words, find_employer, match_level


def row(name, town="London", rating="Worker (A rating)", route="Skilled Worker"):
    return (name, town, rating, route)


class CleaningTests(SimpleTestCase):
    def test_cleaned_forms(self):
        cases = [
            ("ACME LIMITED", ["acme"]),
            ("Acme Ltd.", ["acme"]),
            ("Foo Bar PLC", ["foo", "bar"]),
            ("Deloitte LLP", ["deloitte"]),
            ("Baker McKenzie LP", ["baker", "mckenzie"]),
            ("Stripe Inc", ["stripe"]),
            ("Oracle Corporation", ["oracle"]),
            ("Smith & Co", ["smith"]),
            ("Barclays Bank (UK) PLC", ["barclays", "bank"]),
            ("Barclays Bank UK PLC", ["barclays", "bank"]),
            ("Café Nero Ltd", ["cafe", "nero"]),
            ("McDonald's Restaurants Limited", ["mcdonalds", "restaurants"]),
            ("Marks & Spencer plc", ["marks", "spencer"]),
            ("Marks and Spencer PLC", ["marks", "spencer"]),
            ("The University of Manchester", ["university", "of", "manchester"]),
            ("Smith Bros t/a Smiths Cafe", ["smith", "bros"]),
            ("Smith Bros trading as Smiths Cafe", ["smith", "bros"]),
            ("Acme [Holdings] Limited", ["acme"]),
            ("Tata Steel UK Limited", ["tata", "steel"]),
            ("", []),
            ("Ltd", []),
        ]
        for name, expected in cases:
            with self.subTest(name=name):
                self.assertEqual(clean_words(name), expected)


class LevelTests(SimpleTestCase):
    def test_levels(self):
        cases = [
            # exact: same words once endings, punctuation, accents, brackets and joiners are gone
            ("Acme Ltd", "ACME LIMITED", "exact"),
            ("Marks & Spencer", "Marks and Spencer PLC", "exact"),
            ("GoDaddy", "Go Daddy Limited", "exact"),
            ("Go Daddy", "GoDaddy Inc", "exact"),
            ("Cafe Nero", "Café Nero Ltd", "exact"),
            ("Barclays Bank", "Barclays Bank (UK) PLC", "exact"),
            ("University of Manchester", "The University of Manchester", "exact"),
            ("McDonalds Restaurants", "McDonald's Restaurants Limited", "exact"),
            ("Accenture", "Accenture (UK) Limited", "exact"),
            # strong: only generic filler differs
            ("Rolls Royce", "RollsRoyce Ltd", "exact"),
            ("Capita", "Capita Group PLC", "strong"),
            ("Apex Care", "Apex Care Holdings Limited", "strong"),
            ("Northgate", "Northgate International Services Ltd", "weak"),
            ("Infosys", "Infosys Technologies Limited", "weak"),
            ("Siemens", "Siemens Digital Industries Software", "weak"),
            ("Apex", "Apex Systems Ltd", "weak"),
            ("Apex Care", "Apex Care Services Ltd", "weak"),
            # spacing may differ, but the letters must split the same way: "A BC" is not "AB C"
            ("A BC", "AB C Ltd", None),
            # weak: one extra distinctive word changes the company, so it is only a candidate
            ("Epic", "Epic Games UK Limited", "weak"),
            ("Blue", "Blue Cloud Ventures Ltd", "weak"),
            ("Delta", "Delta Airlines Limited", "weak"),
            ("Apple", "Apple Hospitality Group Ltd", "weak"),
            ("Oxford", "Oxford University Press", "weak"),
            # filler only counts at the end of a name: "Capital One" and "Digital Ocean" are different firms
            ("One", "Capital One Services Ltd", "weak"),
            ("Ocean", "Digital Ocean Ltd", "weak"),
            ("Payments", "Global Payments Ltd", "weak"),
            # no relation, or nothing to compare
            ("Acme", "Zenith Limited", None),
            ("Barclays", "Lloyds Banking Group PLC", None),
            ("", "Acme Ltd", None),
            ("Acme Ltd", "", None),
        ]
        for query, register, expected in cases:
            with self.subTest(query=query, register=register):
                self.assertEqual(match_level(query, register), expected)


class FindEmployerTests(SimpleTestCase):
    def test_one_organisation_is_a_match_and_its_rows_are_grouped(self):
        rows = [
            row("Siemens PLC", "London"),
            row("Siemens PLC", "Manchester"),
            row("Siemens PLC", "London", route="Global Business Mobility: Senior or Specialist Worker"),
            row("Zenith Limited"),
        ]
        result = find_employer("Siemens", rows)
        self.assertEqual((result.status, result.level, result.total), ("match", "exact", 1))
        self.assertEqual(len(result.organisations[0].rows), 3)

    def test_strong_match_when_only_filler_differs(self):
        result = find_employer("Capita", [row("Capita Group PLC")])
        self.assertEqual((result.status, result.level), ("match", "strong"))

    def test_epic_is_not_epic_games(self):
        result = find_employer("Epic", [row("Epic Games UK Limited")])
        self.assertEqual(result.status, "none")
        self.assertEqual([o.name for o in result.weak], ["Epic Games UK Limited"])

    def test_blue_is_not_blue_cloud_ventures(self):
        result = find_employer("Blue", [row("Blue Cloud Ventures Ltd"), row("Blue Star Care Ltd")])
        self.assertEqual(result.status, "none")
        self.assertEqual(len(result.weak), 2)

    def test_weak_candidates_never_become_a_match(self):
        result = find_employer("Delta", [row("Delta Airlines Limited")])
        self.assertNotEqual(result.status, "match")
        self.assertEqual(result.organisations, [])

    def test_two_organisations_with_the_same_clean_name_are_ambiguous(self):
        rows = [row("Smith & Sons Ltd", "Leeds"), row("Smith and Sons Limited", "Bristol")]
        result = find_employer("Smith and Sons", rows)
        self.assertEqual((result.status, result.total), ("ambiguous", 2))

    def test_ambiguous_never_picks_one(self):
        rows = [row("Apex Care Holdings Ltd"), row("Apex Care Group Ltd")]
        result = find_employer("Apex Care", rows)
        self.assertEqual(result.status, "ambiguous")
        self.assertEqual(len(result.organisations), 2)

    def test_exact_name_beats_a_strong_one(self):
        rows = [row("Apex Care Ltd"), row("Apex Care Group Ltd")]
        result = find_employer("Apex Care", rows)
        self.assertEqual((result.status, result.level), ("match", "exact"))
        self.assertEqual(result.organisations[0].name, "Apex Care Ltd")

    def test_candidate_list_is_capped_but_the_real_count_is_kept(self):
        # 30 different organisations whose cleaned names are all "acme" (the bracket text is dropped)
        crowd = [row(f"Acme (branch {n}) Ltd") for n in range(30)]
        result = find_employer("Acme", crowd)
        self.assertEqual((result.status, result.total, len(result.organisations)), ("ambiguous", 30, CANDIDATE_CAP))
        self.assertEqual(CANDIDATE_CAP, 25)

    def test_one_organisation_with_many_rows_is_not_a_candidate_list(self):
        same = [row("Same Name Ltd", town=f"T{n}") for n in range(40)]
        result = find_employer("Same Name", same)
        self.assertEqual((result.status, result.total, len(result.organisations[0].rows)), ("match", 1, 40))

    def test_blank_and_ending_only_queries_find_nothing(self):
        for query in ("", "   ", "Ltd", "Limited PLC"):
            with self.subTest(query=query):
                self.assertEqual(find_employer(query, [row("Acme Ltd")]).status, "none")

    def test_universities_and_nhs_trusts(self):
        rows = [
            row("The University of Leeds", "Leeds"),
            row("Guy's and St Thomas' NHS Foundation Trust", "London"),
            row("University of Leeds Enterprises Ltd", "Leeds"),
        ]
        leeds = find_employer("University of Leeds", rows)
        self.assertEqual((leeds.status, leeds.organisations[0].name), ("match", "The University of Leeds"))
        self.assertEqual(find_employer("Guys & St Thomas NHS Foundation Trust", rows).status, "match")

    def test_trading_name_is_ignored_for_the_register_legal_name(self):
        result = find_employer("Smith Bros", [row("Smith Bros t/a Smiths Cafe")])
        self.assertEqual((result.status, result.level), ("match", "exact"))

    def test_known_misses_are_misses_not_wrong_matches(self):
        # Acronyms, brands and misspellings are not guessed. They stay "none": see the Step 2 report.
        rows = [row("Tata Consultancy Services Limited"), row("Meta Platforms Ireland Limited"), row("Accenture UK Ltd")]
        for query in ("TCS", "Facebook", "Accentrue"):
            with self.subTest(query=query):
                self.assertEqual(find_employer(query, rows).status, "none")
