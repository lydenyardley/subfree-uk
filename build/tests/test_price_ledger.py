"""The ledger boundary: apply observed prices, reject stale bases, round-trip."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from ledger import (
    BlindReading,
    Ledger,
    PriceEntry,
    Reading,
    RowEntry,
    apply_to_rows,
    load,
    note_with_date,
    write,
)


def price_row(**overrides):
    row = {
        "id": "epson-et-2951",
        "cat": "printers",
        "price": 319.99,
        "price_src": "epson_et2951",
        "price_note": "Epson UK, checked 1 January 2026",
    }
    row.update(overrides)
    return row


def offer_row():
    return {
        "id": "oura-ring-4",
        "cat": "rings",
        "offers": [
            {"shop": "Argos", "src": "argos_oura4", "price": 329.0, "pay": 1,
             "note": "Silver, size 10"},
        ],
    }


class NoteTests(unittest.TestCase):
    def test_a_date_in_the_note_moves(self) -> None:
        self.assertEqual(
            note_with_date("Epson UK, checked 1 January 2026", "2026-11-16"),
            "Epson UK, checked 16 November 2026",
        )

    def test_a_note_without_a_date_gets_one(self) -> None:
        self.assertEqual(
            note_with_date("Amazon UK, without the Sync Module", "2026-11-16"),
            "Amazon UK, without the Sync Module, checked 16 November 2026",
        )

    def test_an_empty_note_is_a_date(self) -> None:
        self.assertEqual(note_with_date("", "2026-11-16"), "checked 16 November 2026")


class ApplyTests(unittest.TestCase):
    def test_an_override_replaces_the_price_and_moves_the_date(self) -> None:
        row = price_row()
        ledger = Ledger(
            rows={"epson-et-2951": RowEntry(price=PriceEntry(319.99, 299.99, "2026-11-16"))},
            updated="",
        )
        problems = apply_to_rows(ledger, [row], {"epson_et2951": ("Epson", "https://e")})
        self.assertEqual(problems, [])
        self.assertEqual(row["price"], 299.99)
        self.assertEqual(row["checked_iso"], "2026-11-16")
        self.assertEqual(row["price_note"], "Epson UK, checked 16 November 2026")

    def test_a_stale_base_does_not_apply(self) -> None:
        row = price_row(price=309.99)
        ledger = Ledger(
            rows={"epson-et-2951": RowEntry(price=PriceEntry(319.99, 299.99, "2026-11-16"))},
            updated="",
        )
        problems = apply_to_rows(ledger, [row], {"epson_et2951": ("Epson", "https://e")})
        self.assertEqual(row["price"], 309.99)
        self.assertNotIn("checked_iso", row)
        self.assertIn("base is 319.99", problems[0])
        self.assertIn("authored price is 309.99", problems[0])

    def test_an_offer_override_uses_the_offer_price(self) -> None:
        row = offer_row()
        ledger = Ledger(
            rows={"oura-ring-4": RowEntry(offers={"argos_oura4": PriceEntry(329.0, 319.0, "2026-11-16")})},
            updated="",
        )
        problems = apply_to_rows(ledger, [row], {"argos_oura4": ("Argos", "https://a")})
        self.assertEqual(problems, [])
        self.assertEqual(row["offers"][0]["price"], 319.0)
        self.assertNotIn("checked_iso", row)

    def test_an_offer_stock_reading_reaches_the_offer(self) -> None:
        row = offer_row()
        ledger = Ledger(
            rows={"oura-ring-4": RowEntry(offers={"argos_oura4": PriceEntry(
                329.0, 319.0, "2026-11-16", in_stock=False,
            )})},
            updated="",
        )
        problems = apply_to_rows(ledger, [row], {"argos_oura4": ("Argos", "https://a")})
        self.assertEqual(problems, [])
        self.assertIs(row["offers"][0]["in_stock"], False)
        self.assertEqual(row["offers"][0]["checked_iso"], "2026-11-16")

    def test_an_unknown_stock_reading_keeps_the_old_one(self) -> None:
        row = offer_row()
        row["offers"][0]["in_stock"] = False
        ledger = Ledger(
            rows={"oura-ring-4": RowEntry(offers={"argos_oura4": PriceEntry(
                329.0, 319.0, "2026-11-16", in_stock=None,
            )})},
            updated="",
        )
        apply_to_rows(ledger, [row], {"argos_oura4": ("Argos", "https://a")})
        self.assertIs(row["offers"][0]["in_stock"], False)

    def test_a_price_entry_on_an_offer_row_is_refused(self) -> None:
        ledger = Ledger(
            rows={"oura-ring-4": RowEntry(price=PriceEntry(329.0, 319.0, "2026-11-16"))},
            updated="",
        )
        problems = apply_to_rows(ledger, [offer_row()], {"argos_oura4": ("Argos", "https://a")})
        self.assertIn("its offers are the price", problems[0])

    def test_an_unknown_row_is_refused(self) -> None:
        ledger = Ledger(
            rows={"gone": RowEntry(price=PriceEntry(1.0, 2.0, "2026-11-16"))},
            updated="",
        )
        self.assertEqual(
            apply_to_rows(ledger, [price_row()], {}),
            ["price ledger: gone is not a row"],
        )


class RecordTests(unittest.TestCase):
    def test_a_change_is_stored_and_a_return_to_base_clears_it(self) -> None:
        changed, written = Ledger(rows={}, updated="").record(
            [Reading("epson-et-2951", "price", "epson_et2951", 319.99, 299.99)],
            "2026-11-16",
        )
        self.assertEqual(written, 1)
        self.assertEqual(changed.rows["epson-et-2951"].price,
                         PriceEntry(319.99, 299.99, "2026-11-16"))
        back, written = changed.record(
            [Reading("epson-et-2951", "price", "epson_et2951", 319.99, 319.99)],
            "2026-11-17",
        )
        self.assertEqual(written, 1)
        self.assertEqual(back.rows["epson-et-2951"].price,
                         PriceEntry(319.99, None, "2026-11-17"))

    def test_a_same_day_repeat_writes_nothing(self) -> None:
        reading = Reading("epson-et-2951", "price", "epson_et2951", 319.99, 299.99)
        first, _ = Ledger(rows={}, updated="").record([reading], "2026-11-16")
        again, written = first.record([reading], "2026-11-16")
        self.assertEqual(written, 0)
        self.assertEqual(again.rows, first.rows)

    def test_an_unknown_stock_read_keeps_the_known_state(self) -> None:
        first, _ = Ledger(rows={}, updated="").record(
            [Reading("oura-ring-4", "offer", "argos_oura4", 329.0, 319.0,
                     in_stock=False)],
            "2026-11-16",
        )
        again, written = first.record(
            [Reading("oura-ring-4", "offer", "argos_oura4", 329.0, 319.0)],
            "2026-11-17",
        )
        entry = (again.rows["oura-ring-4"].offers or {})["argos_oura4"]
        self.assertIs(entry.in_stock, False)
        self.assertEqual(entry.checked, "2026-11-17")
        self.assertEqual(written, 1)

    def test_a_price_read_carries_its_stock(self) -> None:
        ledger, _ = Ledger(rows={}, updated="").record(
            [Reading("epson-et-2951", "price", "epson_et2951", 319.99, 299.99,
                     in_stock=False)],
            "2026-11-16",
        )
        assert ledger.rows["epson-et-2951"].price is not None
        self.assertIs(ledger.rows["epson-et-2951"].price.in_stock, False)

    def test_an_unknown_price_stock_keeps_the_known_state(self) -> None:
        first, _ = Ledger(rows={}, updated="").record(
            [Reading("epson-et-2951", "price", "epson_et2951", 319.99, 299.99,
                     in_stock=False)],
            "2026-11-16",
        )
        again, written = first.record(
            [Reading("epson-et-2951", "price", "epson_et2951", 319.99, 299.99)],
            "2026-11-17",
        )
        assert again.rows["epson-et-2951"].price is not None
        self.assertIs(again.rows["epson-et-2951"].price.in_stock, False)
        self.assertEqual(again.rows["epson-et-2951"].price.checked, "2026-11-17")
        self.assertEqual(written, 1)

    def test_an_out_of_stock_price_sets_check_price(self) -> None:
        row = price_row()
        ledger = Ledger(
            rows={"epson-et-2951": RowEntry(price=PriceEntry(
                319.99, None, "2026-11-16", in_stock=False,
            ))},
            updated="",
        )
        problems = apply_to_rows(
            ledger, [row], {"epson_et2951": ("Epson", "https://e")}
        )
        self.assertEqual(problems, [])
        self.assertIs(row["price_check"], True)

    def test_an_offer_keeps_its_siblings(self) -> None:
        first, _ = Ledger(rows={}, updated="").record(
            [
                Reading("oura-ring-4", "offer", "argos_oura4", 329.0, 319.0),
                Reading("oura-ring-4", "offer", "currys_oura5", 349.0, 349.0),
            ],
            "2026-11-16",
        )
        self.assertEqual(set(first.rows["oura-ring-4"].offers or {}),
                         {"argos_oura4", "currys_oura5"})


class FileTests(unittest.TestCase):
    def test_a_written_ledger_reads_back(self) -> None:
        ledger = Ledger(
            rows={"epson-et-2951": RowEntry(price=PriceEntry(319.99, 299.99, "2026-11-16")),
                  "oura-ring-4": RowEntry(offers={"argos_oura4": PriceEntry(
                      329.0, 319.0, "2026-11-16", in_stock=False,
                  )})},
            updated="",
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "price_ledger.json"
            write(ledger, path, updated="2026-11-16T18:00:00+00:00")
            loaded, problems = load(path)
        self.assertEqual(problems, [])
        self.assertEqual(loaded.rows, ledger.rows)
        self.assertEqual(loaded.updated, "2026-11-16T18:00:00+00:00")

    def test_a_bad_entry_is_named_not_loaded(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "price_ledger.json"
            path.write_text(json.dumps({
                "version": 1,
                "rows": {"epson-et-2951": {"price": {"base": 319.99, "checked": "soon"}}},
            }), encoding="utf-8")
            loaded, problems = load(path)
        self.assertEqual(loaded.rows, {})
        self.assertIn("not an ISO date", problems[0])

    def test_a_non_boolean_stock_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "price_ledger.json"
            path.write_text(json.dumps({
                "version": 1,
                "rows": {"oura-ring-4": {"offers": {"argos_oura4": {
                    "base": 329.0, "checked": "2026-11-16", "in_stock": "no",
                }}}},
            }), encoding="utf-8")
            _, problems = load(path)
        self.assertIn("in_stock", problems[0])

    def test_a_future_date_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "price_ledger.json"
            path.write_text(json.dumps({
                "version": 1,
                "rows": {"epson-et-2951": {"price": {"base": 319.99, "checked": "2999-01-01"}}},
            }), encoding="utf-8")
            _, problems = load(path)
        self.assertIn("in the future", problems[0])


class FailureFileTests(unittest.TestCase):
    def test_an_offer_failure_survives_a_write_and_reload(self) -> None:
        recorded, written = Ledger(rows={}, updated="").record(
            [],
            "2026-12-01",
            [BlindReading("oura-ring-4", "offer", "argos_oura4", "blocked", "HTTP 403")],
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "price_ledger.json"
            write(recorded, path, updated="2026-12-01T16:00:00+00:00")
            loaded, problems = load(path)
        self.assertEqual(written, 1)
        self.assertEqual(problems, [])
        failure = loaded.failure_for("oura-ring-4", "offer", "argos_oura4")
        assert failure is not None
        self.assertEqual(
            (failure.status, failure.detail, failure.checked),
            ("blocked", "HTTP 403", "2026-12-01"),
        )
        self.assertTrue(failure.new)
        self.assertEqual(loaded.rows, {})

    def test_a_price_failure_leaves_the_price_alone(self) -> None:
        ledger, _ = Ledger(rows={}, updated="").record(
            [Reading("epson-et-2951", "price", "epson_et2951", 319.99, 299.99)],
            "2026-11-30",
        )
        failed, written = ledger.record(
            [],
            "2026-12-01",
            [BlindReading("epson-et-2951", "price", "epson_et2951", "blocked", "HTTP 403")],
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "price_ledger.json"
            write(failed, path, updated="2026-12-01T16:00:00+00:00")
            loaded, problems = load(path)
        self.assertEqual(written, 1)
        self.assertEqual(problems, [])
        self.assertEqual(
            loaded.rows["epson-et-2951"].price,
            PriceEntry(319.99, 299.99, "2026-11-30"),
        )
        failure = loaded.failure_for("epson-et-2951", "price")
        assert failure is not None
        self.assertEqual(failure.status, "blocked")

    def test_a_reading_clears_the_failure_so_the_next_one_is_new(self) -> None:
        blind, _ = Ledger(rows={}, updated="").record(
            [],
            "2026-12-01",
            [BlindReading("epson-et-2951", "price", "epson_et2951", "blocked", "HTTP 403")],
        )
        read, written = blind.record(
            [Reading("epson-et-2951", "price", "epson_et2951", 319.99, 299.99)],
            "2026-12-08",
        )
        self.assertEqual(written, 2)
        self.assertIsNone(read.failure_for("epson-et-2951", "price"))

        again, _ = read.record(
            [],
            "2026-12-15",
            [BlindReading("epson-et-2951", "price", "epson_et2951", "blocked", "HTTP 403")],
        )
        failure = again.failure_for("epson-et-2951", "price")
        assert failure is not None
        self.assertTrue(failure.new)
        self.assertEqual(failure.checked, "2026-12-15")

    def test_an_offer_read_clears_only_that_offers_failure(self) -> None:
        failed, _ = Ledger(rows={}, updated="").record(
            [],
            "2026-12-01",
            [
                BlindReading("oura-ring-4", "price", "currys_oura5", "unreadable", "no price"),
                BlindReading("oura-ring-4", "offer", "argos_oura4", "blocked", "HTTP 403"),
            ],
        )
        read, written = failed.record(
            [Reading("oura-ring-4", "offer", "argos_oura4", 329.0, 319.0)],
            "2026-12-08",
        )
        self.assertIsNone(read.failure_for("oura-ring-4", "offer", "argos_oura4"))
        self.assertIsNotNone(read.failure_for("oura-ring-4", "price"))
        self.assertEqual(written, 2)

    def test_a_second_attempt_keeps_the_refusal_but_marks_it_known(self) -> None:
        first, _ = Ledger(rows={}, updated="").record(
            [],
            "2026-12-01",
            [BlindReading("oura-ring-4", "offer", "argos_oura4", "blocked", "HTTP 403")],
        )
        again, written = first.record(
            [],
            "2026-12-08",
            [BlindReading("oura-ring-4", "offer", "argos_oura4", "blocked", "HTTP 403")],
        )
        failure = again.failure_for("oura-ring-4", "offer", "argos_oura4")
        assert failure is not None
        self.assertFalse(failure.new)
        self.assertEqual(failure.checked, "2026-12-08")
        self.assertEqual(written, 1)

    def test_a_non_boolean_new_flag_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "price_ledger.json"
            path.write_text(json.dumps({
                "version": 1,
                "rows": {},
                "failures": {"epson-et-2951": {"price": {
                    "status": "blocked", "detail": "HTTP 403",
                    "checked": "2026-12-01", "new": "yes",
                }}},
            }), encoding="utf-8")
            loaded, problems = load(path)
        self.assertEqual(loaded.failures, {})
        self.assertEqual(
            problems, ["epson-et-2951 price failure new flag is not a boolean"]
        )

    def test_a_malformed_failure_is_named_not_loaded(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "price_ledger.json"
            path.write_text(json.dumps({
                "version": 1,
                "rows": {"epson-et-2951": {
                    "price": {"base": 319.99, "checked": "2026-11-16"},
                }},
                "failures": {"epson-et-2951": {"price": {
                    "status": "blocked", "detail": "HTTP 403", "checked": "soon",
                }}},
            }), encoding="utf-8")
            loaded, problems = load(path)
        self.assertEqual(loaded.failures, {})
        self.assertEqual(
            problems,
            ["epson-et-2951 price failure check date 'soon' is not an ISO date"],
        )
        self.assertEqual(
            loaded.rows["epson-et-2951"].price,
            PriceEntry(319.99, None, "2026-11-16"),
        )


if __name__ == "__main__":
    unittest.main()
