"""The three verdicts. Pure logic over register rows, so no database is needed."""
from django.test import SimpleTestCase

from sponsors.matching import find_employer
from sponsors.verdict import AMBIGUOUS, LICENSED, UNCONFIRMED, batch_summary, build_verdict, prefilter_key


def row(name, route="Skilled Worker", rating="Worker (A rating)", town="London"):
    return (name, town, rating, route)


def verdict(query, rows):
    return build_verdict(query, find_employer(query, rows))


class VerdictTests(SimpleTestCase):
    def test_licensed_on_skilled_worker_shows_the_rating(self):
        v = verdict("Siemens", [row("Siemens PLC"), row("Siemens PLC", route="Global Business Mobility: Senior or Specialist Worker")])
        self.assertEqual((v.kind, v.skilled_worker, v.rating), (LICENSED, True, "Worker (A rating)"))

    def test_licensed_only_on_another_route_is_not_skilled_worker(self):
        v = verdict("Acme", [row("Acme Ltd", route="Temporary Worker", rating="Temporary Worker (A rating)")])
        self.assertEqual((v.kind, v.skilled_worker, v.rating), (LICENSED, False, ""))

    def test_b_rating_is_shown_as_published(self):
        v = verdict("Acme", [row("Acme Ltd", rating="Worker (B rating)")])
        self.assertEqual(v.rating, "Worker (B rating)")

    def test_headline_rating_is_blank_when_skilled_worker_rows_disagree(self):
        v = verdict("Acme", [row("Acme Ltd", rating="Worker (A rating)", town="Leeds"), row("Acme Ltd", rating="Worker (B rating)", town="Bristol")])
        self.assertEqual((v.kind, v.skilled_worker, v.rating), (LICENSED, True, ""))

    def test_two_organisations_are_ambiguous_and_none_is_picked(self):
        v = verdict("Smith and Sons", [row("Smith & Sons Ltd"), row("Smith and Sons Limited")])
        self.assertEqual((v.kind, v.total, len(v.organisations)), (AMBIGUOUS, 2, 2))
        self.assertFalse(v.skilled_worker)

    def test_not_found_is_unconfirmed_never_a_no(self):
        v = verdict("Zenith", [row("Acme Ltd")])
        self.assertEqual((v.kind, v.organisations, v.weak), (UNCONFIRMED, [], []))

    def test_a_similar_name_is_a_candidate_not_a_verdict(self):
        v = verdict("Epic", [row("Epic Games UK Limited")])
        self.assertEqual(v.kind, UNCONFIRMED)
        self.assertEqual([o.name for o in v.weak], ["Epic Games UK Limited"])

    def test_blank_query_is_unconfirmed(self):
        self.assertEqual(verdict("", [row("Acme Ltd")]).kind, UNCONFIRMED)


class PrefilterKeyTests(SimpleTestCase):
    """The key is matched against the stored normalised_name, so it must be built the same way."""

    def test_keys(self):
        for query, key in [
            ("B&Q", "B AND Q"),
            ("B and Q Limited", "B AND Q"),
            ("P&O Ferries Ltd", "P AND O FERRIES"),
            ("The Acme Ltd", "ACME"),
            ("Acme Group Holdings", "ACME"),
            ("Group", "GROUP"),
            ("O'Brien Care", "OBRIEN CARE"),
            ("", ""),
            ("Ltd", ""),
        ]:
            with self.subTest(query=query):
                self.assertEqual(prefilter_key(query), key)


class BatchSummaryTests(SimpleTestCase):
    def test_counts(self):
        rows = [
            row("Siemens PLC"),
            row("Acme Ltd", route="Temporary Worker", rating="Temporary Worker (A rating)"),
            row("Smith & Sons Ltd"), row("Smith and Sons Limited"),
        ]
        names = ["Siemens", "Acme", "Smith and Sons", "Zenith", "Epic"]
        summary = batch_summary([verdict(name, rows) for name in names])
        self.assertEqual(summary, {"total": 5, "licensed": 2, "skilled_worker": 1, "ambiguous": 1, "unconfirmed": 2})

    def test_empty_batch(self):
        self.assertEqual(batch_summary([]), {"total": 0, "licensed": 0, "skilled_worker": 0, "ambiguous": 0, "unconfirmed": 0})
