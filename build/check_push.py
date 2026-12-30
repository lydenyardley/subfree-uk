#!/usr/bin/env python3
"""Run the full pre-push audit, unless this push carries a tree that just passed it.

The local price refresh runs the full audit before it commits. Its own push
then ran the same audit again, about two minutes on 20 and 27 December. After
committing, the refresh compares the committed tree with the working tree that
passed the audit. When they match, it passes that tree id to its push in
`SUBFREE_AUDITED_TREE`.

The audit is skipped only when that variable names a tree, the working tree is
clean, and every commit being pushed has exactly that tree. Any other push,
including a retry of pending commits or a push with uncommitted changes, runs
the full audit. CI is unchanged.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUDITED_TREE = "SUBFREE_AUDITED_TREE"


def git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=ROOT, text=True, capture_output=True, check=False
    )


def pushed_commits(lines: list[str]) -> list[str]:
    """Local commit ids from the pre-push lines, without deleted refs."""
    commits = []
    for line in lines:
        parts = line.split()
        if len(parts) < 2:
            continue
        local_sha = parts[1]
        if set(local_sha) == {"0"}:
            continue
        commits.append(local_sha)
    return commits


def reuse_reason(lines: list[str], audited: str | None) -> str | None:
    """Why this push may skip the audit, or None when it must run."""
    if not audited:
        return None
    status = git("status", "--porcelain")
    if status.returncode or status.stdout.strip():
        return None
    commits = pushed_commits(lines)
    if not commits:
        return None
    for commit in commits:
        tree = git("rev-parse", f"{commit}^{{tree}}")
        if tree.returncode or tree.stdout.strip() != audited:
            return None
    return audited


def main() -> int:
    lines = sys.stdin.read().splitlines()
    reason = reuse_reason(lines, os.environ.get(AUDITED_TREE))
    if reason:
        print(f"pre-push: tree {reason[:12]} passed the full audit before this commit; skipping the repeat")
        return 0
    return subprocess.run([sys.executable, str(ROOT / "build" / "check.py")], cwd=ROOT).returncode


if __name__ == "__main__":
    sys.exit(main())
