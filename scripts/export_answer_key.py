#!/usr/bin/env python3
"""Write the whole bank out as one Markdown answer key.

Everything a reviewer needs and a candidate must never see: the correct options,
the accepted answers, the hidden test cases, the reference solutions and how each
lab is meant to be solved.

The file is written wherever you point it, and deliberately not into the
repository: an answer key in version control is an answer key in every clone.

    python3 scripts/export_answer_key.py --out ~/answer-key.md
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests"))

TYPE_LABEL = {"mcq": "Multiple choice", "msq": "Multiple select", "short": "Short answer",
              "practical": "Linux lab", "programming": "Programming"}
ORDER = ["mcq", "msq", "short", "practical", "programming"]


def indent(text: str, prefix: str = "> ") -> str:
    return "\n".join(prefix + line if line.strip() else prefix.rstrip()
                     for line in (text or "").strip().splitlines())


def answer_line(entry) -> str:
    """One accepted answer, spelled the way the grader reads it."""
    if isinstance(entry, str):
        return f"`{entry}`"
    value, kind = entry.get("value", ""), entry.get("kind", "text")
    if kind == "regex":
        return f"`/{value}/` *(pattern)*"
    if kind == "number":
        tol = entry.get("tolerance") or 0
        return f"`{value}`" + (f" ±{tol:g} *(number)*" if tol else " *(number)*")
    return f"`{value}`"


def render(q: dict) -> list[str]:
    out: list[str] = []
    bits = [TYPE_LABEL.get(q["type"], q["type"]), q["difficulty"],
            f"{q['marks']:g} mark" + ("" if q["marks"] == 1 else "s")]
    if q.get("negative_marks"):
        bits.append(f"−{q['negative_marks']:g} if wrong")
    if q.get("expected_time_minutes"):
        bits.append(f"~{q['expected_time_minutes']} min")

    out.append(f"### {q['code']} — {q['title']}")
    out.append("")
    out.append(" · ".join(bits) + "  ")
    out.append(f"*Tags: {', '.join(q['tags']) or '—'}*")
    out.append("")
    if q.get("body_md"):
        out.append(indent(q["body_md"]))
        out.append("")
    if q.get("snippet"):
        out.append("```")
        out.append(q["snippet"].rstrip())
        out.append("```")
        out.append("")

    if q["type"] in ("mcq", "msq"):
        out.append("**Options** — ✅ marks the answer" +
                   ("s" if q["type"] == "msq" else "") + ".")
        out.append("")
        for i, o in enumerate(q.get("options", [])):
            mark = "✅" if o["is_correct"] else "▫️"
            out.append(f"{mark} **{chr(65 + i)}.** {o['text']}")
        out.append("")
        if q["type"] == "msq":
            rule = {"all_or_nothing": "All or nothing",
                    "partial_strict": "Partial, any wrong tick scores 0",
                    "partial": "Partial, wrong picks cancel right ones"}
            out.append(f"*Marking: {rule.get(q['msq_scoring'], q['msq_scoring'])}*")
            out.append("")

    if q["type"] == "short":
        out.append("**Accepted answers**")
        out.append("")
        for a in q.get("accepted_answers", []):
            out.append(f"- {answer_line(a)}")
        flags = []
        flags.append("case-insensitive" if not q.get("case_sensitive") else "case-sensitive")
        flags.append("spacing collapsed" if q.get("collapse_whitespace", True)
                     else "spacing must match exactly")
        if q.get("ignore_trailing_slash"):
            flags.append("a trailing slash is ignored")
        flags.append("anything else goes to review" if q.get("review_unmatched")
                     else "anything else is marked wrong")
        out.append("")
        out.append(f"*Compared {', '.join(flags)}.*")
        out.append("")

    if q["type"] == "programming":
        for label, key in [("Input", "input_format"), ("Output", "output_format"),
                           ("Constraints", "constraints")]:
            if q.get(key):
                out.append(f"- **{label}:** " + " ".join(q[key].split()))
        out.append("")
        limit = q.get("time_limit_ms") or 0
        compare = {"trim": "trailing whitespace ignored", "exact": "byte for byte",
                   "tokens": "token by token", "numeric": "numerically, within 1e-6",
                   "checker": "by the author's checker script"}
        facts = [f"{limit / 1000:g}s per test",
                 f"{q.get('memory_mb') or '—'} MB",
                 compare.get(q.get("compare_mode", "trim"), q.get("compare_mode")),
                 "partial credit" if q.get("partial_scoring", True) else "all or nothing"]
        for key, mult in (q.get("language_multipliers") or {}).items():
            facts.append(f"{key} gets {mult:g}× the time")
        out.append(f"*{', '.join(facts)}.*")
        out.append("")
        samples = [t for t in q.get("test_cases", []) if not t["is_hidden"]]
        hidden = [t for t in q.get("test_cases", []) if t["is_hidden"]]
        for title, cases in [("Sample tests (the candidate sees these)", samples),
                             ("Hidden tests (scored)", hidden)]:
            if not cases:
                continue
            out.append(f"**{title}**")
            out.append("")
            out.append("| Name | Input | Expected | Weight |")
            out.append("|---|---|---|---|")
            for t in cases:
                inp = (t["stdin"] or "").replace("\n", " ⏎ ")
                exp = (t["expected_stdout"] or "").replace("\n", " ⏎ ")
                out.append(f"| {t['name']} | `{inp}` | `{exp}` | {t['weight']:g} |")
            out.append("")
        if q.get("reference_solution"):
            language = q.get("reference_language") or "python"
            out.append(f"**Reference solution** ({language})")
            out.append("")
            out.append("```" + language)
            out.append(q["reference_solution"].rstrip())
            out.append("```")
            out.append("")

    if q["type"] == "practical":
        out.append("**How it is answered:** the candidate submits the flag from their own "
                   "machine. The flag is derived per attempt, so no two candidates have the "
                   "same one and a copied flag scores zero.")
        out.append("")

    if q.get("explanation"):
        out.append("**Why / how to solve it**")
        out.append("")
        out.append(indent(q["explanation"]))
        out.append("")
    out.append("---")
    out.append("")
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=os.environ.get("API_BASE", "http://127.0.0.1:8001"))
    parser.add_argument("--admin-email", default=os.environ.get("ADMIN_EMAIL", "admin@example.com"))
    parser.add_argument("--admin-password",
                        default=os.environ.get("ADMIN_PASSWORD", "AdminPass12345"))
    parser.add_argument("--out", default="answer-key.md")
    args = parser.parse_args()

    os.environ["API_BASE"] = args.base
    import importlib, client
    importlib.reload(client)

    api = client.Api()
    if api.login(args.admin_email, args.admin_password).status_code != 200:
        print("Admin login failed.", file=sys.stderr)
        return 1

    listing = api.get("/admin/questions").json()
    full = [api.get(f"/admin/questions/{q['id']}").json() for q in listing]
    api.close()

    by_module: dict[str, list[dict]] = {}
    for q in full:
        by_module.setdefault((q["tags"] or ["untagged"])[0], []).append(q)

    lines = [
        "# Answer key — DevOps Fresher Assessment",
        "",
        "**Confidential.** Correct options, accepted answers, hidden tests and reference "
        "solutions. Do not share this with candidates, and do not commit it to a repository.",
        "",
        f"Generated {datetime.now(timezone.utc):%d %B %Y %H:%M UTC} from {args.base}.",
        "",
        f"{len(full)} questions · {sum(q['marks'] for q in full):g} marks total",
        "",
        "| Module | MCQ | MSQ | Short | Lab | Code | Marks |",
        "|---|---|---|---|---|---|---|",
    ]
    for module in sorted(by_module):
        qs = by_module[module]
        counts = {t: sum(1 for q in qs if q["type"] == t) for t in ORDER}
        lines.append(f"| {module} | {counts['mcq']} | {counts['msq']} | {counts['short']} "
                     f"| {counts['practical']} | {counts['programming']} "
                     f"| {sum(q['marks'] for q in qs):g} |")
    lines.append("")

    for module in sorted(by_module):
        lines.append(f"## {module}")
        lines.append("")
        qs = sorted(by_module[module], key=lambda q: (ORDER.index(q["type"]), q["code"]))
        for q in qs:
            lines += render(q)

    out = os.path.expanduser(args.out)
    with open(out, "w") as fh:
        fh.write("\n".join(lines))
    print(f"{len(full)} questions written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
