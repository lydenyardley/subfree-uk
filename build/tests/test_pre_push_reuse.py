"""The pre-push hook reuses the price refresh's full audit only for the same clean tree.

The hook cases call `build/check_push.py`, which `.githooks/pre-push` runs,
with the pushed refs on stdin, inside a temporary clone. The refresh cases run
the real `price_refresh.py` against a local bare remote, with the price probe,
the build and the audit replaced by stubs that log each call, so no shop is
read and the full audit's two minutes are not spent on each case. Every setup
commit in the clone goes through the clone's own hooks.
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
COPIED = (
    ".githooks/pre-commit",
    ".githooks/pre-push",
    "build/check_staged.py",
    "build/check_push.py",
    "build/price_refresh.py",
)
AUDITED_TREE = "SUBFREE_AUDITED_TREE"

STUB_CHECK = '''import os, sys
from pathlib import Path
log = Path(os.environ.get("STUB_AUDIT_LOG") or os.devnull)
with log.open("a", encoding="utf-8") as handle:
    handle.write(" ".join(sys.argv[1:]) or "full")
    handle.write("\\n")
if "--fast" not in sys.argv and os.environ.get("STUB_AUDIT_FAILS"):
    print("stub audit failed")
    sys.exit(1)
print("stub audit ok")
'''

STUB_WATCH = '''import json, sys
from pathlib import Path
if "--coverage" in sys.argv:
    sys.exit(0)
if "--apply" in sys.argv and not os.environ.get("STUB_NO_CHANGE"):
    path = Path(__file__).with_name("price_ledger.json")
    ledger = json.loads(path.read_text(encoding="utf-8"))
    ledger["stub_runs"] = ledger.get("stub_runs", 0) + 1
    path.write_text(json.dumps(ledger, indent=2) + "\\n", encoding="utf-8")
'''

STUB_BUILD = '''import sys
sys.exit(0)
'''


def git(repo: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        text=True,
        capture_output=True,
        check=False,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0", **(env or {})},
    )


def commit_setup(repo: Path, message: str) -> None:
    git(repo, "add", "-A")
    # Once these files are committed, the clone already matches them and the
    # baseline commit has nothing to record.
    if not git(repo, "status", "--porcelain").stdout.strip():
        return
    done = git(repo, "commit", "--quiet", "-m", message)
    if done.returncode:
        raise AssertionError(f"setup commit failed: {done.stdout}{done.stderr}")


class PrePushReuseTest(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory[str]
    base: Path
    remote: Path
    log: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="subfree-push-")
        top = Path(cls._tmp.name)
        cls.base = top / "clone"
        cls.remote = top / "remote.git"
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
        commit_setup(cls.base, "test: baseline")
        cls.baseline = git(cls.base, "rev-parse", "HEAD").stdout.strip()
        subprocess.run(["git", "init", "--quiet", "--bare", "-b", "main", str(cls.remote)], check=True)
        git(cls.base, "remote", "set-url", "origin", str(cls.remote))

    baseline: str

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def setUp(self) -> None:
        git(self.base, "checkout", "--quiet", "--force", "main")
        git(self.base, "reset", "--quiet", "--hard", self.baseline)
        git(self.base, "clean", "-fdq")
        self.log = Path(self._tmp.name) / "audit-calls.log"
        if self.log.exists():
            self.log.unlink()
        # Each case starts with the remote level with the baseline. Moving the
        # bare remote's ref directly sends nothing, so no hook runs here.
        moved = git(self.remote, "fetch", "--quiet", "--update-shallow", "--force", str(self.base), "+refs/heads/main:refs/heads/main")
        self.assertEqual(moved.returncode, 0, moved.stderr)
        git(self.base, "branch", "--set-upstream-to=origin/main")

    # Hook cases -----------------------------------------------------------

    def hook(self, audited: str | None, local_sha: str | None = None) -> subprocess.CompletedProcess[str]:
        sha = local_sha or git(self.base, "rev-parse", "HEAD").stdout.strip()
        line = f"refs/heads/main {sha} refs/heads/main {'0' * 40}\n"
        env = {k: v for k, v in os.environ.items() if k != AUDITED_TREE}
        env["STUB_AUDIT_LOG"] = str(self.log)
        if audited is not None:
            env[AUDITED_TREE] = audited
        return subprocess.run(
            [sys.executable, "build/check_push.py", "origin", str(self.remote)],
            cwd=self.base,
            input=line,
            text=True,
            capture_output=True,
            check=False,
            env=env,
        )

    def full_audits(self) -> int:
        if not self.log.exists():
            return 0
        return sum(1 for line in self.log.read_text(encoding="utf-8").splitlines() if line.strip() == "full")

    def head_tree(self) -> str:
        return git(self.base, "rev-parse", "HEAD^{tree}").stdout.strip()

    def stub_audit(self) -> None:
        """Commit the logging stub, so the clone starts clean with it in place."""
        (self.base / "build" / "check.py").write_text(STUB_CHECK, encoding="utf-8", newline="\n")
        commit_setup(self.base, "test: stub the audit")
        git(self.base, "update-index", "-q", "--refresh")
        self.assertEqual(git(self.base, "status", "--porcelain").stdout.strip(), "")
        if self.log.exists():
            self.log.unlink()

    def edit_readme(self, note: str) -> None:
        readme = self.base / "README.md"
        readme.write_text(readme.read_text(encoding="utf-8") + f"\n{note}\n", encoding="utf-8")

    def test_identical_clean_tree_with_matching_record_skips(self) -> None:
        self.stub_audit()
        result = self.hook(self.head_tree())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.full_audits(), 0, result.stdout + result.stderr)
        self.assertIn("skipping the repeat", result.stdout)

    def test_dirty_tree_runs_the_full_audit(self) -> None:
        self.stub_audit()
        self.edit_readme("Uncommitted.")
        result = self.hook(self.head_tree())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.full_audits(), 1, result.stdout + result.stderr)

    def test_changed_tree_runs_the_full_audit(self) -> None:
        audited = self.head_tree()
        self.edit_readme("Committed later.")
        commit_setup(self.base, "test: later commit")
        self.assertNotEqual(self.head_tree(), audited)
        self.stub_audit()
        result = self.hook(audited)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.full_audits(), 1, result.stdout + result.stderr)

    def test_mismatched_tree_id_runs_the_full_audit(self) -> None:
        self.stub_audit()
        result = self.hook("f" * 40)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.full_audits(), 1, result.stdout + result.stderr)

    def test_missing_record_runs_the_full_audit(self) -> None:
        self.stub_audit()
        result = self.hook(None)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.full_audits(), 1, result.stdout + result.stderr)

    def test_pushing_a_different_ref_runs_the_full_audit(self) -> None:
        audited = self.head_tree()
        git(self.base, "checkout", "--quiet", "-b", "other")
        self.edit_readme("Other branch.")
        commit_setup(self.base, "test: other branch")
        other = git(self.base, "rev-parse", "HEAD").stdout.strip()
        git(self.base, "checkout", "--quiet", "main")
        self.stub_audit()
        result = self.hook(audited, local_sha=other)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.full_audits(), 1, result.stdout + result.stderr)

    # Refresh cases --------------------------------------------------------

    def stub_refresh(self) -> None:
        build = self.base / "build"
        (build / "check.py").write_text(STUB_CHECK, encoding="utf-8", newline="\n")
        (build / "price_watch.py").write_text("import os\n" + STUB_WATCH, encoding="utf-8", newline="\n")
        (build / "build.py").write_text(STUB_BUILD, encoding="utf-8", newline="\n")
        commit_setup(self.base, "test: stub the refresh steps")
        stub_head = git(self.base, "rev-parse", "HEAD").stdout.strip()
        moved = git(self.remote, "fetch", "--quiet", "--update-shallow", "--force", str(self.base), "+HEAD:refs/heads/main")
        self.assertEqual(moved.returncode, 0, moved.stderr)
        git(self.base, "update-index", "-q", "--refresh")
        self.assertEqual(git(self.base, "status", "--porcelain").stdout.strip(), "")
        if self.log.exists():
            self.log.unlink()

    def refresh(self, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        clean_env = {k: v for k, v in os.environ.items() if k != AUDITED_TREE}
        clean_env["STUB_AUDIT_LOG"] = str(self.log)
        return subprocess.run(
            [sys.executable, "build/price_refresh.py", *args],
            cwd=self.base,
            text=True,
            capture_output=True,
            check=False,
            env={**clean_env, **(env or {})},
        )

    def test_successful_refresh_runs_one_full_audit(self) -> None:
        self.stub_refresh()
        before = git(self.base, "rev-parse", "HEAD").stdout.strip()
        result = self.refresh()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotEqual(git(self.base, "rev-parse", "HEAD").stdout.strip(), before, result.stdout)
        pushed = git(self.remote, "rev-parse", "refs/heads/main").stdout.strip()
        self.assertEqual(pushed, git(self.base, "rev-parse", "HEAD").stdout.strip(), result.stdout)
        self.assertEqual(self.full_audits(), 1, result.stdout + result.stderr)

    def test_no_push_still_runs_the_full_audit_before_committing(self) -> None:
        self.stub_refresh()
        before = git(self.base, "rev-parse", "HEAD").stdout.strip()
        result = self.refresh("--no-push")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotEqual(git(self.base, "rev-parse", "HEAD").stdout.strip(), before, result.stdout)
        self.assertEqual(self.full_audits(), 1, result.stdout + result.stderr)

    def test_failed_first_audit_commits_and_pushes_nothing(self) -> None:
        self.stub_refresh()
        before = git(self.base, "rev-parse", "HEAD").stdout.strip()
        remote_before = git(self.remote, "rev-parse", "refs/heads/main").stdout.strip()
        result = self.refresh(env={"STUB_AUDIT_FAILS": "1"})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("stub audit failed", result.stdout + result.stderr)
        self.assertEqual(git(self.base, "rev-parse", "HEAD").stdout.strip(), before)
        self.assertEqual(git(self.remote, "rev-parse", "refs/heads/main").stdout.strip(), remote_before)

    def test_retry_of_pending_commit_runs_the_full_audit(self) -> None:
        self.stub_refresh()
        committed = self.refresh("--no-push")
        self.assertEqual(committed.returncode, 0, committed.stdout + committed.stderr)
        if self.log.exists():
            self.log.unlink()
        retried = self.refresh(env={"STUB_NO_CHANGE": "1"})
        self.assertEqual(retried.returncode, 0, retried.stdout + retried.stderr)
        pushed = git(self.remote, "rev-parse", "refs/heads/main").stdout.strip()
        self.assertEqual(pushed, git(self.base, "rev-parse", "HEAD").stdout.strip(), retried.stdout)
        self.assertGreaterEqual(self.full_audits(), 1, retried.stdout + retried.stderr)
        self.assertNotIn("skipping the repeat", retried.stdout + retried.stderr)


if __name__ == "__main__":
    unittest.main()
