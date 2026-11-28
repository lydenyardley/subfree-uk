"""Properties held by the fixes, searched rather than sampled.

Each test names the defect class it keeps shut. The generator is deliberately
wider than the authored data: offers with any stock state, any age and any pay
rank, and configurations whose size is not the one on the label. A failure is
a counterexample to the property, not a mood about the fixture.

The finite half runs over every row in every category, so a new row joins the
proof without editing an expected value.
"""

from __future__ import annotations

import csv
import importlib.util
import io
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from typing import NotRequired, TypedDict

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from hypothesis import given, settings, strategies as st

import rows
from ledger import (
    Ledger,
    PriceEntry,
    RowEntry,
    Reading,
    apply_to_rows,
    note_with_date,
)
from model import parse_lineup
from price_watch import (
    Adapter,
    Want,
    card_matches,
    configuration_matches,
    parse_money,
    plural,
)

TODAY = date(2026, 11, 26)
DAY = TODAY.isoformat()
FAST = settings(max_examples=150, deadline=None)

SPEC = importlib.util.spec_from_file_location("page_build", ROOT / "build.py")
assert SPEC is not None and SPEC.loader is not None
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)

PENCE = st.integers(1, 40000).map(lambda value: value / 100)
AGE = st.one_of(st.none(), st.integers(0, 60))
STOCK = st.sampled_from([True, False, None])


class OfferData(TypedDict):
    shop: str
    price: float
    pay: int
    in_stock: NotRequired[bool]
    checked_iso: NotRequired[str]


def make_offer(
    shop: str, price: float, pay: int, in_stock: bool | None, age: int | None
) -> OfferData:
    offer: OfferData = {"shop": shop, "price": price, "pay": pay}
    if in_stock is not None:
        offer["in_stock"] = in_stock
    if age is not None:
        offer["checked_iso"] = (TODAY - timedelta(days=age)).isoformat()
    return offer


OFFERS = st.lists(
    st.builds(
        make_offer,
        shop=st.sampled_from(["Argos", "Amazon", "Currys", "Direct"]),
        price=PENCE,
        pay=st.sampled_from([rows.PAY_RETAIL, rows.PAY_AMAZON, rows.PAY_BRAND]),
        in_stock=STOCK,
        age=AGE,
    ),
    min_size=1,
    max_size=6,
)


def make_want(configuration: str = "") -> Want:
    return Want(
        row_id="ring",
        category="rings",
        brand="Samsung",
        model="Galaxy Ring",
        kind="offer",
        expected=299.0,
        source="shop",
        source_name="Shop",
        url="https://example.test/ring",
        configuration=configuration,
    )


def winner_key(offers: list[OfferData]) -> tuple[object, ...]:
    won = rows.offer_winner(offers, TODAY, DAY)
    return (won["shop"], won["price"], won["pay"])


class OfferProperties(unittest.TestCase):
    @given(OFFERS)
    @FAST
    def test_the_winner_is_always_one_of_the_offers_it_considered(
        self, offers: list[OfferData]
    ) -> None:
        fresh = rows.fresh_offers(offers, TODAY, DAY)
        available = rows.in_stock_offers(fresh)
        considered = available or fresh or offers
        won = rows.offer_winner(offers, TODAY, DAY)

        self.assertTrue(any(won is offer for offer in considered))

    @given(OFFERS)
    @FAST
    def test_an_available_offer_always_beats_a_stale_or_sold_out_one(
        self, offers: list[OfferData]
    ) -> None:
        fresh = rows.fresh_offers(offers, TODAY, DAY)
        available = rows.in_stock_offers(fresh)
        won = rows.offer_winner(offers, TODAY, DAY)

        if available:
            self.assertIn(won, available)
            self.assertIsNot(won.get("in_stock"), False)
            self.assertFalse(rows.offer_is_stale(won, TODAY, DAY))

    @given(OFFERS)
    @FAST
    def test_the_winner_is_the_best_payer_only_inside_the_window(
        self, offers: list[OfferData]
    ) -> None:
        fresh = rows.fresh_offers(offers, TODAY, DAY)
        available = rows.in_stock_offers(fresh)
        considered = available or fresh or offers
        cheapest = min(offer["price"] for offer in considered)
        near = [
            offer
            for offer in considered
            if offer["price"] <= cheapest + rows.OFFER_WINDOW + 1e-9
        ]
        won = rows.offer_winner(offers, TODAY, DAY)

        self.assertLessEqual(won["price"], cheapest + rows.OFFER_WINDOW + 1e-9)
        self.assertEqual(won["pay"], max(offer["pay"] for offer in near))
        best_paid = [offer for offer in near if offer["pay"] == won["pay"]]
        self.assertEqual(won["price"], min(offer["price"] for offer in best_paid))
        self.assertEqual(
            won["shop"],
            min(
                offer["shop"]
                for offer in best_paid
                if offer["price"] == won["price"]
            ),
        )

    @given(OFFERS)
    @FAST
    def test_the_winner_does_not_depend_on_the_order_of_the_list(
        self, offers: list[OfferData]
    ) -> None:
        self.assertEqual(winner_key(offers), winner_key(list(reversed(offers))))

    @given(OFFERS)
    @FAST
    def test_amazon_can_win_the_link_but_never_supplies_the_figure(
        self, offers: list[OfferData]
    ) -> None:
        won = rows.offer_winner(offers, TODAY, DAY)
        shown = rows.offer_shown(offers, TODAY, DAY)

        if won["pay"] != rows.PAY_AMAZON:
            self.assertIs(shown, won)
            return

        self.assertEqual(shown["price"], won["price"])
        twins = [
            offer
            for offer in rows.in_stock_offers(
                rows.fresh_offers(offers, TODAY, DAY)
            )
            if offer is not won
            and offer["pay"] != rows.PAY_AMAZON
            and abs(offer["price"] - won["price"]) < 1e-9
        ]
        if twins:
            self.assertNotEqual(shown["pay"], rows.PAY_AMAZON)
            self.assertIn(shown, twins)
        else:
            self.assertIs(shown, won)

    @given(st.integers(0, 90))
    @FAST
    def test_staleness_starts_the_day_after_the_window(self, age: int) -> None:
        offer = make_offer("Argos", 99.0, rows.PAY_RETAIL, True, age)

        self.assertEqual(
            rows.offer_is_stale(offer, TODAY, DAY),
            age > rows.OFFER_STALE_DAYS,
        )

    def test_an_unknown_or_malformed_check_date_is_stale(self) -> None:
        no_date = {"shop": "Argos", "price": 99.0, "pay": 1}
        old_row = (TODAY - timedelta(days=31)).isoformat()
        bad_date = dict(no_date, checked_iso="not-a-date")

        self.assertFalse(rows.offer_is_stale(no_date, TODAY, DAY))
        self.assertTrue(rows.offer_is_stale(no_date, TODAY, old_row))
        self.assertTrue(rows.offer_is_stale(bad_date, TODAY, DAY))


class LedgerProperties(unittest.TestCase):
    @given(PENCE, PENCE, STOCK)
    @FAST
    def test_recording_the_same_reading_twice_writes_nothing_the_second_time(
        self, base: float, observed: float, stock: bool | None
    ) -> None:
        reading = Reading("r", "price", "", base, observed, stock)
        before = Ledger(rows={}, updated="")
        once, first = before.record([reading], DAY)
        twice, second = once.record([reading], DAY)

        self.assertEqual(first, 1)
        self.assertEqual(second, 0)
        self.assertEqual(once.rows, twice.rows)
        self.assertEqual(before.rows, {})

    @given(PENCE, PENCE)
    @FAST
    def test_a_later_read_without_stock_keeps_the_last_known_stock(
        self, base: float, observed: float
    ) -> None:
        first = Reading("r", "price", "", base, observed, True)
        later = Reading("r", "price", "", base, observed, None)
        once, _ = Ledger(rows={}, updated="").record([first], DAY)
        twice, _ = once.record([later], DAY)

        entry = twice.rows["r"].price
        assert entry is not None
        self.assertIs(entry.in_stock, True)

    @given(PENCE, PENCE, PENCE)
    @FAST
    def test_a_reading_never_edits_another_row(
        self, one: float, other: float, observed: float
    ) -> None:
        before = Ledger(
            rows={
                "a": RowEntry(price=PriceEntry(one, None, "2026-11-01")),
                "b": RowEntry(price=PriceEntry(other, None, "2026-11-01")),
            },
            updated="",
        )
        after, _ = before.record(
            [Reading("a", "price", "", one, observed, None)], DAY
        )

        self.assertEqual(after.rows["b"], before.rows["b"])

    @given(PENCE, PENCE, st.one_of(st.none(), PENCE))
    @FAST
    def test_the_authored_price_moves_only_while_its_base_still_matches(
        self, authored: float, base: float, observed: float | None
    ) -> None:
        row: dict[str, object] = {
            "id": "r",
            "price": authored,
            "price_src": "src",
            "price_note": "Shop, checked 1 November 2026",
        }
        ledger = Ledger(
            rows={"r": RowEntry(price=PriceEntry(base, observed, DAY))},
            updated="",
        )
        problems = apply_to_rows(
            ledger, [row], {"src": ("Shop", "https://example.test")}
        )

        if abs(authored - base) < 0.005:
            self.assertEqual(problems, [])
            self.assertEqual(row["price"], authored if observed is None else observed)
        else:
            self.assertTrue(problems)
            self.assertEqual(row["price"], authored)


class MatchingProperties(unittest.TestCase):
    @given(st.integers(1, 16))
    @FAST
    def test_a_page_naming_the_size_satisfies_the_offer_note(
        self, size: int
    ) -> None:
        want = make_want(f"Titanium Black, size {size}")
        text = f"Galaxy Ring, Titanium Black, size {size}, 2 year warranty"

        self.assertTrue(configuration_matches(want, text))

    @given(st.integers(1, 16), st.integers(1, 16), st.integers(1, 999))
    @FAST
    def test_another_size_or_a_stray_price_never_satisfies_the_size(
        self, size: int, listed: int, price: int
    ) -> None:
        if size == listed:
            return
        want = make_want(f"Titanium Black, size {size}")
        text = f"Galaxy Ring, Titanium Black, size {listed}, £{price}"

        self.assertFalse(configuration_matches(want, text))

    @given(st.integers(2, 12))
    @FAST
    def test_a_multi_pack_card_is_a_different_product(self, count: int) -> None:
        want = make_want()
        want = Want(
            row_id="reo-rlc820a",
            category="cameras",
            brand="Reolink",
            model="RLC-820A",
            kind="price",
            expected=63.99,
            source="reo_gb_home",
            source_name="Reolink UK",
            url="https://store.reolink.com/gb/",
        )
        card = f"Reolink RLC-820A {count} Cameras £219.79"

        self.assertFalse(card_matches(want, Adapter(match="RLC-820A"), card))

    def test_a_zoom_feature_is_not_a_bundle(self) -> None:
        want = Want(
            row_id="reo-rlc820a",
            category="cameras",
            brand="Reolink",
            model="RLC-820A",
            kind="price",
            expected=69.99,
            source="reo_gb_home",
            source_name="Reolink UK",
            url="https://store.reolink.com/gb/",
        )

        self.assertTrue(
            card_matches(
                want,
                Adapter(match="RLC-820A"),
                "Reolink RLC-820A 3x optical zoom £69.99",
            )
        )

    @given(st.integers(1, 999999))
    @FAST
    def test_a_grouped_sterling_price_reads_back_to_its_pence(
        self, pence: int
    ) -> None:
        value = round(pence / 100, 2)

        self.assertEqual(
            parse_money(f"£{value:,.2f}"), (value, "GBP")
        )


class LinkAndDateProperties(unittest.TestCase):
    def test_an_external_link_opens_a_new_tab(self) -> None:
        out = builder.external_targets(
            '<a href="https://example.test/x">x</a>'
        )

        self.assertIn('target="_blank"', out)
        self.assertIn('rel="noopener noreferrer"', out)

    def test_a_paid_rel_is_kept_and_noopener_is_added(self) -> None:
        out = builder.external_targets(
            '<a href="https://example.test/x" rel="sponsored nofollow">x</a>'
        )

        self.assertIn('rel="sponsored nofollow noopener"', out)
        self.assertIn('target="_blank"', out)

    def test_an_internal_link_or_a_named_target_is_left_alone(self) -> None:
        internal = '<a href="/subfree-uk/cameras/">x</a>'
        named = '<a href="https://example.test/x" target="_self">x</a>'

        self.assertEqual(builder.external_targets(internal), internal)
        self.assertEqual(builder.external_targets(named), named)

    def test_the_link_transform_is_idempotent(self) -> None:
        once = builder.external_targets(
            '<a href="https://example.test/x">x</a>'
        )

        self.assertEqual(builder.external_targets(once), once)

    @given(st.text(max_size=40), st.dates())
    @FAST
    def test_a_note_keeps_one_check_date_however_often_it_is_stamped(
        self, note: str, day: date
    ) -> None:
        once = note_with_date(note, day.isoformat())

        self.assertEqual(note_with_date(once, day.isoformat()), once)

    def test_a_note_without_a_date_gains_one(self) -> None:
        self.assertEqual(
            note_with_date("Shop", DAY), "Shop, checked 26 November 2026"
        )

    def test_a_note_with_a_date_moves_it(self) -> None:
        self.assertEqual(
            note_with_date("Shop, checked 1 November 2026", DAY),
            "Shop, checked 26 November 2026",
        )


class ReportProperties(unittest.TestCase):
    def test_one_read_is_singular_and_more_are_plural(self) -> None:
        self.assertEqual(plural(1, "read"), "1 read")
        self.assertEqual(plural(2, "read"), "2 reads")
        self.assertEqual(plural(0, "read"), "0 reads")


class LineupProperties(unittest.TestCase):
    def test_a_absent_last_model_still_needs_a_reason(self) -> None:
        cat = {
            "slug": "demo",
            "current": {"Acme": ("Last", "no current model")},
            "previous": {
                "Acme": (None, "the old one is gone"),
                "Beta": (None, "also gone", True),
            },
        }

        parsed, problems = parse_lineup(cat, {})

        self.assertEqual(problems, [])
        self.assertTrue(parsed["current"]["Acme"].verified)
        self.assertFalse(parsed["previous"]["Acme"].verified)
        self.assertTrue(parsed["previous"]["Beta"].verified)

    def test_a_bad_verified_flag_is_named(self) -> None:
        cat = {
            "slug": "demo",
            "previous": {"Acme": (None, "gone", "yes")},
        }

        parsed, problems = parse_lineup(cat, {})

        self.assertEqual(parsed["previous"], {})
        self.assertEqual(
            problems, ["demo: Acme's verified pair must end in True"]
        )


class DatasetInvariants(unittest.TestCase):
    def test_every_row_passes_its_category_guard(self) -> None:
        for cat in rows.CATEGORIES:
            self.assertEqual(cat["row_problems"], [], cat["slug"])

    def test_scores_sum_to_their_parts_and_stay_inside_the_scale(self) -> None:
        for cat in rows.CATEGORIES:
            parts = {key for key, _, _ in cat["score_parts"]}
            for row in cat["rows"]:
                self.assertEqual(set(row.score), parts, row.id)
                self.assertEqual(
                    row["score_total"], sum(row.score.values()), row.id
                )
                self.assertLessEqual(
                    row["score_total"], cat["score_max"], row.id
                )

    def test_the_three_year_sums_follow_their_authored_inputs(self) -> None:
        for cat in rows.CATEGORIES:
            for row in cat["rows"]:
                self.assertAlmostEqual(
                    row["nosub3"], round(row.price + row.extra, 2), places=2
                )
                if row.sub is None:
                    self.assertIsNone(row["sub3"], row.id)
                else:
                    self.assertAlmostEqual(
                        row["sub3"],
                        round(row.price + cat["months"] * row.sub, 2),
                        places=2,
                    )
                routes = []
                if row.free_records:
                    routes.append(row["nosub3"])
                if row["sub3"] is not None:
                    routes.append(row["sub3"])
                self.assertEqual(row["keep3"], min(routes), row.id)
                self.assertGreaterEqual(row["keep3"], row.price, row.id)

    def test_a_check_price_row_prints_no_total(self) -> None:
        for cat in rows.CATEGORIES:
            for row in cat["rows"]:
                if not row.price_check:
                    continue
                self.assertTrue(
                    row["maths_free"].startswith("Check price"), row.id
                )
                self.assertNotIn("=", row["maths_free"], row.id)
                self.assertNotIn("=", row["maths_sub"], row.id)

    def test_keep_basis_names_the_route_it_chose(self) -> None:
        for cat in rows.CATEGORIES:
            for row in cat["rows"]:
                if row["keep3"] is None:
                    self.assertEqual(row["keep_basis"], "none", row.id)
                elif row.free_records and (
                    row["sub3"] is None or row["nosub3"] <= row["sub3"]
                ):
                    self.assertEqual(row["keep_basis"], "nosub", row.id)
                else:
                    self.assertEqual(row["keep_basis"], "sub", row.id)

    def test_a_printable_row_ends_its_maths_on_the_figure_it_sorted_by(
        self,
    ) -> None:
        for cat in rows.CATEGORIES:
            for row in cat["rows"]:
                if row.price_check:
                    continue
                self.assertIn(rows.money(row["nosub3"]), row["maths_free"], row.id)
                if row["sub3"] is not None:
                    self.assertIn(
                        rows.money(row["sub3"]), row["maths_sub"], row.id
                    )

    def test_an_amazon_figure_is_never_shown(self) -> None:
        for cat in rows.CATEGORIES:
            for row in cat["rows"]:
                amazon = [
                    offer
                    for offer in row.offers
                    if offer.pay == rows.PAY_AMAZON
                    and offer.src == row.price_src
                ]
                if amazon:
                    self.assertTrue(row.price_check, row.id)

    def test_every_authored_price_sits_inside_its_slider(self) -> None:
        for cat in rows.CATEGORIES:
            self.assertEqual(cat["minp"] % 10, 0, cat["slug"])
            self.assertEqual(cat["maxp"] % 5, 0, cat["slug"])
            for row in cat["rows"]:
                if row.price_check:
                    continue
                self.assertLessEqual(cat["minp"], row.price, row.id)
                self.assertLessEqual(row.price, cat["maxp"], row.id)

    def test_every_claim_key_has_a_page_and_a_membership_in_the_row(self) -> None:
        claims = ("price_src", "rec_src", "history_src", "ha_src", "plan_src")
        for cat in rows.CATEGORIES:
            for row in cat["rows"]:
                for key in claims:
                    source = row[key]
                    self.assertIn(source, row.src, f"{row.id} {key}")
                    self.assertIn(source, rows.S, f"{row.id} {key}")

    def test_every_source_is_an_https_page(self) -> None:
        for key, (_, url) in rows.S.items():
            self.assertTrue(url.startswith("https://"), key)

    def test_row_ids_are_unique_and_owned_by_one_category(self) -> None:
        seen: dict[str, str] = {}
        for cat in rows.CATEGORIES:
            for row in cat["rows"]:
                self.assertNotIn(row.id, seen)
                seen[row.id] = cat["slug"]
                self.assertEqual(row.cat, cat["slug"], row.id)

    def test_a_cost_that_buys_kit_names_the_page_it_bought(self) -> None:
        for cat in rows.CATEGORIES:
            for row in cat["rows"]:
                if row.extra > 0:
                    self.assertTrue(
                        row.extra_src or row.kit_src, row.id
                    )
                if row.extra_src:
                    self.assertIn(row.extra_src, row.src, row.id)
                if row.kit_src:
                    self.assertTrue(row.kit_price and row.kit_price > 0, row.id)
                    self.assertTrue(row.kit_label, row.id)

    def test_the_source_card_answers_the_question_its_title_asks(self) -> None:
        first_source = {
            "rec": "rec_src",
            "price": "price_src",
            "nosub": "price_src",
            "plan": "plan_src",
            "history": "history_src",
            "ha": "ha_src",
        }
        for cat in rows.CATEGORIES:
            for row in cat["rows"]:
                card = builder.claims(row)
                self.assertEqual(set(card), set(cat["claims"]), row.id)
                for claim, field in first_source.items():
                    self.assertEqual(
                        card[claim]["keys"][0], row[field], f"{row.id} {claim}"
                    )
                    for key in card[claim]["keys"]:
                        self.assertIn(key, row.src, f"{row.id} {claim}")
                        self.assertIn(key, rows.S, f"{row.id} {claim}")
                self.assertEqual(card["rec"]["say"], row.history, row.id)
                self.assertEqual(card["price"]["say"], row.price_note, row.id)
                self.assertEqual(card["history"]["say"], row.history, row.id)
                self.assertEqual(card["ha"]["say"], row.ha_text, row.id)
                self.assertEqual(
                    card["nosub"]["say"],
                    row.nosub_say
                    or (row.storage if row.extra else row.history),
                    row.id,
                )
                self.assertEqual(
                    card["plan"]["say"],
                    row.plan_say
                    or (row.sub_text if row.sub is not None else row.storage),
                    row.id,
                )
                self.assertEqual(card["nosub"]["arc"], row["maths_free"], row.id)
                self.assertEqual(card["plan"]["arc"], row["maths_sub"], row.id)

    def test_an_offer_row_never_authors_a_second_price(self) -> None:
        for cat in rows.CATEGORIES:
            for row in cat["rows"]:
                if not row.offers:
                    continue
                self.assertFalse(row.offer_conflict, row.id)
                self.assertEqual(
                    len({offer.shop for offer in row.offers}),
                    len(row.offers),
                    row.id,
                )
                for offer in row.offers:
                    self.assertGreater(offer.price, 0, row.id)
                    self.assertIn(offer.src, row.src, row.id)
                    self.assertIn(offer.src, rows.S, row.id)
                    self.assertTrue(offer.note.strip(), row.id)

    def test_footnote_numbers_are_contiguous_and_in_first_use_order(self) -> None:
        for cat in rows.CATEGORIES:
            self.assertEqual(
                sorted(cat["fn"].values()), list(range(1, len(cat["order"]) + 1))
            )
            self.assertEqual(len(cat["order"]), len(set(cat["order"])))
            used = [key for row in cat["rows"] for key in row.src]
            first_seen = list(dict.fromkeys(used))
            self.assertEqual(cat["order"], first_seen, cat["slug"])

    def test_a_check_price_csv_row_prints_no_figure(self) -> None:
        for cat in rows.CATEGORIES:
            text = builder.csv_text(rows.Dataset(cat), cat["rows"], cat)
            parsed = list(csv.reader(io.StringIO(text)))
            keys = builder.CSV_KEYS
            by_model = {
                dict(zip(keys, cells))["model"]: dict(zip(keys, cells))
                for cells in parsed[1:]
            }
            for row in cat["rows"]:
                if not row.price_check:
                    continue
                line = by_model[row.model]
                for key in ("price", "nosub3", "keep3"):
                    self.assertEqual(line[key], "Check price", f"{row.id} {key}")
                self.assertIn(line["sub3"], ("", "Check price"), row.id)

    def test_every_csv_is_lf_only_and_rectangular(self) -> None:
        for cat in rows.CATEGORIES:
            text = builder.csv_text(rows.Dataset(cat), cat["rows"], cat)
            self.assertNotIn("\r", text, cat["slug"])
            self.assertTrue(text.endswith("\n"), cat["slug"])
            self.assertFalse(text.endswith("\n\n"), cat["slug"])
            parsed = list(csv.reader(io.StringIO(text)))
            width = len(parsed[0])
            self.assertEqual(len(parsed), len(cat["rows"]) + 1, cat["slug"])
            for line in parsed:
                self.assertEqual(len(line), width, cat["slug"])


if __name__ == "__main__":
    unittest.main()
