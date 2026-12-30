"""The pre-commit hook checks the index being committed, not the working tree.

Each case builds a temporary clone of this repository, copies in the hook and
checker as they are in the working tree, and runs real `git commit` commands.
The clone keeps the caller's own files out of the result.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COPIED = (".githooks/pre-commit", "build/check_staged.py")


def git(repo: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        text=True,
        capture_output=True,
        check=False,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0", **(env or {})},
    )


class PreCommitIndexTest(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory[str]
    base: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="subfree-hook-")
        cls.base = Path(cls._tmp.name) / "clone"
        cloned = subprocess.run(
            ["git", "clone", "--quiet", "--local", "--no-hardlinks", str(ROOT), str(cls.base)],
            text=True,
            capture_output=True,
            check=False,
        )
        if cloned.returncode:
            raise unittest.SkipTest(f"cannot clone the repository: {cloned.stderr.strip()}")
        for name in COPIED:
            source = ROOT / name
            if source.exists():
                shutil.copy2(source, cls.base / name)
        git(cls.base, "config", "core.hooksPath", ".githooks")
        git(cls.base, "config", "user.name", "Hook Test")
        git(cls.base, "config", "user.email", "hook-test@example.invalid")
        git(cls.base, "config", "commit.gpgsign", "false")
        # The copied hook is part of the baseline the cases start from.
        git(cls.base, "add", "-A")
        git(cls.base, "commit", "--quiet", "--no-verify", "-m", "test: baseline")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def setUp(self) -> None:
        git(self.base, "reset", "--quiet", "--hard", "HEAD")
        git(self.base, "clean", "-fdq")

    def change_one_price(self) -> None:
        """Edit a ledger price so the generated pages no longer match it."""
        path = self.base / "build" / "price_ledger.json"
        ledger = json.loads(path.read_text(encoding="utf-8"))
        entry = ledger["rows"]["amazfit-helio"]["price"]
        entry["price"] = round(float(entry.get("price", entry["base"])) + 7, 2)
        path.write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8", newline="\n")

    def build(self) -> None:
        built = subprocess.run(
            [sys.executable, "build/build.py"],
            cwd=self.base,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(built.returncode, 0, built.stderr)

    def commit(self, *args: str) -> subprocess.CompletedProcess[str]:
        return git(self.base, "commit", "-m", "test: hook case", *args)

    def head(self) -> str:
        return git(self.base, "rev-parse", "HEAD").stdout.strip()

    def test_fully_staged_change_passes(self) -> None:
        before = self.head()
        self.change_one_price()
        self.build()
        git(self.base, "add", "-A")
        result = self.commit()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotEqual(self.head(), before)

    def test_source_staged_without_regenerated_files_fails_twice(self) -> None:
        before = self.head()
        self.change_one_price()
        git(self.base, "add", "build/price_ledger.json")
        first = self.commit()
        self.assertNotEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertIn("rebuild changed", first.stdout + first.stderr)
        second = self.commit()
        self.assertNotEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertIn("rebuild changed", second.stdout + second.stderr)
        self.assertEqual(self.head(), before)

    def test_unstaged_unrelated_edit_does_not_change_a_valid_index(self) -> None:
        readme = self.base / "README.md"
        readme.write_text(readme.read_text(encoding="utf-8") + "\nHook test note.\n", encoding="utf-8")
        git(self.base, "add", "README.md")
        # An unstaged price edit would make the working tree stale once rebuilt.
        self.change_one_price()
        result = self.commit()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        committed = git(self.base, "show", "--name-only", "--format=", "HEAD").stdout.split()
        self.assertEqual(committed, ["README.md"])

    def test_commit_all_stages_tracked_changes_before_the_check(self) -> None:
        self.change_one_price()
        self.build()
        result = self.commit("-a")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_commit_all_with_a_stale_generated_file_fails(self) -> None:
        before = self.head()
        self.change_one_price()
        result = self.commit("-a")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.head(), before)

    def test_path_specific_commit_checks_only_the_named_paths(self) -> None:
        # Git builds a temporary index holding HEAD plus the named path.
        readme = self.base / "README.md"
        readme.write_text(readme.read_text(encoding="utf-8") + "\nPath commit note.\n", encoding="utf-8")
        self.change_one_price()
        result = self.commit("--", "README.md")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        committed = git(self.base, "show", "--name-only", "--format=", "HEAD").stdout.split()
        self.assertEqual(committed, ["README.md"])


if __name__ == "__main__":
    unittest.main()
