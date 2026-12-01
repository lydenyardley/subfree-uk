"""Observed prices, kept apart from the authored dataset.

`rows.py` is the hand-written record: the source, the configuration and the
price a person checked. This ledger is the market record: the last price a
browser read and the day it read it. The build applies a ledger entry over the
authored value only while the entry's `base` still equals that value, so a
hand edit invalidates the override instead of being quietly outvoted by an old
observation.

The file is written by `price_watch.py --apply`, not by hand. Its shape is:

    {
      "version": 1,
      "updated": "2026-11-16T18:00:00+00:00",
      "rows": {
        "epson-et-2951": {
          "price": {"base": 319.99, "price": 299.99, "checked": "2026-11-16",
                    "in_stock": false}
        },
        "oura-ring-4": {
          "offers": {
            "argos_oura4": {"base": 329.0, "checked": "2026-11-16"}
          }
        }
      }
    }

`price` is omitted when the observation matches the authored value; the check
date is still recorded. A row whose price is out of stock keeps its price and
sets `in_stock: false`, so the page can show `Check price`. A row with offers
has no row price, because its offers are the price.

A page the probe could not read is recorded apart from those readings, so a
figure the shop blocks is not mistaken for one nobody checked:

    "failures": {
      "oura-ring-4": {
        "offers": {
          "argos_oura4": {"status": "blocked", "detail": "HTTP 403",
                          "checked": "2026-11-16", "new": true}
        }
      }
    }

A failure says the figure was attempted and gave no price, with the status the
probe returned, and `checked` is the day of that attempt. It never changes a
price: coverage reads it to tell an unreadable source from a stale one.
`new` marks the first attempt that met the failure, and a read that succeeds
drops the record, so a refusal after a good read counts as new again.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Mapping

LEDGER_PATH = Path(__file__).with_name("price_ledger.json")
VERSION = 1

DATE_TEXT = re.compile(
    r"\b\d{1,2} (?:January|February|March|April|May|June|July|August|"
    r"September|October|November|December) \d{1,4}\b"
)
MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)


@dataclass(frozen=True)
class PriceEntry:
    """One observed figure and the authored figure it replaces."""

    base: float
    price: float | None
    checked: str
    in_stock: bool | None = None

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"base": self.base, "checked": self.checked}
        if self.price is not None:
            out["price"] = self.price
        if self.in_stock is not None:
            out["in_stock"] = self.in_stock
        return out


@dataclass(frozen=True)
class RowEntry:
    """The observed price and any observed offers for one row."""

    price: PriceEntry | None = None
    offers: Mapping[str, PriceEntry] | None = None

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.price is not None:
            out["price"] = self.price.to_json()
        if self.offers:
            out["offers"] = {
                source: entry.to_json()
                for source, entry in sorted(self.offers.items())
            }
        return out


@dataclass(frozen=True)
class Failure:
    """The last attempt to read one figure that the page would not give.

    `new` marks the first attempt that met the failure, so coverage can fail
    the run where a shop starts refusing rather than the ones already known.
    """

    status: str
    detail: str
    checked: str
    new: bool = False

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "status": self.status,
            "detail": self.detail,
            "checked": self.checked,
        }
        if self.new:
            out["new"] = True
        return out


@dataclass(frozen=True)
class RowFailures:
    """The failed reads for one row, shaped like its price entry."""

    price: Failure | None = None
    offers: Mapping[str, Failure] | None = None

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.price is not None:
            out["price"] = self.price.to_json()
        if self.offers:
            out["offers"] = {
                source: failure.to_json()
                for source, failure in sorted(self.offers.items())
            }
        return out


@dataclass(frozen=True)
class Ledger:
    """The whole observed record, plus the day any entry last moved."""

    rows: Mapping[str, RowEntry]
    updated: str
    failures: Mapping[str, RowFailures] = field(default_factory=dict)

    def failure_for(self, row_id: str, kind: str, source: str = "") -> Failure | None:
        """The last failed read for one wanted figure, if there was one."""
        entry = self.failures.get(row_id)
        if entry is None:
            return None
        if kind == "offer":
            return (entry.offers or {}).get(source)
        return entry.price

    def base_for(self, row_id: str, kind: str, source: str = "") -> float | None:
        entry = self.rows.get(row_id)
        if entry is None:
            return None
        if kind == "offer":
            offer = (entry.offers or {}).get(source)
            return offer.base if offer else None
        return entry.price.base if entry.price else None

    def stock_for(self, row_id: str, source: str) -> bool | None:
        """The last stock reading for one offer, or None when it was not read."""
        entry = self.rows.get(row_id)
        if entry is None:
            return None
        offer = (entry.offers or {}).get(source)
        return offer.in_stock if offer else None

    def price_stock_for(self, row_id: str) -> bool | None:
        """The last stock reading for a single-seller row's price."""
        entry = self.rows.get(row_id)
        return entry.price.in_stock if entry and entry.price else None

    def record(
        self,
        readings: Iterable["Reading"],
        checked: str,
        blind: Iterable["BlindReading"] = (),
    ) -> tuple["Ledger", int]:
        """Apply confirmed readings and failed reads, keeping what was not seen."""
        rows = {
            row_id: RowEntry(
                price=entry.price,
                offers=dict(entry.offers or {}) or None,
            )
            for row_id, entry in self.rows.items()
        }
        failures = {
            row_id: RowFailures(
                price=entry.price,
                offers=dict(entry.offers or {}) or None,
            )
            for row_id, entry in self.failures.items()
        }
        written = 0
        for reading in readings:
            entry = rows.get(reading.row_id, RowEntry())
            observed = None if abs(reading.price - reading.base) < 0.005 else reading.price
            offers = dict(entry.offers or {}) if reading.kind == "offer" else None
            before = offers.get(reading.source) if offers is not None else entry.price
            stock = reading.in_stock
            if stock is None and before is not None:
                stock = before.in_stock
            price = PriceEntry(
                base=reading.base,
                price=observed,
                checked=checked,
                in_stock=stock,
            )
            if offers is not None:
                offers[reading.source] = price
                rows[reading.row_id] = RowEntry(
                    price=entry.price, offers=offers or None
                )
            else:
                rows[reading.row_id] = RowEntry(price=price, offers=entry.offers)
            if before != price:
                written += 1
            failures, cleared = without_failure(
                failures, reading.row_id, reading.kind, reading.source
            )
            if cleared:
                written += 1
        for attempt in blind:
            seen = failures.get(attempt.row_id, RowFailures())
            before_failure = (
                (seen.offers or {}).get(attempt.source)
                if attempt.kind == "offer"
                else seen.price
            )
            failure = Failure(
                attempt.status, attempt.detail, checked, new=before_failure is None
            )
            if attempt.kind == "offer":
                blind_offers = dict(seen.offers or {})
                blind_offers[attempt.source] = failure
                failures[attempt.row_id] = RowFailures(
                    price=seen.price, offers=blind_offers
                )
            else:
                failures[attempt.row_id] = RowFailures(
                    price=failure, offers=seen.offers
                )
            if before_failure != failure:
                written += 1
        return Ledger(rows=rows, updated=self.updated, failures=failures), written


@dataclass(frozen=True)
class Reading:
    """One page read that is safe to write."""

    row_id: str
    kind: str
    source: str
    base: float
    price: float
    in_stock: bool | None = None


@dataclass(frozen=True)
class BlindReading:
    """One wanted figure whose page was attempted and could not be read."""

    row_id: str
    kind: str
    source: str
    status: str
    detail: str


def without_failure(
    failures: Mapping[str, RowFailures], row_id: str, kind: str, source: str
) -> tuple[dict[str, RowFailures], bool]:
    """The failure map with one figure's record dropped, and whether it had one."""
    out = dict(failures)
    entry = out.get(row_id)
    if entry is None:
        return out, False
    price = entry.price
    offers = dict(entry.offers or {})
    if kind == "offer":
        found = offers.pop(source, None) is not None
    else:
        found = price is not None
        price = None
    if not found:
        return out, False
    if price is not None or offers:
        out[row_id] = RowFailures(price=price, offers=offers or None)
    else:
        del out[row_id]
    return out, True


def day_text(value: str) -> str:
    day = date.fromisoformat(value)
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def note_with_date(note: str, checked: str) -> str:
    """Keep the note's own words and move its check date to `checked`."""
    label = day_text(checked)
    cleaned = note.strip()
    if DATE_TEXT.search(cleaned):
        return DATE_TEXT.sub(label, cleaned, count=1)
    if not cleaned:
        return f"checked {label}"
    return f"{cleaned.rstrip(' .')}, checked {label}"


def _number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if not isinstance(value, (int, float)):
        return None
    number = round(float(value), 2)
    return number if number > 0 else None


def _entry(raw: object, where: str) -> tuple[PriceEntry | None, list[str]]:
    if not isinstance(raw, Mapping):
        return None, [f"{where} is not an object"]
    base = _number(raw.get("base"))
    if base is None:
        return None, [f"{where} has no positive base"]
    checked = raw.get("checked")
    if not isinstance(checked, str):
        return None, [f"{where} has no check date"]
    try:
        day = date.fromisoformat(checked)
    except ValueError:
        return None, [f"{where} check date {checked!r} is not an ISO date"]
    if day > date.today():
        return None, [f"{where} check date {checked} is in the future"]
    price = raw.get("price")
    observed = None if price is None else _number(price)
    if price is not None and observed is None:
        return None, [f"{where} price {price!r} is not positive"]
    in_stock = raw.get("in_stock")
    if in_stock is not None and not isinstance(in_stock, bool):
        return None, [f"{where} in_stock {in_stock!r} is not true or false"]
    return PriceEntry(
        base=base, price=observed, checked=checked, in_stock=in_stock
    ), []


def _failure(raw: object, where: str) -> tuple[Failure | None, list[str]]:
    if not isinstance(raw, Mapping):
        return None, [f"{where} is not an object"]
    status = raw.get("status")
    if not isinstance(status, str) or not status:
        return None, [f"{where} has no status"]
    detail = raw.get("detail")
    if detail is not None and not isinstance(detail, str):
        return None, [f"{where} detail is not a string"]
    checked = raw.get("checked")
    if not isinstance(checked, str):
        return None, [f"{where} has no check date"]
    try:
        day = date.fromisoformat(checked)
    except ValueError:
        return None, [f"{where} check date {checked!r} is not an ISO date"]
    if day > date.today():
        return None, [f"{where} check date {checked} is in the future"]
    new = raw.get("new", False)
    if not isinstance(new, bool):
        return None, [f"{where} new flag is not a boolean"]
    return Failure(
        status=status, detail=str(detail or ""), checked=checked, new=new
    ), []


def load(path: Path = LEDGER_PATH) -> tuple[Ledger, list[str]]:
    """Read the ledger once, naming every malformed entry."""
    if not path.exists():
        return Ledger(rows={}, updated=""), []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return Ledger(rows={}, updated=""), [f"price ledger: {error}"]
    if not isinstance(raw, Mapping):
        return Ledger(rows={}, updated=""), ["price ledger: the root is not an object"]
    if raw.get("version") != VERSION:
        return Ledger(rows={}, updated=""), [
            f"price ledger: version {raw.get('version')!r} is not {VERSION}"
        ]
    rows_raw = raw.get("rows")
    if not isinstance(rows_raw, Mapping):
        return Ledger(rows={}, updated=""), ["price ledger: rows is not an object"]
    rows: dict[str, RowEntry] = {}
    problems: list[str] = []
    for row_id, value in rows_raw.items():
        if not isinstance(row_id, str) or not row_id:
            problems.append("price ledger: a row id is not a string")
            continue
        if not isinstance(value, Mapping):
            problems.append(f"price ledger: {row_id} is not an object")
            continue
        price = None
        if "price" in value:
            price, price_problems = _entry(value.get("price"), f"{row_id} price")
            problems.extend(price_problems)
        offers: dict[str, PriceEntry] = {}
        offers_raw = value.get("offers")
        if offers_raw is not None:
            if not isinstance(offers_raw, Mapping):
                problems.append(f"price ledger: {row_id} offers is not an object")
            else:
                for source, offer in offers_raw.items():
                    if not isinstance(source, str) or not source:
                        problems.append(f"price ledger: {row_id} has no offer source")
                        continue
                    parsed, offer_problems = _entry(
                        offer, f"{row_id} offer {source}"
                    )
                    problems.extend(offer_problems)
                    if parsed is not None:
                        offers[source] = parsed
        if price is not None and offers:
            problems.append(
                f"price ledger: {row_id} has both a price and offers; offers are the price"
            )
        if price is not None or offers:
            rows[row_id] = RowEntry(price=price, offers=offers or None)
    failures: dict[str, RowFailures] = {}
    failures_raw = raw.get("failures")
    if failures_raw is not None and not isinstance(failures_raw, Mapping):
        problems.append("price ledger: failures is not an object")
        failures_raw = {}
    for row_id, value in (failures_raw or {}).items():
        if not isinstance(row_id, str) or not row_id:
            problems.append("price ledger: a failure row id is not a string")
            continue
        if not isinstance(value, Mapping):
            problems.append(f"price ledger: {row_id} failures is not an object")
            continue
        blind: Failure | None = None
        if "price" in value:
            blind, blind_problems = _failure(
                value.get("price"), f"{row_id} price failure"
            )
            problems.extend(blind_problems)
        blind_offers: dict[str, Failure] = {}
        blind_raw = value.get("offers")
        if blind_raw is not None:
            if not isinstance(blind_raw, Mapping):
                problems.append(
                    f"price ledger: {row_id} failure offers is not an object"
                )
            else:
                for source, offer in blind_raw.items():
                    if not isinstance(source, str) or not source:
                        problems.append(
                            f"price ledger: {row_id} has no failure offer source"
                        )
                        continue
                    failed, offer_problems = _failure(
                        offer, f"{row_id} offer {source} failure"
                    )
                    problems.extend(offer_problems)
                    if failed is not None:
                        blind_offers[source] = failed
        if blind is not None or blind_offers:
            failures[row_id] = RowFailures(price=blind, offers=blind_offers or None)
    updated = raw.get("updated")
    return Ledger(
        rows=rows,
        updated=updated if isinstance(updated, str) else "",
        failures=failures,
    ), problems


def apply_to_rows(
    ledger: Ledger,
    raw_rows: Iterable[dict[str, Any]],
    sources: Mapping[str, object],
) -> list[str]:
    """Put observed values over the authored rows, naming a stale base."""
    by_id = {str(row["id"]): row for row in raw_rows}
    problems: list[str] = []
    for row_id, entry in ledger.rows.items():
        row = by_id.get(row_id)
        if row is None:
            problems.append(f"price ledger: {row_id} is not a row")
            continue
        offers = row.get("offers") or ()
        if offers:
            if entry.price is not None:
                problems.append(
                    f"price ledger: {row_id} has a price, but its offers are the price"
                )
            by_source = {str(offer["src"]): offer for offer in offers}
            for source, observed in (entry.offers or {}).items():
                offer = by_source.get(source)
                if offer is None:
                    problems.append(
                        f"price ledger: {row_id} has no offer from {source}"
                    )
                    continue
                if source not in sources:
                    problems.append(
                        f"price ledger: {row_id} offer {source} is not in the source register"
                    )
                    continue
                if abs(float(offer["price"]) - observed.base) >= 0.005:
                    problems.append(
                        f"price ledger: {row_id} offer {source} base is "
                        f"{observed.base:.2f}, but the authored price is "
                        f"{float(offer['price']):.2f}; remove or re-observe the entry"
                    )
                    continue
                if observed.price is not None:
                    offer["price"] = observed.price
                if observed.in_stock is not None:
                    offer["in_stock"] = observed.in_stock
                offer["checked_iso"] = observed.checked
            continue
        if entry.offers:
            problems.append(f"price ledger: {row_id} has offers, but the row does not")
            continue
        if entry.price is None:
            continue
        if str(row["price_src"]) not in sources:
            problems.append(
                f"price ledger: {row_id} price source {row['price_src']} is not registered"
            )
            continue
        if abs(float(row["price"]) - entry.price.base) >= 0.005:
            problems.append(
                f"price ledger: {row_id} base is {entry.price.base:.2f}, but the "
                f"authored price is {float(row['price']):.2f}; remove or re-observe the entry"
            )
            continue
        if entry.price.price is not None:
            row["price"] = entry.price.price
        if entry.price.in_stock is False:
            row["price_check"] = True
        row["checked_iso"] = entry.price.checked
        row["price_note"] = note_with_date(
            str(row["price_note"]), entry.price.checked
        )
    return problems


def write(ledger: Ledger, path: Path = LEDGER_PATH, updated: str = "") -> None:
    """Replace the ledger atomically, so a crash cannot leave half a file."""
    data: dict[str, Any] = {
        "version": VERSION,
        "updated": updated or ledger.updated,
        "rows": {
            row_id: entry.to_json()
            for row_id, entry in sorted(ledger.rows.items())
        },
    }
    if ledger.failures:
        data["failures"] = {
            row_id: entry.to_json()
            for row_id, entry in sorted(ledger.failures.items())
        }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(data, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)
