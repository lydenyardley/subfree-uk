#!/usr/bin/env python3
"""Read the price behind every recorded row and offer, without changing data.

The weekly workflow runs this on Monday. It opens each source in Chromium,
reads the product's JSON-LD offer first, then falls back to the source's CSS
selectors. On local runs, pages Chromium cannot read are retried in Firefox,
because some retailers block Chromium's browser fingerprint. The weekly
workflow opts out of that retry because the runner's network is blocked before
the browser matters. Google's consent interstitial is rejected before the
product is read. A changed price, a bot wall, a dead page and a page whose
price cannot be identified are all reported.

With `--apply`, a clean read is written to `build/price_ledger.json`; a changed
price is written only after a second read returns the same figure. A second read
that could not read the page is not a disagreement, so it is retried once. The ledger
is applied over `rows.py` at build time, so the authored source and
configuration stay hand-written and a stale ledger entry fails by name.

The comparison is against the recorded figure, not against a scraped figure
from last week. That keeps the report meaningful after a human edits the data:
the next run compares the live page with what the page now publishes.

With `--coverage`, it compares every wanted price and offer with its ledger
check date. The weekly report and local refresh both use that check, so a run
that read only part of the list cannot pass as healthy. A figure whose page was
attempted and failed is reported with the day of that attempt, rather than as a
price nobody has checked. A refusal by the shop keeps failing until a person
accepts it in `price_refusals.json`, because a wall worth living with and one
worth working around look the same to the probe.

    python build/price_watch.py
    python build/price_watch.py --category printers
    python build/price_watch.py --source epson_et2951
    python build/price_watch.py --concurrency 2
    python build/price_watch.py --coverage
    xvfb-run -a python build/price_watch.py --headed

Exit status is 0 when a report was produced, even when prices changed or pages
were unreadable. `--coverage` exits 1 when an entry is stale, missing, or was
reached and still gave no price. A shop that refuses the page fails until that
refusal is accepted in `price_refusals.json` and passes after that, as an
external link check treats a 403 it has already listed. A browser that cannot
start, or a crash while assembling the report, exits non-zero.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import parse_qsl, urlencode, urlparse, urlsplit, urlunsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from catalog import CATEGORIES
from ledger import BlindReading, Failure, Ledger, Reading, write as write_ledger

import rows


READ = "read"
BLOCKED = "blocked"
DEAD = "dead"
ERROR = "error"
UNREADABLE = "unreadable"
AMBIGUOUS = "ambiguous"
FALLBACK_STATUSES = {BLOCKED, UNREADABLE, AMBIGUOUS, ERROR}

# A weekly probe that misses a source leaves that entry's ledger date behind.
# Seven days is one missed run, not a tolerance for an old price.
COVERAGE_DAYS = 7
REFUSALS_PATH = HERE / "price_refusals.json"
ACCEPTABLE_STATUSES = FALLBACK_STATUSES | {DEAD}

# The pages that list more than one product, where the recorded row is one of
# them. A card must be matched there; one CSS price on the page could belong to
# a neighbour. A product page with one recorded row and one price is safe to
# read with CSS when it has no JSON-LD.
LISTING_SOURCES = {
    "reo_store",
}

# A product page whose URL opens whichever variant the server picked. Reolink
# renders that kit as the current selection, puts the other in a box beside it,
# and repeats the choice in its JSON-LD, so the price has to come from the card
# that names the row. All three Reolink camera rows come from this template.
# The cards carry no stock line, so these rows record no stock state.
VARIANT_SOURCES = {
    "reo_argus",
    "reo_arguspt",
    "reo_altas",
}

# The Blink Gen 2 last price is a review citation, not a live shop page.
PRICE_WATCH_SKIP = {"cc_blink_gen2"}

# The cards on pages without JSON-LD. The card text holds the name the row is
# matched on and the current and crossed-out prices in that order.
LISTING_CSS: dict[str, tuple[str, ...]] = {
    "reo_store": ("[class*='product-details']",),
}

# The name a card or a JSON-LD product must carry to be the row's. A single
# product page needs no name yet, while a page holding several products or
# variants does. These are the shortest strings that pick the right one.
ROW_MATCH: dict[str, dict[str, str]] = {
    "reo_argus": {"reo-argus4": "1 Camera (White) + 1 Solar Panel 2 (White)"},
    "reo_arguspt": {"reo-arguspt": "1 Camera (Wi-Fi 6, White) + 1 Solar Panel (Black)"},
    "reo_altas": {"reo-altas": "1 Camera (White) + 1 Solar Panel 2 (White)"},
    "reo_store": {
        "reo-wifi": "Reolink Video Doorbell WiFi",
        "reo-poe": "Reolink Video Doorbell PoE",
    },
    "weenect_xt": {"weenect-xt": "GPS dog tracker"},
}

# Oura picks the price currency from the visitor's country, so a probe outside
# the UK gets USD on the rendered page and a US cart without the UK sale. Its
# own commerce API accepts an explicit UK region and currency, and applying the
# UK store's promotion to the cart makes displayPrice return the price the UK
# page shows. This maps the recorded source to the product key that API
# publishes and, where the UK page is on sale, its promotion code.
OURA_PRODUCTS: dict[str, str] = {
    "oura_store4": "OuraRing4Silver",
    "oura_store5": "OuraRing5Silver",
}
OURA_PROMOTIONS: dict[str, str] = {
    "oura_store4": "primeday_fy27_EMEA",
}
OURA_QUERY = """
  query Product($productKey: String!, $region: String, $currency: String, $cartId: String) {
    content(region: $region, currency: $currency) {
      product(productKey: $productKey) {
        productKey
        title
        price { amount currencyCode }
        displayPrice(cartId: $cartId) { price { amount currencyCode } }
      }
    }
  }
"""
OURA_PROMOTION = """
  mutation SavePromotion($cartId: String, $promotionCode: String!) {
    cartSavePromotion(cartId: $cartId, promotionCode: $promotionCode) {
      cartId
      resultCategory
      errorCode
      invalidReason
    }
  }
"""

# CSS is the fallback for pages without a usable Product offer. Host defaults
# cover the shop platforms. The last three selectors are generic metadata that
# many shops emit even when they publish no JSON-LD.
DEFAULT_CSS: tuple[str, ...] = (
    'meta[property="product:price:amount"]',
    "[itemprop='price']",
    "[data-price]",
    ".price",
)

CSS_BY_HOST: dict[str, tuple[str, ...]] = {
    "en-uk.ring.com": (".product__price", ".price", "[data-product-price]"),
    "store.google.com": (
        "[data-component-name='pricing_price_base']",
        "[data-test='price']",
        "[data-testid='price']",
        ".price",
    ),
    "www.eufy.com": ("[data-product-price]", ".price"),
    "www.anker.com": ("[data-product-price]", ".price"),
    "store.reolink.com": (".product-price", ".price"),
    "reolink.com": (".product-price", ".price"),
    "uk.store.tapo.com": (".product__price", ".price"),
    "www.arlo.com": (".product-price", ".price"),
    "www.easygates.co.uk": (".product-price", ".price"),
    "www.aqara-shop.co.uk": (
        ".price ins .woocommerce-Price-amount",
        ".price .woocommerce-Price-amount",
    ),
    "www.amazon.co.uk": (
        "#corePrice_feature_div .a-price .a-offscreen",
        "#tp_price_block_total_price_ww .a-offscreen",
    ),
    "www.chesterdigitalsupplies.co.uk": (".product-price", ".price"),
    "www.ertech.co.uk": (".product-price", ".price"),
    "eaglesecuritysolutions.co.uk": (".product-price", ".price"),
    "www.argos.co.uk": ("[data-testid='product-price']", ".product-price"),
    "www.ultrahuman.com": (".product-price", ".price"),
    "www.currys.co.uk": ("[data-testid='product-price']", ".product-price"),
    "uk.amazfit.com": (".product__price", ".price"),
    "www.epson.co.uk": (".product-price", ".price"),
    "www.canon.co.uk": (".product-price", ".price"),
    "store.brother.co.uk": (".product-price", ".price"),
    "www.ryman.co.uk": ("[itemprop='price']", ".price"),
    "www.hp.com": ("[data-testid='product-price']", ".price"),
    "www.pitpat.com": ("ins .woocommerce-Price-amount", ".shop-product-price"),
    "www.pawva.co.uk": (".product-price", ".price"),
    "tractive.com": (".product-price", ".price"),
    "www.weenect.com": (".product-price", ".price"),
    "www.pawfit.com": (".product-price", ".price"),
    "www.apple.com": ("[data-automation='price']", ".rf-buy__price"),
    "www.mamasandpapas.com": (".product-price", ".price"),
    "www.philips.co.uk": (".product-price", ".price"),
    "nanituk.co.uk": (".product__price", ".price"),
    "owletbabycare.co.uk": (".product__price", ".price"),
}


@dataclass(frozen=True)
class StockRule:
    """The scoped page evidence that says whether a product can be bought."""

    containers: tuple[str, ...] = ()
    positive: tuple[str, ...] = ()
    negative: tuple[str, ...] = ()
    actions: tuple[str, ...] = ()


# The shops that put stock only in rendered markup. Each rule reads a product
# area, never the page body: a recommendation saying "Out of stock" must not
# mark the product itself unavailable.
STOCK_BY_HOST: dict[str, StockRule] = {
    "www.amazon.co.uk": StockRule(
        containers=("#availability", "#outOfStock", "#availability_feature_div"),
        positive=("in stock", "available to order"),
        negative=(
            "currently unavailable",
            "out of stock",
            "temporarily out of stock",
            "sold out",
        ),
        actions=("#add-to-cart-button", "#buy-now-button"),
    ),
    "www.argos.co.uk": StockRule(
        containers=(
            "[data-testid='availability-message']",
            "[data-testid*='availability']",
            "[data-testid*='stock']",
        ),
        positive=(
            "in stock",
            "available for delivery",
            "available for collection",
            "available to order",
        ),
        negative=("out of stock", "sold out", "not available", "currently unavailable"),
        actions=(
            "button[data-testid*='add-to-trolley']",
            "button[data-testid*='add-to-basket']",
        ),
    ),
    "www.currys.co.uk": StockRule(
        containers=(
            "[data-testid*='stock']",
            "[data-testid*='availability']",
            ".stock-status",
            ".availability",
        ),
        positive=(
            "in stock",
            "available for delivery",
            "available for collection",
            "available to order",
        ),
        negative=("out of stock", "sold out", "not available", "currently unavailable"),
        actions=(
            "button[data-testid*='addToCart']",
            "button[data-testid*='add-to-cart']",
        ),
    ),
}

MONEY = re.compile(
    r"(?<![\d.])(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)(?![\d.])"
)
CARD_PRICE = re.compile(
    r"£\s*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)"
)
# A bundle card names a quantity of the product itself with a count above one.
# The recorded price is for one unit, so "4 Cameras" and "2-Cam Kit" are a
# different product. A bare multiplier is not a bundle: "3x optical zoom" is a
# feature of one camera.
CARD_PACK = re.compile(
    r"\b(\d+)[\s-]*(?:x\s+)?(?:cameras?|cams?|packs?|units?|kits?)\b", re.IGNORECASE
)
CURRENCY = {
    "£": "GBP",
    "GBP": "GBP",
    "€": "EUR",
    "EUR": "EUR",
    "$": "USD",
    "USD": "USD",
}
SOFT_ERROR = re.compile(
    r"page not found|something went wrong|access denied|just a moment|captcha|"
    r"enter the characters you see below|not a robot|verify you are human|"
    r"unusual traffic|automated access",
    re.IGNORECASE,
)
PRODUCT_TYPES = {
    "Product",
    "ProductGroup",
    "IndividualProduct",
    "ProductModel",
}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36"
)
AMAZON_UK_HOST = "www.amazon.co.uk"
AMAZON_UK_POSTCODE = "EC4N 8AF"
AMAZON_UK_LOCATION = re.compile(
    r"\bunited kingdom\b|"
    r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b|"
    r"\b[A-Z]{1,2}\d[A-Z\d]?\b",
    re.IGNORECASE,
)



@dataclass(frozen=True)
class Adapter:
    """How one source is read after JSON-LD has been tried."""

    match: str = ""
    css: tuple[str, ...] = DEFAULT_CSS
    stock: StockRule | None = None


@dataclass(frozen=True)
class Want:
    """One recorded figure that a source page should still publish."""

    row_id: str
    category: str
    brand: str
    model: str
    kind: str
    expected: float
    source: str
    source_name: str
    url: str
    shop: str = ""
    configuration: str = ""
    base: float = 0.0
    in_stock: bool | None = None

    @property
    def label(self) -> str:
        if self.kind == "offer":
            return f"{self.brand} {self.model} ({self.shop} offer)"
        return f"{self.brand} {self.model}"


@dataclass(frozen=True)
class Product:
    name: str
    price: float
    currency: str
    availability: str = ""


@dataclass(frozen=True)
class Observation:
    want: Want
    status: str
    observed: float | None = None
    method: str = ""
    detail: str = ""
    available: bool | None = None

    @property
    def changed(self) -> bool:
        if self.status != READ or self.observed is None:
            return False
        price_moved = abs(self.observed - self.want.expected) >= 0.005
        stock_moved = (
            self.available is not None
            and self.available != self.want.in_stock
        )
        return price_moved or stock_moved


@dataclass(frozen=True)
class Acceptance:
    """A refusal a person has accepted, so coverage reports it without failing."""

    row_id: str
    kind: str
    source: str
    status: str


def acceptances(path: Path = REFUSALS_PATH) -> tuple[Acceptance, ...]:
    """The refusals a person has accepted, naming a malformed entry."""
    if not path.exists():
        return ()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError(f"{path.name} is not readable JSON: {error}") from error
    entries = raw.get("accepted") if isinstance(raw, Mapping) else None
    if not isinstance(entries, list):
        raise ValueError(f"{path.name} has no accepted list")
    out = []
    for number, entry in enumerate(entries, start=1):
        if not isinstance(entry, Mapping):
            raise ValueError(f"{path.name} entry {number} is not an object")
        fields: dict[str, str] = {}
        for name in ("row", "kind", "source", "status"):
            value = entry.get(name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{path.name} entry {number} has no {name}")
            fields[name] = value.strip()
        if fields["kind"] not in ("price", "offer"):
            raise ValueError(
                f"{path.name} entry {number} kind {fields['kind']!r} "
                "is not price or offer"
            )
        if fields["status"] not in ACCEPTABLE_STATUSES:
            raise ValueError(
                f"{path.name} entry {number} status {fields['status']!r} "
                "cannot be accepted"
            )
        out.append(
            Acceptance(
                row_id=fields["row"],
                kind=fields["kind"],
                source=fields["source"],
                status=fields["status"],
            )
        )
    return tuple(out)


@dataclass(frozen=True)
class CoverageEntry:
    """One wanted figure, its last check, and its last failed read."""

    want: Want
    checked: str | None
    age: int | None
    fresh: bool
    failure: Failure | None = None
    accepted: bool = False

    @property
    def failed(self) -> bool:
        """Whether the latest attempt inside the window produced no price."""
        return self.failure is not None

    @property
    def refused(self) -> bool:
        """Whether the shop itself refused the page, as it may refuse a link."""
        return self.failure is not None and self.failure.status == BLOCKED

    @property
    def unreadable(self) -> bool:
        """Whether a page we reached could not be turned into a price."""
        return self.failed and not self.refused

    @property
    def unaccepted(self) -> bool:
        """Whether the shop refused and nobody has accepted that refusal."""
        return self.refused and not self.accepted


@dataclass(frozen=True)
class Coverage:
    """Every wanted figure, measured against the ledger's own check dates."""

    entries: tuple[CoverageEntry, ...]
    days: int
    orphans: tuple[Acceptance, ...] = ()

    @property
    def total(self) -> int:
        return len(self.entries)

    @property
    def fresh_count(self) -> int:
        return sum(entry.fresh for entry in self.entries)

    @property
    def unaccepted_count(self) -> int:
        return sum(entry.unaccepted for entry in self.entries)

    @property
    def accepted_count(self) -> int:
        return sum(entry.refused and entry.accepted for entry in self.entries)

    @property
    def unreadable_count(self) -> int:
        return sum(entry.unreadable for entry in self.entries)

    @property
    def stale_count(self) -> int:
        return sum(
            entry.checked is not None and not entry.fresh and not entry.failed
            for entry in self.entries
        )

    @property
    def missing_count(self) -> int:
        return sum(
            entry.checked is None and not entry.failed
            for entry in self.entries
        )

    @property
    def healthy(self) -> bool:
        """Whether every price is verified, or refused by a shop we already met."""
        return all(
            entry.fresh or (entry.refused and entry.accepted)
            for entry in self.entries
        )

    def summary(self) -> str:
        if not self.total:
            return "No wanted prices or offers."
        percent = round(100 * self.fresh_count / self.total)
        text = (
            f"{self.fresh_count} of {self.total} wanted prices and offers "
            f"were checked within {self.days} days ({percent}%)."
        )
        parts = []
        if self.unaccepted_count:
            parts.append(
                plural(
                    self.unaccepted_count,
                    "unaccepted refusal",
                    "unaccepted refusals",
                )
            )
        if self.accepted_count:
            parts.append(
                plural(self.accepted_count, "accepted refusal", "accepted refusals")
            )
        if self.unreadable_count:
            parts.append(
                plural(
                    self.unreadable_count,
                    "source could not be read",
                    "sources could not be read",
                )
            )
        if self.stale_count:
            parts.append(plural(self.stale_count, "stale price", "stale prices"))
        if self.missing_count:
            parts.append(plural(self.missing_count, "missing price", "missing prices"))
        if parts:
            text += " " + joined(parts) + "."
        return text


def money(value: float) -> str:
    return f"£{value:,.2f}"


def plural(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else (many or one + 's')}"


def joined(parts: Sequence[str]) -> str:
    """Join parts as one English list, as in "a", "b" and "c"."""
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def difference(value: float) -> str:
    sign = "+" if value > 0 else ("-" if value < 0 else "")
    return f"{sign}£{abs(value):,.2f}"


def stock_label(item: "Observation") -> str:
    if item.available is None:
        return ""
    return "in stock" if item.available else "out of stock"


def parse_money(value: object) -> tuple[float, str] | None:
    """A number and its currency from a JSON-LD value or visible price text."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = round(float(value), 2)
        return (number, "") if number > 0 else None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    found = MONEY.search(text.replace("\xa0", " "))
    if not found:
        return None
    try:
        number = round(float(found.group(1).replace(",", "")), 2)
    except ValueError:
        return None
    if number <= 0:
        return None
    currency = ""
    upper = text.upper()
    for marker, code in CURRENCY.items():
        if marker in upper:
            currency = code
            break
    return number, currency


def first_price(values: Iterable[str]) -> tuple[float, str] | None:
    """The first visible value that carries a number, in page order."""
    for value in values:
        parsed = parse_money(value)
        if parsed is not None:
            return parsed
    return None


def stock_state(texts: Sequence[str], rule: StockRule) -> bool | None:
    """Read one scoped stock area. A negative phrase wins over a positive one."""
    text = normalise("\n".join(texts))
    if not text:
        return None
    if any(normalise(phrase) in text for phrase in rule.negative):
        return False
    if any(normalise(phrase) in text for phrase in rule.positive):
        return True
    return None


async def read_stock(page: Any, rule: StockRule | None) -> bool | None:
    """Stock from scoped product markup, with a visible buy button as a fallback."""
    if rule is None:
        return None
    texts: list[str] = []
    for selector in rule.containers:
        locator = page.locator(selector)
        for index in range(min(await locator.count(), 5)):
            item = locator.nth(index)
            if await item.is_visible():
                texts.append(await item.inner_text())
    state = stock_state(texts, rule)
    if state is not None:
        return state
    for selector in rule.actions:
        locator = page.locator(selector)
        if await locator.count() == 1:
            button = locator.first
            if await button.is_visible() and await button.is_enabled():
                return True
    return None


def normalise(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def availability_state(value: str) -> bool | None:
    """Whether a JSON-LD availability names stock, or nothing if it does not."""
    text = normalise(value)
    if not text:
        return None
    if any(
        word in text
        for word in ("outofstock", "soldout", "discontinued", "backorder")
    ):
        return False
    if any(
        word in text
        for word in ("instock", "limitedavailability", "onlineonly", "preorder")
    ):
        return True
    return None


def type_names(node: Mapping[str, Any]) -> set[str]:
    raw = node.get("@type")
    if isinstance(raw, str):
        return {raw}
    if isinstance(raw, list):
        return {str(item) for item in raw}
    return set()


def offer_from(raw: Mapping[str, Any]) -> Product | None:
    """One Product-shaped value from an Offer or AggregateOffer node."""
    price = None
    for key in ("price", "lowPrice", "highPrice"):
        if raw.get(key) is not None:
            price = parse_money(raw.get(key))
            if price:
                break
    if price is None and raw.get("priceSpecification") is not None:
        specs = raw["priceSpecification"]
        for spec in specs if isinstance(specs, list) else [specs]:
            if isinstance(spec, Mapping):
                price = parse_money(spec.get("price"))
                if price:
                    break
    if price is None:
        return None
    number, currency = price
    return Product(
        name="",
        price=number,
        currency=currency or str(raw.get("priceCurrency") or "").upper(),
        availability=str(raw.get("availability") or ""),
    )


def products_from_jsonld(raw_blobs: Iterable[str]) -> list[Product]:
    """Every Product offer in the page's JSON-LD, with its product name."""
    out: list[Product] = []
    seen: set[tuple[str, float, str]] = set()

    def walk(node: object, inherited_name: str = "") -> None:
        if isinstance(node, list):
            for item in node:
                walk(item, inherited_name)
            return
        if not isinstance(node, Mapping):
            return

        name = str(node.get("name") or node.get("headline") or inherited_name)
        types = type_names(node)
        if types & PRODUCT_TYPES or (name and node.get("offers") is not None):
            offers = node.get("offers")
            offer_nodes = offers if isinstance(offers, list) else [offers]
            for offer in offer_nodes:
                if not isinstance(offer, Mapping):
                    continue
                parsed = offer_from(offer)
                if parsed is None:
                    continue
                product = Product(
                    name=name,
                    price=parsed.price,
                    currency=parsed.currency,
                    availability=parsed.availability
                    or str(node.get("availability") or ""),
                )
                signature = (normalise(product.name), product.price, product.currency)
                if signature not in seen:
                    seen.add(signature)
                    out.append(product)
        for key, value in node.items():
            if key in {"offers", "priceSpecification"}:
                continue
            if key in {"@graph", "mainEntity", "itemListElement", "item", "hasVariant"}:
                walk(value, name)

    for blob in raw_blobs:
        try:
            walk(json.loads(blob))
        except (TypeError, ValueError):
            continue
    return out


def choose_product(
    products: Sequence[Product],
    want: Want,
    adapter: Adapter,
    allow_single: bool,
) -> tuple[Product | None, str]:
    if not products:
        return None, "no Product offer in JSON-LD"
    if len(products) == 1 and allow_single:
        return products[0], ""
    match = adapter.match or want.model
    terms = [normalise(part) for part in match.split("|") if part.strip()]
    hits = [
        product
        for product in products
        if any(term and term in normalise(product.name) for term in terms)
    ]
    if len(hits) == 1:
        return hits[0], ""
    if len(hits) > 1:
        return None, f"{len(hits)} products match {match!r}"
    return None, f"no product matches {match!r}"


def oura_product(payload: object, product_key: str) -> Product | None:
    """One GBP product from Oura's commerce API, or nothing if it is not GBP."""
    if not isinstance(payload, Mapping):
        return None
    data = payload.get("data")
    if not isinstance(data, Mapping):
        return None
    content = data.get("content")
    if not isinstance(content, Mapping):
        return None
    raw = content.get("product")
    if not isinstance(raw, Mapping) or raw.get("productKey") != product_key:
        return None
    display = raw.get("displayPrice")
    offer = display.get("price") if isinstance(display, Mapping) else None
    if not isinstance(offer, Mapping):
        offer = raw.get("price")
    if not isinstance(offer, Mapping):
        return None
    if str(offer.get("currencyCode") or "").upper() != "GBP":
        return None
    parsed = parse_money(offer.get("amount"))
    if parsed is None:
        return None
    return Product(
        name=str(raw.get("title") or product_key),
        price=parsed[0],
        currency="GBP",
    )


async def read_oura_product(page: Any, want: Want) -> Product | None:
    """Ask Oura's commerce API for the product in the UK region and currency."""
    product_key = OURA_PRODUCTS.get(want.source)
    if product_key is None:
        return None
    cart_id = None
    try:
        for cookie in await page.context.cookies():
            if cookie.get("name") == "cartId" and cookie.get("value"):
                cart_id = str(cookie["value"])
                break
    except Exception:
        pass
    promotion = OURA_PROMOTIONS.get(want.source)
    if promotion and cart_id:
        try:
            await page.evaluate(
                """async ({query, cartId, promotionCode}) => {
                    await fetch("https://api.commerce.ouraring.com/graphql", {
                        method: "POST",
                        headers: {"Content-Type": "application/json"},
                        body: JSON.stringify({
                            query,
                            variables: {cartId, promotionCode},
                            operationName: "SavePromotion",
                        }),
                    });
                }""",
                {
                    "query": OURA_PROMOTION,
                    "cartId": cart_id,
                    "promotionCode": promotion,
                },
            )
        except Exception:
            pass
    try:
        payload = await page.evaluate(
            """async ({query, productKey, cartId}) => {
                const response = await fetch("https://api.commerce.ouraring.com/graphql", {
                    method: "POST",
                    headers: {"Content-Type": "application/json"},
                    body: JSON.stringify({
                        query,
                        variables: {productKey, region: "GB", currency: "GBP", cartId},
                        operationName: "Product",
                    }),
                });
                if (!response.ok) return null;
                return await response.json();
            }""",
            {"query": OURA_QUERY, "productKey": product_key, "cartId": cart_id},
        )
    except Exception:
        return None
    return oura_product(payload, product_key)


def adapter_for(want: Want) -> Adapter:
    host = urlparse(want.url).netloc.lower()
    return Adapter(
        match=ROW_MATCH.get(want.source, {}).get(want.row_id, ""),
        css=CSS_BY_HOST.get(host, DEFAULT_CSS),
        stock=STOCK_BY_HOST.get(host),
    )


def days_since(checked: str | None, today: date) -> int | None:
    if not checked:
        return None
    try:
        return (today - date.fromisoformat(checked)).days
    except ValueError:
        return None


def coverage(
    wanted: Sequence[Want],
    ledger: Ledger,
    day: date | None = None,
    max_age: int = COVERAGE_DAYS,
    accepted: Iterable[Acceptance] = (),
) -> Coverage:
    """Every wanted figure's last check and last failed read, without a browser."""
    today = day or date.today()
    accepted = tuple(accepted)
    keys = {(item.row_id, item.kind, item.source, item.status) for item in accepted}
    wanted_keys = {(item.row_id, item.kind, item.source) for item in wanted}
    orphans = tuple(
        item
        for item in accepted
        if (item.row_id, item.kind, item.source) not in wanted_keys
    )
    entries = []
    for want in wanted:
        record = ledger.rows.get(want.row_id)
        observed = None
        if record is not None:
            observed = (
                (record.offers or {}).get(want.source)
                if want.kind == "offer"
                else record.price
            )
        checked = observed.checked if observed is not None else None
        age = days_since(checked, today)
        fresh = age is not None and 0 <= age <= max_age
        failure = ledger.failure_for(want.row_id, want.kind, want.source)
        attempt_age = (
            days_since(failure.checked, today) if failure is not None else None
        )
        if fresh or attempt_age is None or not 0 <= attempt_age <= max_age:
            failure = None
        accepted_here = (
            failure is not None
            and (want.row_id, want.kind, want.source, failure.status) in keys
        )
        entries.append(
            CoverageEntry(
                want=want,
                checked=checked,
                age=age,
                fresh=fresh,
                failure=failure,
                accepted=accepted_here,
            )
        )
    return Coverage(entries=tuple(entries), days=max_age, orphans=orphans)


def status_text(entry: CoverageEntry) -> str:
    """Why a wanted figure is not fresh, in the words the report uses."""
    if entry.failure is not None:
        text = f"{entry.failure.status} ({entry.failure.checked})"
        if entry.failure.detail:
            text = f"{text}, {entry.failure.detail}"
        if entry.refused:
            text = f"{text}, {'accepted' if entry.accepted else 'unaccepted'}"
        return text
    if entry.checked is None:
        return "never read"
    return "stale"


def coverage_lines(cov: Coverage) -> list[str]:
    """The coverage block the weekly issue and local refresh both print."""
    names = {str(cat["slug"]): str(cat["nouns"]).title() for cat in CATEGORIES}
    order = {str(cat["slug"]): index for index, cat in enumerate(CATEGORIES)}
    lines = ["### Ledger coverage", "", cov.summary(), ""]
    unverified = [entry for entry in cov.entries if not entry.fresh]
    if unverified:
        lines += [
            "| Category | Item | Source | Last checked | Age | Status |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for entry in sorted(
            unverified,
            key=lambda item: (
                order.get(item.want.category, 99),
                item.want.brand,
                item.want.model,
                item.want.kind,
                item.want.shop,
            ),
        ):
            age = "-" if entry.age is None else f"{entry.age}d"
            lines.append(
                f"| {escape(names.get(entry.want.category, entry.want.category))} | "
                f"{escape(entry.want.label)} | "
                f"[{escape(entry.want.source_name)}]({entry.want.url}) | "
                f"{escape(entry.checked or 'never')} | {age} | "
                f"{escape(status_text(entry))} |"
            )
    else:
        lines.append("Every wanted price and offer has a recent ledger check.")
    if cov.orphans:
        lines += ["", "Acceptances that name no wanted figure:", ""]
        for item in sorted(
            cov.orphans, key=lambda entry: (entry.row_id, entry.kind, entry.source)
        ):
            lines.append(
                f"- `{item.row_id}` {item.kind} `{item.source}` ({item.status})"
            )
    return lines


def wants() -> list[Want]:
    """Every recorded price and offer, deduplicated by row and expected figure."""
    out: list[Want] = []
    seen: set[tuple[str, str, str, float]] = set()
    categories = {cat["slug"]: cat for cat in CATEGORIES}
    for row in rows.ROWS:
        category = str(row["cat"])
        cat = categories.get(category)
        if cat is None:
            continue
        offered = row.get("offers") or ()
        if not offered:
            source = str(row["price_src"])
            if source in PRICE_WATCH_SKIP:
                continue
            name, url = rows.S[source]
            signature = (str(row["id"]), source, "price", float(row["price"]))
            if signature not in seen:
                seen.add(signature)
                out.append(
                    Want(
                        row_id=str(row["id"]),
                        category=category,
                        brand=str(row["brand"]),
                        model=str(row["model"]),
                        kind="price",
                        expected=float(row["price"]),
                        source=source,
                        source_name=str(name),
                        url=str(url),
                        base=rows.PRICE_LEDGER.base_for(str(row["id"]), "price")
                        or float(row["price"]),
                        in_stock=rows.PRICE_LEDGER.price_stock_for(str(row["id"])),
                    )
                )
        for offer in offered:
            offer_source = str(offer["src"])
            offer_name, offer_url = rows.S[offer_source]
            signature = (
                str(row["id"]),
                offer_source,
                "offer",
                float(offer["price"]),
            )
            if signature in seen:
                continue
            seen.add(signature)
            out.append(
                Want(
                    row_id=str(row["id"]),
                    category=category,
                    brand=str(row["brand"]),
                    model=str(row["model"]),
                    kind="offer",
                    expected=float(offer["price"]),
                    source=offer_source,
                    source_name=str(offer_name),
                    url=str(offer_url),
                    shop=str(offer["shop"]),
                    configuration=str(offer.get("note", "")),
                    base=rows.PRICE_LEDGER.base_for(
                        str(row["id"]), "offer", offer_source
                    )
                    or float(offer["price"]),
                    in_stock=rows.PRICE_LEDGER.stock_for(
                        str(row["id"]), offer_source
                    ),
                )
            )
    return out


async def read_jsonld(page: Any) -> list[Product]:
    blobs = await page.locator('script[type="application/ld+json"]').all_text_contents()
    return products_from_jsonld(blobs)


async def read_css(page: Any, selectors: Sequence[str]) -> list[str]:
    return await page.evaluate(
        """(selectors) => {
            const values = [];
            for (const selector of selectors) {
                for (const element of document.querySelectorAll(selector)) {
                    const text = (element.textContent || "").trim();
                    const content = element.getAttribute("content") || "";
                    const value = text || content;
                    if (value) values.push(value);
                }
            }
            return values;
        }""",
        list(selectors),
    )


async def read_listing_cards(page: Any, selectors: Sequence[str]) -> list[str]:
    """The visible text of each product card, for listing pages without JSON-LD."""
    return await page.evaluate(
        """(selectors) => {
            const values = [];
            const seen = new Set();
            for (const selector of selectors) {
                for (const element of document.querySelectorAll(selector)) {
                    const value = (element.innerText || element.textContent || "").trim();
                    if (value && !seen.has(value)) {
                        seen.add(value);
                        values.push(value);
                    }
                }
            }
            return values;
        }""",
        list(selectors),
    )


async def read_variant_cards(page: Any) -> list[str]:
    """The variants a product page offers, each as one line: label, then prices."""
    return await page.evaluate(
        r"""() => {
            const NL = String.fromCharCode(10);
            const flat = (value) => (value || '').split(NL).join(' ').replace(/\s+/g, ' ').trim();
            const out = [];
            const desc = document.querySelector('.version-desc');
            const summary = desc && desc.closest('.product-details');
            const price = summary && summary.querySelector('.price-content');
            if (desc && price) out.push(flat(desc.innerText) + ' ' + flat(price.innerText));
            for (const box of document.querySelectorAll('.product-secondary-best-variation')) {
                out.push(flat(box.innerText));
            }
            return out.filter(Boolean);
        }"""
    )


def card_price(value: str) -> float | None:
    """The first sterling price on one product card."""
    found = CARD_PRICE.search(value.replace("\xa0", " "))
    if found is None:
        return None
    try:
        return round(float(found.group(1).replace(",", "")), 2)
    except ValueError:
        return None


def card_matches(want: Want, adapter: Adapter, card: str) -> bool:
    """Whether a listing card names the recorded product, one unit of it."""
    match = adapter.match or want.model
    terms = [normalise(part) for part in match.split("|") if part.strip()]
    haystack = normalise(card)
    if not any(term and term in haystack for term in terms):
        return False
    return not any(int(count) > 1 for count in CARD_PACK.findall(card))


def configuration_matches(want: Want, text: str) -> bool:
    """Whether a CSS page names the colour and size the offer records.

    A shop that sells one ring in ten sizes can show a different size on a
    generic URL. The offer's note is the configuration its price was recorded
    for, so the page has to name at least its colour and, where present, its
    size before a CSS price can be written. `as listed` and notes with no
    concrete terms are not a configuration claim.
    """
    note = want.configuration.strip()
    if not note or normalise(note) == "as listed":
        return True
    haystack = normalise(text)
    first = normalise(re.split(r"[,;]", note, maxsplit=1)[0])
    if first and first not in haystack:
        return False
    size = re.search(r"\bsize\s+(\d+)\b", note, re.IGNORECASE)
    if size is None:
        return True
    # The size phrase, not the bare number: a page for size 2 with a £1
    # delivery line must not satisfy an offer recorded for size 1.
    return re.search(rf"\bsize\s+{size.group(1)}\b", haystack) is not None


async def dismiss_google_consent(
    page: Any, url: str, timeout_ms: int
) -> Any | None:
    """Reject Google's consent page and reload the product behind it."""
    if "consent.google.com" not in page.url:
        return None
    button = page.get_by_role("button", name="Reject all")
    if not await button.count():
        return None
    await button.first.click(timeout=timeout_ms)
    await page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
    return await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)


def amazon_location_is_uk(text: str) -> bool:
    """Whether Amazon's delivery line names a UK address or the UK."""
    return AMAZON_UK_LOCATION.search(text) is not None


def amazon_read_url(url: str) -> str:
    """The Amazon UK product URL without its Associates tag.

    Amazon's tagged link sends a visitor outside the UK to the US store, so
    the probe reads the untagged product page on amazon.co.uk.
    """
    parts = urlsplit(url)
    if parts.netloc.lower() != AMAZON_UK_HOST:
        return url
    params = parse_qsl(parts.query, keep_blank_values=True)
    query = [(key, value) for key, value in params if key.lower() != "tag"]
    if len(query) == len(params):
        return url
    return urlunsplit(parts._replace(query=urlencode(query)))


async def dismiss_amazon_interstitial(
    page: Any, url: str, timeout_ms: int
) -> Any | None:
    """Pass Amazon's continue-shopping wall and reload the product behind it."""
    button = page.locator(
        'form[action*="validateCaptcha"] button[type="submit"]'
    )
    if not await button.count():
        return None
    await button.first.click(timeout=timeout_ms)
    await page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
    await page.wait_for_timeout(2000)
    return await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)


async def set_amazon_uk_location(page: Any, timeout_ms: int) -> bool:
    """Set a UK delivery postcode and GBP on an Amazon UK page outside the UK."""
    link = page.locator("#nav-global-location-popover-link")
    try:
        await link.first.wait_for(state="visible", timeout=min(timeout_ms, 10000))
    except Exception:
        return False
    if amazon_location_is_uk(await link.first.inner_text()):
        return False
    await link.first.click(timeout=timeout_ms)
    postcode = page.locator("#GLUXZipUpdateInput")
    await postcode.wait_for(state="visible", timeout=min(timeout_ms, 15000))
    await postcode.fill(AMAZON_UK_POSTCODE, timeout=timeout_ms)
    await page.locator("#GLUXZipUpdate").click(timeout=timeout_ms)
    await page.wait_for_timeout(4000)
    await page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
    await page.wait_for_timeout(2000)
    await page.context.add_cookies(
        [
            {
                "name": "i18n-prefs",
                "value": "GBP",
                "domain": ".amazon.co.uk",
                "path": "/",
            }
        ]
    )
    return True


async def prepare_amazon(page: Any, url: str, timeout_ms: int) -> Any | None:
    """Get past Amazon's wall and read the product with UK delivery in GBP."""
    response = None
    try:
        response = await dismiss_amazon_interstitial(page, url, timeout_ms)
        if response is not None:
            await page.wait_for_timeout(3000)
        if await set_amazon_uk_location(page, timeout_ms):
            response = await page.goto(
                url, wait_until="domcontentloaded", timeout=timeout_ms
            )
    except Exception:
        return None
    return response


async def probe_site(
    browser: Any,
    source: str,
    site_wants: Sequence[Want],
    semaphore: asyncio.Semaphore,
    timeout_ms: int,
) -> list[Observation]:
    """Read one page once and turn every wanted product on it into a result."""
    async with semaphore:
        context = None
        try:
            options: dict[str, Any] = {
                "locale": "en-GB",
                "timezone_id": "Europe/London",
                "viewport": {"width": 1366, "height": 900},
                "extra_http_headers": {"Accept-Language": "en-GB,en;q=0.9"},
            }
            if getattr(browser.browser_type, "name", "") != "firefox":
                options["user_agent"] = USER_AGENT
            context = await browser.new_context(**options)
            page = await context.new_page()

            async def block_assets(route: Any) -> None:
                if route.request.resource_type in {"image", "font", "media"}:
                    await route.abort()
                else:
                    await route.continue_()

            await page.route("**/*", block_assets)
            url = site_wants[0].url
            amazon = urlparse(url).netloc.lower() == AMAZON_UK_HOST
            read_url = amazon_read_url(url) if amazon else url
            response = await page.goto(
                read_url, wait_until="domcontentloaded", timeout=timeout_ms
            )
            response = (
                await dismiss_google_consent(page, read_url, timeout_ms)
                or response
            )
            await page.wait_for_timeout(3000)
            if amazon:
                prepared = await prepare_amazon(page, read_url, timeout_ms)
                if prepared is not None:
                    response = prepared
                    await page.wait_for_timeout(3000)
            status = response.status if response is not None else 0
            title = await page.title()
            body = await page.locator("body").inner_text(timeout=5000)
            text = f"{title}\n{body}"

            def failed(kind: str, detail: str) -> list[Observation]:
                return [
                    Observation(want=want, status=kind, detail=detail)
                    for want in site_wants
                ]

            if status in (401, 403, 407, 429):
                return failed(BLOCKED, f"HTTP {status}")
            if status in (404, 410):
                return failed(DEAD, f"HTTP {status}")
            if status >= 500:
                return failed(ERROR, f"HTTP {status}")
            if status and not 200 <= status < 300:
                return failed(ERROR, f"HTTP {status}")
            if SOFT_ERROR.search(text[:2000]):
                return failed(BLOCKED, "a bot wall or soft error is in the page text")

            # A variant page repeats whichever kit it defaulted to in its
            # JSON-LD, so that figure would be the default, not the row.
            variant = source in VARIANT_SOURCES
            products = [] if variant else await read_jsonld(page)
            cards: list[str] = []
            if variant:
                cards = await read_variant_cards(page)
            elif source in LISTING_SOURCES:
                cards = await read_listing_cards(page, LISTING_CSS.get(source, ()))
            observations: list[Observation] = []
            allow_single = (
                len(site_wants) == 1
                and not variant
                and source not in LISTING_SOURCES
            )
            for want in site_wants:
                adapter = adapter_for(want)
                product, why = choose_product(products, want, adapter, allow_single)
                if want.source in OURA_PRODUCTS and (
                    product is None or product.currency != "GBP"
                ):
                    uk_product = await read_oura_product(page, want)
                    if uk_product is not None:
                        observations.append(
                            Observation(
                                want=want,
                                status=READ,
                                observed=uk_product.price,
                                method="Oura UK API",
                            )
                        )
                        continue
                if product is not None:
                    if product.currency and product.currency != "GBP":
                        observations.append(
                            Observation(
                                want=want,
                                status=UNREADABLE,
                                detail=f"JSON-LD price is in {product.currency}",
                                method="JSON-LD",
                            )
                        )
                    else:
                        available = availability_state(product.availability)
                        if available is None:
                            available = await read_stock(page, adapter.stock)
                        observations.append(
                            Observation(
                                want=want,
                                status=READ,
                                observed=product.price,
                                method="JSON-LD",
                                detail=product.availability,
                                available=available,
                            )
                        )
                    continue

                if not allow_single:
                    hits = [
                        card for card in cards if card_matches(want, adapter, card)
                    ]
                    if len(hits) == 1:
                        number = card_price(hits[0])
                        if number is not None:
                            observations.append(
                                Observation(
                                    want=want,
                                    status=READ,
                                    observed=number,
                                    method="variant card" if variant else "listing card",
                                )
                            )
                            continue
                    if len(hits) > 1:
                        kind = AMBIGUOUS
                        detail = f"{len(hits)} cards match {adapter.match!r}"
                    elif hits:
                        kind = UNREADABLE
                        detail = "the card has no sterling price"
                    elif variant:
                        kind = UNREADABLE
                        detail = f"no card names {adapter.match!r}"
                    elif cards:
                        kind = UNREADABLE
                        detail = "no matching listing card"
                    else:
                        kind = AMBIGUOUS if products else UNREADABLE
                        detail = why if products else "no JSON-LD; listing page needs a product match"
                    observations.append(
                        Observation(want=want, status=kind, detail=detail)
                    )
                    continue

                values = await read_css(page, adapter.css)
                price = first_price(values)
                if price is None:
                    detail = why if products else "no readable price in JSON-LD or CSS"
                    # A page can print "currently unavailable" and no price at
                    # all. Without this the report blames the selectors for a
                    # product that is simply not on sale.
                    if not products and await read_stock(page, adapter.stock) is False:
                        detail = "out of stock: the page shows no price"
                    observations.append(
                        Observation(want=want, status=UNREADABLE, detail=detail)
                    )
                    continue
                number, currency = price
                if currency and currency != "GBP":
                    observations.append(
                        Observation(
                            want=want,
                            status=UNREADABLE,
                            detail=f"CSS price is in {currency}",
                            method="CSS",
                        )
                    )
                    continue
                if not configuration_matches(want, text):
                    observations.append(
                        Observation(
                            want=want,
                            status=UNREADABLE,
                            detail="the page does not name the recorded configuration",
                            method="CSS",
                        )
                    )
                    continue
                observations.append(
                    Observation(
                        want=want,
                        status=READ,
                        observed=number,
                        method="CSS",
                        available=await read_stock(page, adapter.stock),
                    )
                )
            return observations
        except Exception as error:  # a page's failure must not lose the other pages
            return [
                Observation(
                    want=want,
                    status=ERROR,
                    detail=f"{type(error).__name__}: {error}",
                )
                for want in site_wants
            ]
        finally:
            if context is not None:
                try:
                    await context.close()
                except Exception:
                    # A headed Firefox on Windows can refuse to remove a
                    # context whose window is gone. That is a browser teardown
                    # fault, not a reading, and it must not throw away the
                    # page's observations from the return above.
                    pass


def needs_fallback(observations: Sequence[Observation]) -> bool:
    """Whether another browser might turn this page into a price."""
    return any(item.status in FALLBACK_STATUSES for item in observations)


def fallback_is_better(
    primary: Sequence[Observation], fallback: Sequence[Observation]
) -> bool:
    """Use the fallback only when it reads more of the same page."""
    primary_reads = sum(item.status == READ for item in primary)
    fallback_reads = sum(item.status == READ for item in fallback)
    return fallback_reads > primary_reads


def mark_fallback(items: Sequence[Observation]) -> list[Observation]:
    """Name the browser behind a read that only the fallback could get."""
    return [
        replace(item, method=f"{item.method} (Firefox)")
        if item.status == READ
        else item
        for item in items
    ]


def group_by_source(items: Sequence[Want]) -> list[tuple[str, list[Want]]]:
    grouped: dict[str, list[Want]] = {}
    for want in items:
        grouped.setdefault(want.source, []).append(want)
    return list(grouped.items())


def observation_key(item: Observation) -> tuple[str, str, str]:
    return (item.want.row_id, item.want.source, item.want.kind)


def same_reading(first: Observation, again: Observation) -> bool:
    """A second read confirms the first only when price and stock both match."""
    return (
        first.status == READ
        and first.observed is not None
        and again.status == READ
        and again.observed is not None
        and abs(again.observed - first.observed) < 0.005
        and again.available == first.available
    )


async def confirm_changes(
    playwright: Any,
    changed: Sequence[Observation],
    args: argparse.Namespace,
) -> set[tuple[str, str, str]]:
    """Read every changed page once more and keep only matching figures.

    A second context catches a price drawn from a transient state, an A/B page
    or a selector that matched a neighbouring product. A page read only by the
    Firefox fallback is confirmed in Firefox; everything else is confirmed in
    Chromium. A shop that serves no readable price on the second read has not
    disagreed with the first, so that page is read once more rather than left
    holding a price the shop stopped publishing.
    """
    if not changed:
        return set()
    primary = {observation_key(item): item for item in changed}
    confirmed: set[tuple[str, str, str]] = set()
    semaphore = asyncio.Semaphore(max(1, min(args.concurrency, 8)))

    async def read_with(
        browser_type: Any, items: Sequence[Observation]
    ) -> list[Observation]:
        if not items:
            return []
        browser = await browser_type.launch(headless=not args.headed)
        try:
            groups = group_by_source([item.want for item in items])
            results = await asyncio.gather(
                *(
                    probe_site(browser, source, site_wants, semaphore, args.timeout)
                    for source, site_wants in groups
                )
            )
            seen = [item for group in results for item in group]
            for again in seen:
                key = observation_key(again)
                first = primary.get(key)
                if first is not None and same_reading(first, again):
                    confirmed.add(key)
            return seen
        finally:
            await browser.close()

    seen = await read_with(playwright.chromium, changed)
    unread = {
        observation_key(item) for item in seen if item.status != READ
    } - confirmed
    await read_with(
        playwright.chromium,
        [item for item in changed if observation_key(item) in unread],
    )
    firefox = [
        item
        for item in changed
        if "(Firefox)" in item.method and observation_key(item) not in confirmed
    ]
    await read_with(playwright.firefox, firefox)
    return confirmed


def escape(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")


def report(
    observations: Sequence[Observation],
    checked_at: datetime,
    applied: int | None = None,
    skipped: int = 0,
    out_of_stock: int = 0,
) -> str:
    order = {cat["slug"]: index for index, cat in enumerate(CATEGORIES)}
    observations = sorted(
        observations,
        key=lambda item: (
            order.get(item.want.category, 99),
            item.want.brand,
            item.want.model,
            item.want.kind,
            item.want.shop,
        ),
    )
    changed = [item for item in observations if item.changed]
    unreadable = [item for item in observations if item.status != READ]
    read = [item for item in observations if item.status == READ]
    categories = {cat["slug"]: cat for cat in CATEGORIES}
    categories_checked = {item.want.category for item in observations}
    lines = [
        f"<!-- price-watch changed={len(changed)} unreadable={len(unreadable)} -->",
        "## Price watch",
        "",
        f"Checked {plural(len(observations), 'recorded price or offer', 'recorded prices and offers')} across "
        f"{plural(len(categories_checked), 'category', 'categories')} on "
        f"{checked_at.day} {checked_at:%B %Y} at {checked_at:%H:%M} UTC.",
        f"{len(read)} read, {len(changed)} changed, and "
        f"{len(unreadable)} could not be read. "
        + (
            "Prices were not edited."
            if applied is None
            else f"{applied} checked records were written to the price ledger."
            + (
                f" {plural(skipped, 'changed price')} did not confirm and stayed unchanged."
                if skipped
                else ""
            )
            + (
                f" {plural(out_of_stock, 'out-of-stock read')} seen."
                if out_of_stock
                else ""
            )
        ),
        "",
        "### Coverage",
        "",
        "| Category | Checks | Read | Changed | Unreadable |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for cat in CATEGORIES:
        slug = str(cat["slug"])
        subset = [item for item in observations if item.want.category == slug]
        if not subset:
            continue
        lines.append(
            f"| {escape(str(cat['nouns']).title())} | {len(subset)} | "
            f"{sum(item.status == READ for item in subset)} | "
            f"{sum(item.changed for item in subset)} | "
            f"{sum(item.status != READ for item in subset)} |"
        )
    lines += ["", "### Changed", ""]
    if changed:
        lines += [
            "| Category | Item | Recorded | Observed | Difference | Stock | Source | Read by |",
            "| --- | --- | ---: | ---: | ---: | --- | --- | --- |",
        ]
        for item in changed:
            category = categories.get(item.want.category)
            noun = str(category["nouns"]).title() if category else item.want.category
            assert item.observed is not None
            lines.append(
                f"| {escape(noun)} | {escape(item.want.label)} | "
                f"{money(item.want.expected)} | {money(item.observed)} | "
                f"{difference(item.observed - item.want.expected)} | "
                f"{stock_label(item)} | "
                f"[{escape(item.want.source_name)}]({item.want.url}) | "
                f"{item.method} |"
            )
    else:
        lines.append("No recorded price changed.")
    lines += ["", "### Could not read", ""]
    if unreadable:
        lines += [
            "| Category | Item | Source | Status | Detail |",
            "| --- | --- | --- | --- | --- |",
        ]
        for item in unreadable:
            category = categories.get(item.want.category)
            noun = str(category["nouns"]).title() if category else item.want.category
            lines.append(
                f"| {escape(noun)} | {escape(item.want.label)} | "
                f"[{escape(item.want.source_name)}]({item.want.url}) | "
                f"{item.status} | "
                f"{escape(item.detail)} |"
            )
    else:
        lines.append("Every recorded price was readable.")
    lines += [
        "",
        (
            "A changed price is a report, not an edit. Check the shop's page, stock "
            "and configuration before changing `rows.py`."
            if applied is None
            else "A clean read was written to `build/price_ledger.json`. A changed "
            "price that did not read the same twice stayed out, and a stale ledger "
            "base fails the build by name."
        ),
    ]
    return "\n".join(lines) + "\n"


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        action="append",
        default=[],
        help="only this source key; repeat for more than one",
    )
    parser.add_argument(
        "--category",
        action="append",
        default=[],
        help="only this category slug; repeat for more than one",
    )
    parser.add_argument("--concurrency", type=int, default=3, help="pages to read at once")
    parser.add_argument(
        "--headed",
        action="store_true",
        help="run the browsers with a window; under xvfb this passes some 403 bot walls",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=45_000,
        help="page timeout in milliseconds",
    )
    parser.add_argument(
        "--no-fallback",
        action="store_true",
        help="skip the local Firefox retry for blocked pages",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write clean reads to build/price_ledger.json after a confirming read",
    )
    parser.add_argument(
        "--coverage",
        action="store_true",
        help="report every wanted entry whose ledger check is missing or stale",
    )
    return parser.parse_args(argv)


async def run(args: argparse.Namespace) -> int:
    if getattr(args, "coverage", False):
        if rows.PRICE_LEDGER_PROBLEMS:
            print(
                "The price ledger needs attention:\n  "
                + "\n  ".join(rows.PRICE_LEDGER_PROBLEMS),
                file=sys.stderr,
            )
            return 2
        cov = coverage(wants(), rows.PRICE_LEDGER, accepted=acceptances())
        print("\n".join(coverage_lines(cov)))
        return 0 if cov.healthy else 1

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        print(
            "Playwright is not installed. Run: pip install -r build/requirements.txt",
            file=sys.stderr,
        )
        return 2

    if args.apply and rows.PRICE_LEDGER_PROBLEMS:
        print(
            "The price ledger needs attention:\n  "
            + "\n  ".join(rows.PRICE_LEDGER_PROBLEMS),
            file=sys.stderr,
        )
        return 1

    selected = wants()
    if args.source:
        wanted = set(args.source)
        selected = [want for want in selected if want.source in wanted]
    if args.category:
        wanted_categories = set(args.category)
        selected = [want for want in selected if want.category in wanted_categories]
    if not selected:
        print("No recorded prices matched those filters.", file=sys.stderr)
        return 1

    groups = group_by_source(selected)
    semaphore = asyncio.Semaphore(max(1, min(args.concurrency, 8)))
    started = datetime.now(timezone.utc)
    confirmed: set[tuple[str, str, str]] = set()
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=not args.headed)
        try:
            primary = await asyncio.gather(
                *(
                    probe_site(browser, source, site_wants, semaphore, args.timeout)
                    for source, site_wants in groups
                )
            )
        finally:
            await browser.close()

        by_source = {
            source: result for (source, _), result in zip(groups, primary)
        }
        retry: list[tuple[str, list[Want]]] = []
        if not args.no_fallback:
            retry = [
                (source, site_wants)
                for (source, site_wants), result in zip(groups, primary)
                if needs_fallback(result)
            ]
        if retry:
            browser = await playwright.firefox.launch(headless=not args.headed)
            try:
                fallback = await asyncio.gather(
                    *(
                        probe_site(browser, source, site_wants, semaphore, args.timeout)
                        for source, site_wants in retry
                    )
                )
            finally:
                await browser.close()
            for (source, _), result in zip(retry, fallback):
                if fallback_is_better(by_source[source], result):
                    by_source[source] = mark_fallback(result)

        if args.apply:
            changed = [
                item
                for group in by_source.values()
                for item in group
                if item.changed
            ]
            confirmed = await confirm_changes(playwright, changed, args)

    observations = [item for group in by_source.values() for item in group]
    applied: int | None = None
    skipped = 0
    out_of_stock = 0
    if args.apply:
        readings: list[Reading] = []
        blind: list[BlindReading] = []
        for item in observations:
            if item.status != READ:
                blind.append(
                    BlindReading(
                        row_id=item.want.row_id,
                        kind=item.want.kind,
                        source=item.want.source,
                        status=item.status,
                        detail=item.detail,
                    )
                )
                continue
            if item.observed is None:
                continue
            if item.available is False:
                out_of_stock += 1
            if item.changed and observation_key(item) not in confirmed:
                skipped += 1
                continue
            readings.append(
                Reading(
                    row_id=item.want.row_id,
                    kind=item.want.kind,
                    source=item.want.source,
                    base=item.want.base,
                    price=item.observed,
                    in_stock=item.available,
                )
            )
        updated, written = rows.PRICE_LEDGER.record(
            readings, started.date().isoformat(), blind
        )
        if written:
            write_ledger(
                updated,
                updated=started.isoformat(timespec="seconds"),
            )
        applied = len(readings)
    print(
        report(
            observations,
            started,
            applied=applied,
            skipped=skipped,
            out_of_stock=out_of_stock,
        )
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
