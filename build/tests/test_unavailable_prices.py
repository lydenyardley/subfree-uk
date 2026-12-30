"""Products that lose their price still build, and sort last.

Four weekly refreshes failed in November and December 2026 when a shop hid a
price: first the build raised an error for prose that printed that price, then
the printers page check read the order wrongly. Each case copies the tracked
files to a temporary directory, marks the cheapest priced product in each
category out of stock in the ledger, and rebuilds there, so the working tree
is not touched.
"""

from __future__ import annotations

import functools
import http.server
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build"
sys.path.insert(0, str(BUILD))

import rows  # noqa: E402
from catalog import CATEGORIES  # noqa: E402


def cheapest_priced_rows() -> dict[str, dict]:
    chosen = {}
    for cat in CATEGORIES:
        priced = [
            row for row in rows.ROWS
            if row["cat"] == cat["slug"] and not row.get("price_check")
        ]
        chosen[cat["slug"]] = min(priced, key=lambda row: row["price"])
    return chosen


class UnavailablePriceTest(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory[str]
    copy: Path
    cheapest: dict[str, dict]
    build: subprocess.CompletedProcess[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="subfree-unavailable-")
        cls.copy = Path(cls._tmp.name) / "site"
        listed = subprocess.run(
            ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
        ).stdout.decode("utf-8")
        for name in filter(None, listed.split("\0")):
            target = cls.copy / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, target)
        cls.cheapest = cheapest_priced_rows()
        ledger_path = cls.copy / "build" / "price_ledger.json"
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        for row in cls.cheapest.values():
            entry = ledger["rows"].setdefault(row["id"], {}).setdefault("price", {})
            entry["in_stock"] = False
        ledger_path.write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8", newline="\n")
        cls.build = subprocess.run(
            [sys.executable, "build/build.py"],
            cwd=cls.copy,
            capture_output=True,
            text=True,
            check=False,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def page_for(self, slug: str) -> str:
        cat = next(c for c in CATEGORIES if c["slug"] == slug)
        return (self.copy / cat["page"]).read_text(encoding="utf-8")

    def test_build_succeeds_when_each_cheapest_product_loses_its_price(self) -> None:
        self.assertEqual(self.build.returncode, 0, self.build.stdout + self.build.stderr)

    def test_generated_pages_omit_the_unavailable_prices(self) -> None:
        self.assertEqual(self.build.returncode, 0, self.build.stdout + self.build.stderr)
        for slug, row in self.cheapest.items():
            html = self.page_for(slug)
            match = re.search(
                rf'<tbody class="item" id="m-{re.escape(row["id"])}"[^>]*>', html
            )
            self.assertIsNotNone(match, f"{slug}: {row['id']} is missing from its page")
            assert match is not None
            tag = match.group(0)
            self.assertIn('data-chk="1"', tag, f"{slug}: {row['id']} is not marked Check price")
            self.assertIn('data-price=""', tag, f"{slug}: {row['id']} still carries a price")
            body = html[match.end():html.index("</tbody>", match.end())]
            self.assertIn("Check price", body, f"{slug}: {row['id']} does not say Check price")
            price = f"£{row['price']:,.2f}"
            self.assertNotIn(
                f">{price}<", body, f"{slug}: {row['id']} still prints {price}"
            )

    def test_unavailable_cheapest_product_sorts_last_by_price(self) -> None:
        self.assertEqual(self.build.returncode, 0, self.build.stdout + self.build.stderr)
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright is not installed")
        handler = functools.partial(
            http.server.SimpleHTTPRequestHandler, directory=str(self.copy)
        )
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}/"
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                for cat in CATEGORIES:
                    row = self.cheapest[cat["slug"]]
                    page = browser.new_page(viewport={"width": 1280, "height": 900})
                    page.goto(base + cat["page"], wait_until="load")
                    page.select_option("#sort", "price")
                    page.wait_for_timeout(200)
                    order = page.eval_on_selector_all(
                        "tbody.item:not([hidden])",
                        "els => els.map(e => [e.dataset.id, e.dataset.chk === '1'])",
                    )
                    ids = [item[0] for item in order]
                    unavailable = [item[1] for item in order]
                    self.assertIn(row["id"], ids, f"{cat['page']} does not show {row['id']}")
                    self.assertTrue(
                        unavailable[ids.index(row["id"])],
                        f"{cat['page']} does not mark {row['id']} as Check price",
                    )
                    # Every Check price row, this one included, comes after every priced row.
                    first_unavailable = unavailable.index(True) if True in unavailable else len(order)
                    self.assertTrue(
                        all(unavailable[first_unavailable:]),
                        f"{cat['page']} sorts a priced row after a Check price row: {ids}",
                    )
                    self.assertGreaterEqual(
                        ids.index(row["id"]),
                        first_unavailable,
                        f"{cat['page']} does not sort the unavailable {row['id']} last: {ids}",
                    )
                    self.assertFalse(
                        unavailable[0], f"{cat['page']} sorts a Check price row first: {ids}"
                    )
                    page.close()
                browser.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
