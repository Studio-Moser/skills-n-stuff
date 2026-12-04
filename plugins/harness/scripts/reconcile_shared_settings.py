#!/usr/bin/env python3
"""Migrate shared Claude settings to the Harness control-plane plugin.

Also keeps the Harness secret deny rules in `permissions.deny`, so on every synced
machine Claude can never read a `.env` file, an SSH key, or the agent-secrets store.
Deny rules are checked before allow rules and before the auto-mode classifier. Rules
already present are kept; Harness only adds the missing ones. `--check` prints a
SETTINGS_PLAN line for rules a run would add; they do not fail the check.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import sys
import tempfile


RETIRED = "machine@studio-moser"
CURRENT = "harness@studio-moser"
SECRET_DENY = (
    "Read(//**/.env)",
    "Read(//**/.env.*)",
    "Read(~/.ssh/**)",
    "Read(~/.config/agent-secrets/**)",
)


def load(path: Path) -> dict:
    if path.is_symlink():
        raise ValueError("refusing a symlink settings file")
    try:
        data = json.loads(path.read_text())
    except Exception as error:
        raise ValueError(f"invalid JSON ({type(error).__name__})") from error
    if not isinstance(data, dict):
        raise ValueError("top level must be an object")
    enabled = data.get("enabledPlugins", {})
    if not isinstance(enabled, dict):
        raise ValueError("enabledPlugins must be an object")
    permissions = data.get("permissions", {})
    if not isinstance(permissions, dict):
        raise ValueError("permissions must be an object")
    deny = permissions.get("deny", [])
    if not isinstance(deny, list) or not all(isinstance(rule, str) for rule in deny):
        raise ValueError("permissions.deny must be a list of strings")
    return data


def missing_deny(data: dict) -> list[str]:
    present = set(data.get("permissions", {}).get("deny", []))
    return [rule for rule in SECRET_DENY if rule not in present]


def write_atomic(path: Path, data: dict) -> None:
    mode = stat.S_IMODE(path.stat().st_mode)
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, prefix=f".{path.name}.", delete=False
    ) as handle:
        temporary = Path(handle.name)
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    try:
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    check = bool(argv and argv[0] == "--check")
    names = argv[1:] if check else argv
    if not names:
        print(
            "usage: reconcile_shared_settings.py [--check] <settings.json> [...]",
            file=sys.stderr,
        )
        return 2

    loaded: list[tuple[Path, dict]] = []
    failures: list[str] = []
    for name in names:
        path = Path(name)
        try:
            data = load(path)
        except ValueError as error:
            failures.append(f"{path}: {error}")
            continue
        enabled = data.setdefault("enabledPlugins", {})
        if check and (RETIRED in enabled or enabled.get(CURRENT) is not True):
            failures.append(f"{path}: Harness is not the sole enabled control-plane plugin")
        if check and missing_deny(data):
            print(f"SETTINGS_PLAN=add {path}: {', '.join(missing_deny(data))}")
        loaded.append((path, data))

    if failures:
        for failure in failures:
            print(f"SETTINGS_STATE=failed: {failure}", file=sys.stderr)
        return 1
    if check:
        return 0

    for path, data in loaded:
        enabled = data.setdefault("enabledPlugins", {})
        enabled.pop(RETIRED, None)
        enabled[CURRENT] = True
        missing = missing_deny(data)
        if missing:
            data.setdefault("permissions", {}).setdefault("deny", []).extend(missing)
        write_atomic(path, data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
