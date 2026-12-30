"""The Monday price workflow files its report from one scan and opens no pull request.

Lyden decided on 30 December 2026 that the Monday GitHub workflow should only
file its report, because the Sunday local refresh already applies prices and
pushes to main. The workflow used to run the price scan twice, once to report
and once with --apply before opening a pull request.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "refresh.yml"


def job_names(text: str) -> list[str]:
    """Job ids are the two-space keys under `jobs:`."""
    body = text.split("\njobs:\n", 1)[1]
    return re.findall(r"^  ([A-Za-z0-9_-]+):\s*$", body, flags=re.MULTILINE)


class MondayWorkflowTest(unittest.TestCase):
    text: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.text = WORKFLOW.read_text(encoding="utf-8").replace("\r\n", "\n")

    def test_one_price_scan(self) -> None:
        scans = re.findall(r"python build/price_watch\.py[^\n]*", self.text)
        self.assertEqual(len(scans), 1, f"expected one price scan, found {scans}")
        self.assertNotIn("--apply", scans[0], "the Monday scan must only report")

    def test_no_pull_request_step(self) -> None:
        for marker in ("gh pr create", "pull-requests: write", "contents: write", "price-update/"):
            self.assertNotIn(marker, self.text, f"the workflow still has {marker!r}")
        self.assertEqual(job_names(self.text), ["recheck"], "the workflow should have only the report job")

    def test_report_is_still_filed(self) -> None:
        self.assertIn("gh issue create", self.text)
        self.assertIn("python build/refresh.py", self.text)
        self.assertIn("python build/lineup_feed.py", self.text)
        self.assertIn("python build/links.py", self.text)


if __name__ == "__main__":
    unittest.main()
