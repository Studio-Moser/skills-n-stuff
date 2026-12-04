#!/usr/bin/env python3
"""Check that a worker's changed files stay inside the request's allowed paths.

usage: scope-check.py --repo DIR --base REF [--target REF] --allow PATH [--allow PATH ...]

Lists every path changed from BASE to TARGET (a commit), or from BASE to the working
tree including untracked files when TARGET is omitted. A rename counts as a change to
both of its paths. An allowed path is a repository-relative or absolute file,
directory, or glob; `.` allows the whole repository.

Prints SCOPE_STATE=inside, or SCOPE_STATE=outside followed by one `outside: PATH`
line per stray file. Exit 0 inside, 1 outside, 2 for a usage or git error.
"""

from __future__ import annotations

import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import subprocess
import sys


class UsageError(Exception):
    pass


def git(repo: str, *args: str) -> list[str]:
    result = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    if result.returncode:
        raise UsageError(f"git {args[0]} failed: {result.stderr.strip()}")
    return [line for line in result.stdout.split("\0") if line]


def changed(repo: str, base: str, target: str | None) -> set[str]:
    span = [base, target] if target else [base]
    paths = set(git(repo, "diff", "--name-only", "--no-renames", "-z", *span, "--"))
    if not target:
        paths.update(git(repo, "ls-files", "--others", "--exclude-standard", "-z"))
    return paths


def normalize(root: Path, allowed: str) -> str:
    path = Path(allowed)
    if path.is_absolute():
        try:
            allowed = os.path.relpath(path.resolve(), root)
        except ValueError as error:
            raise UsageError(f"allowed path is outside the repository: {allowed}") from error
        if allowed == ".." or allowed.startswith("../"):
            raise UsageError(f"allowed path is outside the repository: {path}")
    allowed = allowed.removeprefix("./").rstrip("/")
    return allowed or "."


def inside(path: str, allowed: list[str]) -> bool:
    return any(a == "." or path == a or path.startswith(a + "/") or fnmatchcase(path, a) for a in allowed)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--target")
    parser.add_argument("--allow", action="append", required=True)
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return 0 if stop.code == 0 else 2
    try:
        root = Path(git(args.repo, "rev-parse", "--show-toplevel")[0].strip()).resolve()
        allowed = [normalize(root, item) for item in args.allow]
        stray = sorted(p for p in changed(str(root), args.base, args.target) if not inside(p, allowed))
    except UsageError as error:
        print(f"SCOPE_STATE=failed: {error}", file=sys.stderr)
        return 2
    if not stray:
        print("SCOPE_STATE=inside")
        return 0
    print("SCOPE_STATE=outside")
    for path in stray:
        print(f"outside: {path}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
