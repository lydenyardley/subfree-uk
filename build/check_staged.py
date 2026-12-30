#!/usr/bin/env python3
"""Run the browser-free pre-commit checks on the content being committed.

The pre-commit hook calls this. `check.py --fast` rebuilds the site and fails
when a generated file is stale, but it reads the working tree. A commit takes
its content from the index, so a source staged without its regenerated files
could pass on a second attempt once the first attempt had rebuilt the working
tree. This exports the index Git is committing, which is the temporary index
for `git commit -a` and path-specific commits (`GIT_INDEX_FILE`), into a
temporary directory and runs the fast check there. Unstaged edits, including
another agent's working files, are neither read nor changed.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# The generator writes 404.html in text mode, so on Windows that file has CRLF
# in a checkout while the index stores LF.
PLATFORM_NEWLINE_FILES = ("404.html",)


def git(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=False)


def restore_platform_newlines(snapshot: Path) -> None:
    """Give files written in text mode the line endings a checkout here has.

    The export holds the index bytes, which store LF. Checking the file out
    through Git's filters applies the conversion a clone on this platform gets.
    """
    if os.name != "nt":
        return
    for name in PLATFORM_NEWLINE_FILES:
        target = snapshot / name
        if not target.exists():
            continue
        checked_out = git("cat-file", "--filters", f":{name}")
        if not checked_out.returncode:
            target.write_bytes(checked_out.stdout)


def main() -> int:
    snapshot = Path(tempfile.mkdtemp(prefix="subfree-index-"))
    try:
        # checkout-index reads GIT_INDEX_FILE when Git set it for this commit.
        # Without conversion it writes the index bytes, so autocrlf cannot turn
        # every LF file into CRLF and make the rebuild look stale.
        prefix = snapshot.as_posix().rstrip("/") + "/"
        export = git(
            "-c", "core.autocrlf=false", "-c", "core.eol=lf",
            "checkout-index", "--all", f"--prefix={prefix}",
        )
        if export.returncode:
            print("pre-commit: could not export the index to check it")
            print(export.stderr.decode(errors="replace").strip())
            return 1
        restore_platform_newlines(snapshot)
        checker = snapshot / "build" / "check.py"
        if not checker.exists():
            print("pre-commit: the index has no build/check.py to run")
            return 1
        result = subprocess.run(
            [sys.executable, str(checker), "--fast"],
            cwd=snapshot,
            text=True,
            capture_output=True,
            check=False,
        )
        sys.stdout.write(result.stdout)
        sys.stderr.write(result.stderr)
        if result.returncode:
            stale = [
                line.split("rebuild changed ", 1)[1].split(";", 1)[0]
                for line in result.stdout.splitlines()
                if "rebuild changed " in line
            ]
            print()
            if stale:
                print(
                    "pre-commit: the content being committed has stale generated files: "
                    + "; ".join(stale)
                )
            print(
                "pre-commit: checked the staged index, not the working tree. "
                "Run python build/build.py, stage the regenerated files, and commit again."
            )
        return result.returncode
    finally:
        shutil.rmtree(snapshot, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
