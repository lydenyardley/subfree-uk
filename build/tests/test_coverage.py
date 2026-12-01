"""Every wanted figure is measured against its own ledger check date."""

from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from ledger import Failure, Ledger, PriceEntry, RowEntry, RowFailures
from price_watch import Acceptance, Want, coverage, coverage_lines, parse_args


def want(row_id: str, kind: str, source: str, shop: str = "") -> Want:
    return Want(
        row_id=row_id,
        category="rings",
        brand="Oura",
        model="Ring 4",
        kind=kind,
        expected=100.0,
        source=source,
        source_name=source,
        url=f"https://example.test/{source}",
        shop=shop,
    )


def wanted() -> list[Want]:
    return [
        want("oura-4", "price", "direct"),
        want("oura-4", "offer", "argos", "Argos"),
        want("oura-4", "offer", "missing", "Currys"),
    ]


def sample_ledger(
    price_checked: str = "2026-11-16",
    offer_checked: str = "2026-11-01",
) -> Ledger:
    return Ledger(
        rows={
            "oura-4": RowEntry(
                price=PriceEntry(100.0, None, price_checked),
                offers={"argos": PriceEntry(100.0, None, offer_checked)},
            )
        },
        updated="",
    )


def ledger_with_failure(
    status: str = "blocked",
    detail: str = "HTTP 403",
    checked: str = "2026-11-16",
    read: str = "2026-11-01",
) -> Ledger:
    return Ledger(
        rows={"oura-4": RowEntry(price=PriceEntry(100.0, None, read))},
        updated="",
        failures={
            "oura-4": RowFailures(price=Failure(status, detail, checked))
        },
    )


def acceptance(
    status: str = "blocked",
    row_id: str = "oura-4",
    kind: str = "price",
    source: str = "direct",
) -> Acceptance:
    return Acceptance(row_id, kind, source, status)


class FailuresTests(unittest.TestCase):
    """A refusal needs a person's acceptance. Any other failure always fails."""

    def test_an_accepted_refusal_is_reported_and_passes(self) -> None:
        day = date(2026, 11, 16)
        cov = coverage(
            wanted()[:1], ledger_with_failure(), day, accepted=(acceptance(),)
        )

        self.assertEqual(cov.accepted_count, 1)
        self.assertEqual(cov.unaccepted_count, 0)
        self.assertEqual(cov.unreadable_count, 0)
        self.assertEqual(cov.stale_count, 0)
        self.assertEqual(cov.missing_count, 0)
        self.assertTrue(cov.healthy)
        self.assertEqual(
            cov.summary(),
            "0 of 1 wanted prices and offers were checked within 7 days (0%). "
            "1 accepted refusal.",
        )

    def test_an_unaccepted_refusal_fails_the_run(self) -> None:
        day = date(2026, 11, 16)
        cov = coverage(wanted()[:1], ledger_with_failure(), day)

        self.assertEqual(cov.unaccepted_count, 1)
        self.assertFalse(cov.healthy)
        self.assertEqual(
            cov.summary(),
            "0 of 1 wanted prices and offers were checked within 7 days (0%). "
            "1 unaccepted refusal.",
        )
        self.assertIn(
            "blocked (2026-11-16), HTTP 403, unaccepted",
            "\n".join(coverage_lines(cov)),
        )

    def test_a_changed_status_is_a_new_refusal(self) -> None:
        day = date(2026, 11, 16)
        cov = coverage(
            wanted()[:1],
            ledger_with_failure(status="blocked"),
            day,
            accepted=(acceptance(status="unreadable"),),
        )

        self.assertEqual(cov.accepted_count, 0)
        self.assertEqual(cov.unaccepted_count, 1)
        self.assertFalse(cov.healthy)

    def test_an_acceptance_for_another_source_is_named(self) -> None:
        day = date(2026, 11, 16)
        cov = coverage(
            wanted()[:1],
            ledger_with_failure(),
            day,
            accepted=(acceptance(source="argos"),),
        )

        self.assertEqual(cov.unaccepted_count, 1)
        self.assertFalse(cov.healthy)
        self.assertEqual([item.source for item in cov.orphans], ["argos"])
        self.assertIn(
            "- `oura-4` price `argos` (blocked)", "\n".join(coverage_lines(cov))
        )

    def test_an_orphan_is_named_on_a_fresh_ledger(self) -> None:
        day = date(2026, 11, 16)
        cov = coverage(
            wanted()[:2],
            sample_ledger(offer_checked="2026-11-16"),
            day,
            accepted=(acceptance(row_id="gone"),),
        )

        self.assertTrue(cov.healthy)
        text = "\n".join(coverage_lines(cov))
        self.assertIn("Acceptances that name no wanted figure:", text)
        self.assertIn("- `gone` price `direct` (blocked)", text)

    def test_a_page_we_reached_but_could_not_read_fails(self) -> None:
        day = date(2026, 11, 16)
        cov = coverage(
            wanted()[:1],
            ledger_with_failure(status="unreadable", detail="no price in JSON-LD"),
            day,
        )

        self.assertEqual(cov.unreadable_count, 1)
        self.assertEqual(cov.accepted_count, 0)
        self.assertFalse(cov.healthy)
        self.assertEqual(
            cov.summary().split(". ")[-1], "1 source could not be read."
        )

    def test_a_page_that_never_loaded_fails(self) -> None:
        day = date(2026, 11, 16)
        cov = coverage(
            wanted()[:1],
            ledger_with_failure(status="error", detail="Timeout 30000ms"),
            day,
        )

        self.assertEqual(cov.unreadable_count, 1)
        self.assertFalse(cov.healthy)

    def test_a_refusal_older_than_the_window_is_stale(self) -> None:
        day = date(2026, 11, 16)
        cov = coverage(
            wanted()[:1],
            ledger_with_failure(checked="2026-11-01"),
            day,
        )

        self.assertEqual(cov.unaccepted_count, 0)
        self.assertEqual(cov.stale_count, 1)
        self.assertFalse(cov.healthy)
        self.assertEqual(cov.summary().split(". ")[-1], "1 stale price.")

    def test_a_refusal_on_a_never_read_offer_is_not_missing(self) -> None:
        day = date(2026, 11, 16)
        ledger = Ledger(
            rows={
                "oura-4": RowEntry(offers={"argos": PriceEntry(100.0, None, "2026-11-16")})
            },
            updated="",
            failures={
                "oura-4": RowFailures(
                    offers={"missing": Failure("blocked", "HTTP 403", "2026-11-16")}
                )
            },
        )

        cov = coverage(
            wanted()[2:],
            ledger,
            day,
            accepted=(acceptance(row_id="oura-4", kind="offer", source="missing"),),
        )

        self.assertEqual(cov.accepted_count, 1)
        self.assertEqual(cov.unaccepted_count, 0)
        self.assertEqual(cov.missing_count, 0)
        self.assertTrue(cov.healthy)
        assert cov.entries[0].failure is not None
        self.assertEqual(cov.entries[0].failure.checked, "2026-11-16")

    def test_a_fresh_read_outranks_an_old_refusal(self) -> None:
        day = date(2026, 11, 16)
        cov = coverage(
            wanted()[:1],
            ledger_with_failure(checked="2026-11-09", read="2026-11-16"),
            day,
        )

        self.assertTrue(cov.healthy)
        self.assertEqual(cov.unreadable_count, 0)
        self.assertIsNone(cov.entries[0].failure)

    def test_the_report_names_the_refusal_and_its_day(self) -> None:
        day = date(2026, 11, 16)
        cov = coverage(wanted()[:1], ledger_with_failure(), day)
        text = "\n".join(coverage_lines(cov))

        self.assertIn("| Status |", text)
        self.assertIn("blocked (2026-11-16), HTTP 403", text)


class CoverageTests(unittest.TestCase):
    def test_each_wanted_entry_uses_its_own_ledger_date(self) -> None:
        day = date(2026, 11, 16)
        cov = coverage(wanted(), sample_ledger(), day)

        self.assertEqual(cov.total, 3)
        self.assertEqual(cov.fresh_count, 1)
        self.assertEqual(cov.stale_count, 1)
        self.assertEqual(cov.missing_count, 1)
        self.assertEqual(
            [entry.checked for entry in cov.entries],
            ["2026-11-16", "2026-11-01", None],
        )
        self.assertEqual([entry.age for entry in cov.entries], [0, 15, None])
        self.assertFalse(cov.healthy)

    def test_the_coverage_window_is_per_entry(self) -> None:
        day = date(2026, 11, 16)
        cov = coverage(wanted(), sample_ledger(), day, max_age=30)

        self.assertEqual(cov.fresh_count, 2)
        self.assertEqual(cov.stale_count, 0)
        self.assertEqual(cov.missing_count, 1)
        self.assertFalse(cov.healthy)

    def test_a_fully_fresh_ledger_is_healthy(self) -> None:
        day = date(2026, 11, 16)
        cov = coverage(
            wanted()[:2],
            sample_ledger(offer_checked="2026-11-15"),
            day,
        )

        self.assertTrue(cov.healthy)
        self.assertEqual(
            cov.summary(),
            "2 of 2 wanted prices and offers were checked within 7 days (100%).",
        )

    def test_the_report_names_the_stale_source(self) -> None:
        day = date(2026, 11, 16)
        text = "\n".join(
            coverage_lines(coverage(wanted()[:2], sample_ledger(), day))
        )

        self.assertIn("1 of 2 wanted prices and offers", text)
        self.assertIn("Oura Ring 4 (Argos offer)", text)
        self.assertIn("2026-11-01", text)
        self.assertIn("15d", text)

    def test_coverage_is_an_explicit_mode(self) -> None:
        self.assertTrue(parse_args(["--coverage"]).coverage)
        self.assertFalse(parse_args([]).coverage)


if __name__ == "__main__":
    unittest.main()
