"""Tiny assertion harness: readable output, exit code, no pytest dependency
on the host. Every suite reports pass/fail per check so a regression run shows
exactly which behaviour broke."""
from __future__ import annotations

import sys
import traceback

_results: list[tuple[str, bool, str]] = []


def check(label: str, got, want=True, op: str = "eq") -> bool:
    if op == "eq":
        ok = got == want
    elif op == "ne":
        ok = got != want
    elif op == "in":
        ok = want in got
    elif op == "ge":
        ok = got >= want
    else:
        raise ValueError(op)
    _results.append((label, ok, "" if ok else f"got {got!r} want {want!r}"))
    return ok


def section(name: str) -> None:
    _results.append((f"__section__{name}", True, ""))


def report(title: str) -> int:
    print(f"\n=== {title} ===")
    failures = 0
    for label, ok, detail in _results:
        if label.startswith("__section__"):
            print(f"\n  {label[len('__section__'):]}")
            continue
        if ok:
            print(f"    PASS  {label}")
        else:
            failures += 1
            print(f"    FAIL  {label}  ({detail})")
    total = len([r for r in _results if not r[0].startswith('__section__')])
    print(f"\n  {total - failures}/{total} passed")
    return 1 if failures else 0


def run(main) -> int:
    try:
        main()
    except Exception:
        traceback.print_exc()
        _results.append(("suite raised an exception", False, "see traceback"))
    return report(main.__doc__ or "suite")


def die(message: str):
    print(f"FATAL: {message}", file=sys.stderr)
    sys.exit(2)
