"""Fixture tests for the price watch adapters and its report.

The browser fixtures exercise the same JSON-LD and CSS readers the scheduled
probe uses. They are local files, so the suite never requests a vendor page.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from playwright.async_api import async_playwright

import price_watch
from catalog import CATEGORIES
from price_watch import (
    BLOCKED,
    READ,
    UNREADABLE,
    Adapter,
    Observation,
    Product,
    Want,
    adapter_for,
    amazon_location_is_uk,
    amazon_read_url,
    availability_state,
    card_matches,
    card_price,
    choose_product,
    configuration_matches,
    confirm_changes,
    fallback_is_better,
    first_price,
    mark_fallback,
    needs_fallback,
    parse_args,
    parse_money,
    probe_site,
    products_from_jsonld,
    read_css,
    read_jsonld,
    read_listing_cards,
    read_stock,
    read_variant_cards,
    oura_product,
    set_amazon_uk_location,
    report,
    same_reading,
    stock_label,
    wants,
)

FIXTURES = HERE / "fixtures"


class _Browser:
    async def close(self) -> None:
        return None


class _BrowserType:
    def __init__(self) -> None:
        self.launches = 0

    async def launch(self, headless: bool = True) -> _Browser:
        self.launches += 1
        return _Browser()


class _Playwright:
    def __init__(self) -> None:
        self.chromium = _BrowserType()
        self.firefox = _BrowserType()


def make_want(**overrides: Any) -> Want:
    values: dict[str, Any] = dict(
        row_id="epson-et-2951",
        category="printers",
        brand="Epson",
        model="EcoTank ET-2951",
        kind="price",
        expected=239.99,
        source="epson_et2951",
        source_name="Epson UK",
        url="https://www.epson.co.uk/et-2951",
        shop="",
    )
    values.update(overrides)
    return Want(**values)


class FixtureTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(headless=True)

    async def asyncTearDown(self) -> None:
        await self.browser.close()
        await self.playwright.stop()

    async def open_fixture(self, name: str) -> Any:
        page = await self.browser.new_page()
        await page.goto((FIXTURES / name).as_uri())
        return page

    async def test_single_product_jsonld(self) -> None:
        page = await self.open_fixture("single.html")
        try:
            products = await read_jsonld(page)
        finally:
            await page.close()
        self.assertEqual(len(products), 1)
        product, why = choose_product(products, make_want(), Adapter(), True)
        self.assertEqual(why, "")
        assert product is not None
        self.assertEqual((product.name, product.price, product.currency), (
            "EcoTank ET-2951", 239.99, "GBP",
        ))
        self.assertIn("InStock", product.availability)

    async def test_jsonld_match_picks_the_recorded_product(self) -> None:
        page = await self.open_fixture("graph.html")
        try:
            products = await read_jsonld(page)
        finally:
            await page.close()
        self.assertEqual(len(products), 2)
        product, why = choose_product(
            products, make_want(), Adapter(match="ET-2951"), False
        )
        self.assertEqual(why, "")
        assert product is not None
        self.assertEqual(product.price, 239.99)

    async def test_css_is_the_fallback(self) -> None:
        page = await self.open_fixture("css.html")
        try:
            products = await read_jsonld(page)
            values = await read_css(page, (".product-price",))
        finally:
            await page.close()
        self.assertEqual(products, [])
        self.assertEqual(first_price(values), (189.99, "GBP"))

    async def test_aqara_css_fallback_reads_the_current_discount(self) -> None:
        page = await self.open_fixture("aqara-sale.html")
        try:
            want = make_want(
                url="https://www.aqara-shop.co.uk/product/aqara-camera-e1/"
            )
            values = await read_css(page, adapter_for(want).css)
        finally:
            await page.close()
        self.assertEqual(first_price(values), (48.98, "GBP"))

    async def test_amazon_outside_the_uk_sets_a_uk_postcode_and_gbp(self) -> None:
        page = await self.open_fixture("amazon-us-location.html")
        try:
            changed = await set_amazon_uk_location(page, 5000)
            location = await page.locator(
                "#nav-global-location-popover-link"
            ).inner_text()
            cookies = {
                cookie["name"]: cookie["value"]
                for cookie in await page.context.cookies()
            }
        finally:
            await page.close()
        self.assertTrue(changed)
        self.assertIn("London EC4N8AF", location)
        self.assertEqual(cookies.get("i18n-prefs"), "GBP")
        self.assertTrue(amazon_location_is_uk("Deliver to Birmingham B46"))
        self.assertFalse(amazon_location_is_uk("Deliver to United States"))

    def test_amazon_probe_drops_the_associates_tag(self) -> None:
        self.assertEqual(
            amazon_read_url(
                "https://www.amazon.co.uk/dp/B0G62K1Y6C?tag=subfreeuk-21"
            ),
            "https://www.amazon.co.uk/dp/B0G62K1Y6C",
        )
        self.assertEqual(
            amazon_read_url("https://www.amazon.co.uk/dp/X?th=1&tag=subfreeuk-21"),
            "https://www.amazon.co.uk/dp/X?th=1",
        )
        self.assertEqual(
            amazon_read_url("https://www.amazon.com/dp/X?tag=subfreeuk-21"),
            "https://www.amazon.com/dp/X?tag=subfreeuk-21",
        )

    async def test_no_numeric_price_is_unreadable(self) -> None:
        page = await self.open_fixture("unreadable.html")
        try:
            values = await read_css(page, (".product-price",))
        finally:
            await page.close()
        self.assertIsNone(first_price(values))

    async def test_aggregate_offer_reads_low_price(self) -> None:
        page = await self.open_fixture("aggregate.html")
        try:
            products = await read_jsonld(page)
        finally:
            await page.close()
        self.assertEqual(len(products), 1)
        self.assertEqual(products[0].price, 399.00)
        self.assertEqual(products[0].currency, "GBP")

    def test_oura_api_reads_gbp_and_rejects_usd(self) -> None:
        payload = {
            "data": {"content": {"product": {
                "productKey": "OuraRing5Silver",
                "title": "Oura Ring 5 - Silver",
                "price": {"amount": 399, "currencyCode": "GBP"},
                "displayPrice": {
                    "price": {"amount": 349, "currencyCode": "GBP"}
                },
            }}}
        }
        product = oura_product(payload, "OuraRing5Silver")
        assert product is not None
        self.assertEqual(
            (product.name, product.price, product.currency),
            ("Oura Ring 5 - Silver", 349.0, "GBP"),
        )
        usd = {
            "data": {"content": {"product": {
                "productKey": "OuraRing5Silver",
                "title": "Oura Ring 5 - Silver",
                "price": {"amount": 399, "currencyCode": "USD"},
                "displayPrice": {
                    "price": {"amount": 399, "currencyCode": "USD"}
                },
            }}}
        }
        self.assertIsNone(oura_product(usd, "OuraRing5Silver"))

    def test_price_parser_handles_a_grouped_price(self) -> None:
        self.assertEqual(parse_money("£1,234.56"), (1234.56, "GBP"))
        self.assertEqual(parse_money("from 239.99"), (239.99, ""))
        self.assertIsNone(parse_money("Price on request"))

    def test_availability_reads_schema_names(self) -> None:
        self.assertFalse(availability_state("https://schema.org/OutOfStock"))
        self.assertTrue(availability_state("https://schema.org/InStock"))
        self.assertIsNone(availability_state(""))

    def test_product_availability_is_a_fallback(self) -> None:
        products = products_from_jsonld([
            '{"@type":"Product","name":"X",'
            '"availability":"https://schema.org/OutOfStock",'
            '"offers":{"price":"10.00","priceCurrency":"GBP"}}'
        ])
        self.assertEqual(products[0].availability, "https://schema.org/OutOfStock")

    def test_stock_changes_belong_to_every_reading(self) -> None:
        offer = Observation(
            want=make_want(kind="offer", shop="Argos"),
            status=READ, observed=239.99, available=True,
        )
        self.assertTrue(offer.changed)
        price = Observation(
            want=make_want(in_stock=False), status=READ, observed=239.99,
            available=True,
        )
        self.assertTrue(price.changed)
        unknown = Observation(
            want=make_want(kind="offer", shop="Argos", in_stock=False),
            status=READ, observed=239.99, available=None,
        )
        self.assertFalse(unknown.changed)

    def test_a_review_price_is_not_a_live_probe(self) -> None:
        self.assertNotIn("cc_blink_gen2", {want.source for want in wants()})

    def test_every_recorded_figure_has_an_adapter(self) -> None:
        for want in wants():
            adapter = adapter_for(want)
            self.assertTrue(adapter.css or adapter.match, want.source)

    def test_all_six_categories_are_covered(self) -> None:
        self.assertEqual(
            {want.category for want in wants()},
            {str(cat["slug"]) for cat in CATEGORIES},
        )

    def test_listing_rows_get_their_own_product_match(self) -> None:
        want = next(item for item in wants() if item.row_id == "reo-wifi")
        self.assertEqual(adapter_for(want).match, "Reolink Video Doorbell WiFi")
        weenect = next(item for item in wants() if item.row_id == "weenect-xt")
        self.assertEqual(adapter_for(weenect).match, "GPS dog tracker")

    def test_amazon_uses_the_host_css_without_a_source_override(self) -> None:
        want = next(item for item in wants() if item.source == "amz_blink")
        self.assertEqual(
            adapter_for(want).css,
            (
                "#corePrice_feature_div .a-price .a-offscreen",
                "#tp_price_block_total_price_ww .a-offscreen",
            ),
        )

    async def test_amazon_stock_is_read_from_the_availability_area(self) -> None:
        page = await self.open_fixture("stock-amazon.html")
        try:
            rule = adapter_for(make_want(url="https://www.amazon.co.uk/dp/X")).stock
            assert rule is not None
            self.assertIs(await read_stock(page, rule), True)
        finally:
            await page.close()

    async def test_argos_stock_negative_message_beats_the_button(self) -> None:
        page = await self.open_fixture("stock-argos.html")
        try:
            rule = adapter_for(make_want(url="https://www.argos.co.uk/product/1")).stock
            assert rule is not None
            self.assertIs(await read_stock(page, rule), False)
        finally:
            await page.close()

    async def test_currys_stock_is_read_from_the_status_area(self) -> None:
        page = await self.open_fixture("stock-currys.html")
        try:
            rule = adapter_for(
                make_want(url="https://www.currys.co.uk/products/x.html")
            ).stock
            assert rule is not None
            self.assertIs(await read_stock(page, rule), True)
        finally:
            await page.close()

    async def test_stock_ignores_a_related_products_out_of_stock_text(self) -> None:
        page = await self.open_fixture("stock-ambiguous.html")
        try:
            rule = adapter_for(
                make_want(url="https://www.currys.co.uk/products/x.html")
            ).stock
            assert rule is not None
            self.assertIsNone(await read_stock(page, rule))
        finally:
            await page.close()

    async def test_conflicting_stock_signals_read_as_out_of_stock(self) -> None:
        page = await self.open_fixture("stock-conflict.html")
        try:
            rule = adapter_for(make_want(url="https://www.amazon.co.uk/dp/X")).stock
            assert rule is not None
            self.assertIs(await read_stock(page, rule), False)
        finally:
            await page.close()

    def test_a_second_read_must_match_price_and_stock(self) -> None:
        first = Observation(
            want=make_want(kind="offer", shop="Argos"),
            status=READ, observed=239.99, available=False,
        )
        same = Observation(
            want=first.want, status=READ, observed=239.99, available=False
        )
        price_moved = Observation(
            want=first.want, status=READ, observed=249.99, available=False
        )
        stock_moved = Observation(
            want=first.want, status=READ, observed=239.99, available=True
        )
        self.assertTrue(same_reading(first, same))
        self.assertFalse(same_reading(first, price_moved))
        self.assertFalse(same_reading(first, stock_moved))

    async def test_listing_cards_read_the_named_product(self) -> None:
        page = await self.open_fixture("listing.html")
        try:
            cards = await read_listing_cards(page, (".product-card",))
        finally:
            await page.close()
        self.assertEqual(len(cards), 4)
        rlc = make_want(
            row_id="reo-rlc820a", source="reo_store", model="RLC-820A"
        )
        self.assertEqual(
            [
                card
                for card in cards
                if card_matches(rlc, Adapter(match="RLC-820A"), card)
            ],
            [cards[0]],
        )
        self.assertEqual(card_price(cards[0]), 63.99)
        wifi = make_want(
            row_id="reo-wifi", source="reo_store", model="Video Doorbell WiFi"
        )
        self.assertEqual(
            [
                card
                for card in cards
                if card_matches(
                    wifi, Adapter(match="Reolink Video Doorbell WiFi"), card
                )
            ],
            [cards[1]],
        )
        self.assertEqual(card_price(cards[1]), 82.49)
        bundle = cards[2]
        self.assertIn("4 Cameras", bundle)
        self.assertEqual(card_price(bundle), 219.79)
        self.assertFalse(card_matches(rlc, Adapter(match="RLC-820A"), bundle))

    async def test_a_variant_page_is_read_by_its_label(self) -> None:
        cases = (
            ("variants.html", "reo-arguspt", 111.99),
            ("variants-single.html", "reo-altas", 139.99),
        )
        for fixture, row_id, price in cases:
            with self.subTest(fixture=fixture):
                page = await self.open_fixture(fixture)
                try:
                    cards = await read_variant_cards(page)
                finally:
                    await page.close()
                want = next(item for item in wants() if item.row_id == row_id)
                hits = [
                    card
                    for card in cards
                    if card_matches(want, adapter_for(want), card)
                ]
                self.assertEqual(len(hits), 1)
                self.assertEqual(card_price(hits[0]), price)

    async def test_a_jsonld_kit_price_does_not_replace_the_variant_card(self) -> None:
        page = await self.open_fixture("variants-single.html")
        try:
            products = await read_jsonld(page)
        finally:
            await page.close()
        self.assertEqual(
            [(product.name, product.price) for product in products],
            [("Altas PT Ultra", 319.99)],
        )
        want = make_want(
            row_id="reo-altas",
            source="reo_altas",
            model="Altas PT Ultra",
            expected=139.99,
            url=(FIXTURES / "variants-single.html").as_uri(),
        )
        observations = await probe_site(
            self.browser, "reo_altas", [want], asyncio.Semaphore(1), 20000
        )
        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0].status, READ)
        self.assertEqual(observations[0].observed, 139.99)
        self.assertEqual(observations[0].method, "variant card")

    def test_a_two_cam_kit_is_not_one_unit(self) -> None:
        argus = make_want(
            row_id="reo-arguspt", source="reo_store", model="Argus PT Ultra"
        )
        adapter = Adapter(match="Argus PT Ultra 4K Color Night Vision")
        kit = (
            "£100.00 OFF Argus PT Ultra 4K Color Night Vision 2-Cam Kit (White) "
            "with Home Hub £259.99"
        )
        single = (
            "Argus PT Ultra 4K Color Night Vision 1 Camera (White) £119.99"
        )
        self.assertFalse(card_matches(argus, adapter, kit))
        self.assertTrue(card_matches(argus, adapter, single))

    async def test_a_zoom_feature_is_not_a_bundle(self) -> None:
        page = await self.open_fixture("listing-zoom.html")
        try:
            cards = await read_listing_cards(page, (".product-card",))
        finally:
            await page.close()
        self.assertEqual(len(cards), 2)
        zoom, bundle = cards
        self.assertIn("3x optical zoom", zoom)
        rlc = make_want(
            row_id="reo-rlc820a", source="reo_store", model="RLC-820A"
        )
        self.assertTrue(card_matches(rlc, Adapter(match="RLC-820A"), zoom))
        self.assertEqual(card_price(zoom), 69.99)
        self.assertFalse(card_matches(rlc, Adapter(match="RLC-820A"), bundle))

    def test_a_blocked_page_retries_in_the_fallback_browser(self) -> None:
        blocked = Observation(want=make_want(), status=BLOCKED, detail="HTTP 403")
        read = Observation(
            want=make_want(), status=READ, observed=239.99, method="JSON-LD"
        )
        self.assertTrue(needs_fallback([blocked]))
        self.assertFalse(needs_fallback([read]))
        self.assertTrue(fallback_is_better([blocked], [read]))
        self.assertFalse(fallback_is_better([read], [read]))
        self.assertEqual(mark_fallback([read])[0].method, "JSON-LD (Firefox)")
        self.assertEqual(mark_fallback([blocked])[0].method, "")

    def test_the_fallback_is_opt_out_for_the_runner(self) -> None:
        self.assertFalse(parse_args([]).no_fallback)
        self.assertTrue(parse_args(["--no-fallback"]).no_fallback)

    def test_apply_is_opt_in(self) -> None:
        self.assertFalse(parse_args([]).apply)
        self.assertTrue(parse_args(["--apply"]).apply)

    def test_a_css_page_has_to_name_the_offer_configuration(self) -> None:
        samsung = make_want(
            source="amz_samsung",
            configuration="Titanium Black, size 7",
        )
        self.assertTrue(
            configuration_matches(
                samsung,
                "Samsung Galaxy Ring, Size 7, Titanium Black, 2 Year Warranty",
            )
        )
        self.assertFalse(
            configuration_matches(
                samsung,
                "Samsung Galaxy Ring, Size 8, Titanium Black, 2 Year Warranty",
            )
        )
        self.assertTrue(configuration_matches(make_want(configuration="as listed"), "anything"))

    def test_listing_card_needs_the_exact_model(self) -> None:
        hp = make_want(
            row_id="hp-envy-6520e", source="hp_envy6520e", model="Envy 6520e"
        )
        self.assertFalse(
            card_matches(
                hp,
                Adapter(match="6520e"),
                "HP Envy 6520 All-in-One Wireless Colour Printer £115.00",
            )
        )

    def test_a_listing_product_still_needs_its_name(self) -> None:
        product, why = choose_product(
            [Product("Envy 6530e", 89.99, "GBP")],
            make_want(source="hp_envy6520e", model="Envy 6520e"),
            Adapter(match="6520e"),
            False,
        )
        self.assertIsNone(product)
        self.assertIn("no product matches", why)

    def test_report_names_a_change_and_an_unreadable_page(self) -> None:
        changed = Observation(
            want=make_want(),
            status=READ,
            observed=249.99,
            method="JSON-LD",
        )
        blocked = Observation(
            want=make_want(row_id="canon-pixma-g3590", model="PIXMA G3590"),
            status=BLOCKED,
            detail="HTTP 403",
        )
        text = report(
            [changed, blocked], datetime(2026, 11, 16, 8, 30, tzinfo=timezone.utc)
        )
        self.assertIn("<!-- price-watch changed=1 unreadable=1 -->", text)
        self.assertIn("1 read, 1 changed", text)
        self.assertIn("### Changed", text)
        self.assertIn("£249.99", text)
        self.assertIn("+£10.00", text)
        self.assertIn("HTTP 403", text)
        self.assertIn("Prices were not edited.", text)

    def test_report_names_a_stock_change(self) -> None:
        gone = Observation(
            want=make_want(kind="offer", shop="Currys", in_stock=True),
            status=READ,
            observed=239.99,
            method="JSON-LD",
            available=False,
        )
        text = report(
            [gone], datetime(2026, 11, 16, 8, 30, tzinfo=timezone.utc)
        )
        self.assertIn("out of stock", text)
        self.assertIn("£0.00", text)
        self.assertEqual(stock_label(gone), "out of stock")


class ConfirmRetryTests(unittest.IsolatedAsyncioTestCase):
    """A page that will not load is not a second opinion on the price."""

    async def confirm(self, reads: list[list[Observation]]) -> tuple[set, int]:
        first = Observation(
            want=make_want(),
            status=READ,
            observed=239.99,
            method="JSON-LD",
            available=True,
        )
        calls: list[int] = []

        async def probe(browser: Any, source: str, site_wants: Any, semaphore: Any, timeout: int) -> list[Observation]:
            calls.append(1)
            return reads[len(calls) - 1] if len(calls) <= len(reads) else []

        with mock.patch.object(price_watch, "probe_site", probe):
            confirmed = await confirm_changes(_Playwright(), [first], parse_args([]))
        return confirmed, len(calls)

    def blind(self) -> Observation:
        return Observation(
            want=make_want(), status=UNREADABLE, detail="no readable price"
        )

    async def test_a_second_read_that_fails_is_retried(self) -> None:
        again = Observation(
            want=make_want(),
            status=READ,
            observed=239.99,
            method="CSS",
            available=True,
        )

        confirmed, calls = await self.confirm([[self.blind()], [again]])

        self.assertEqual(calls, 2)
        self.assertEqual(confirmed, {("epson-et-2951", "epson_et2951", "price")})

    async def test_a_second_read_that_disagrees_is_not_retried(self) -> None:
        other = Observation(
            want=make_want(),
            status=READ,
            observed=249.99,
            method="CSS",
            available=True,
        )

        confirmed, calls = await self.confirm([[other]])

        self.assertEqual(calls, 1)
        self.assertEqual(confirmed, set())

    async def test_a_retry_that_fails_again_confirms_nothing(self) -> None:
        confirmed, calls = await self.confirm(
            [[self.blind()], [self.blind()]]
        )

        self.assertEqual(calls, 2)
        self.assertEqual(confirmed, set())


class AcceptanceTests(unittest.TestCase):
    """The accepted refusals file is read at the boundary and named when wrong."""

    def written(self, folder: str, payload: object) -> Path:
        path = Path(folder) / "price_refusals.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_an_accepted_refusal_is_read(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = self.written(folder, {"accepted": [{
                "row": "oura-4",
                "kind": "offer",
                "source": "argos_oura4",
                "status": "blocked",
            }]})
            got = price_watch.acceptances(path)

        self.assertEqual(
            got,
            (price_watch.Acceptance("oura-4", "offer", "argos_oura4", "blocked"),),
        )

    def test_no_file_accepts_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "price_refusals.json"
            self.assertEqual(price_watch.acceptances(path), ())

    def test_a_read_cannot_be_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = self.written(folder, {"accepted": [{
                "row": "oura-4",
                "kind": "offer",
                "source": "argos_oura4",
                "status": "read",
            }]})
            with self.assertRaises(ValueError) as caught:
                price_watch.acceptances(path)

        self.assertEqual(
            str(caught.exception),
            "price_refusals.json entry 1 status 'read' cannot be accepted",
        )


if __name__ == "__main__":
    unittest.main()
