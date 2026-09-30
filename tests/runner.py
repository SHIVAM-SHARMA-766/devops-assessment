"""Tiny assertion harness: readable output, exit code, no pytest dependency
on the host. Every suite reports pass/fail per check so a regression run shows
exactly which behaviour broke."""
from __future__ import annotations

import os
import sys
import traceback

import sweep as _sweep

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
    """Run a suite and take its data with it when it goes.

    A suite that leaves exams and candidates behind is only tolerable while the
    only way to run one is through a wrapper that tidies up afterwards. Running
    a single suite while fixing it is the common case, so the tidying belongs
    here. KEEP_TEST_DATA=1 keeps everything, for when the state is the thing
    being inspected.
    """
    _sweep.refuse_if_live()
    keep = os.environ.get("KEEP_TEST_DATA") == "1"
    before = None if keep else _sweep.snapshot()
    try:
        main()
    except Exception:
        traceback.print_exc()
        _results.append(("suite raised an exception", False, "see traceback"))
    finally:
        if before:
            _sweep.sweep(before)
    return report(main.__doc__ or "suite")


def die(message: str):
    print(f"FATAL: {message}", file=sys.stderr)
    sys.exit(2)
