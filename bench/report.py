#!/usr/bin/env python3
"""Confidence intervals, per-repository results and the README chart.

Checks from one repository and starting commit are correlated, so intervals come
from resampling those groups, not individual checks.
"""

import gzip
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHOWN = [
    ("file-hash", "Hash the whole file"),
    ("line-range", "Compare the same line numbers"),
    ("symbol-hash", "Hash the function or class"),
    ("symbol-ast-hash", "Hash its syntax tree"),
    ("line-search", "Search for the cited text"),
    ("cogni", "Cogni: check the facts"),
]


def rates(counts):
    tp, fn, fp, tn = counts
    return tp / (tp + fn), fp / (fp + tn)


def tally(rows, name):
    c = [0, 0, 0, 0]
    for r in rows:
        stale, flag = not r["true"], r["flag"][name]
        c[(0 if flag else 1) if stale else (2 if flag else 3)] += 1
    return c


def interval(rows, name, rounds=2000):
    groups = defaultdict(list)
    for r in rows:
        groups[r["repo"], r["base"]].append(r)
    parts = [tally(g, name) for g in groups.values()]
    rng = random.Random(0)
    samples = [
        rates([sum(col) for col in zip(*rng.choices(parts, k=len(parts)))]) for _ in range(rounds)
    ]
    out = []
    for i in range(2):
        values = sorted(s[i] for s in samples)
        out.append((values[int(0.025 * rounds)], values[int(0.975 * rounds)]))
    return out


def chart(scores):
    width, left, top, row = 760, 232, 74, 38
    scale = (width - left - 190) / max(s[1] for s in scores.values())
    height = top + row * len(SHOWN) + 20
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
        f'height="{height}" font-family="system-ui,-apple-system,Segoe UI,sans-serif" role="img" '
        'aria-label="False alarm rate of each staleness detector">',
        f'<rect width="{width}" height="{height}" rx="8" fill="#fcfcfb"/>',
        '<text x="20" y="30" font-size="16" font-weight="600" fill="#0b0b0b">'
        "False alarms: still-true memories wrongly flagged as outdated</text>",
        '<text x="20" y="52" font-size="12.5" fill="#52514e">'
        "Lower is better. On the right: share of "
        "truly outdated memories each method caught.</text>",
    ]
    for i, (name, label) in enumerate(SHOWN):
        caught, alarm = scores[name]
        y = top + i * row
        w = max(4, alarm * scale)
        fill = "#2a78d6" if name == "cogni" else "#b4b2aa"
        weight = 600 if name == "cogni" else 400
        out += [
            f'<text x="{left - 12}" y="{y + 17}" font-size="13" font-weight="{weight}" '
            f'text-anchor="end" fill="#0b0b0b">{label}</text>',
            f'<path d="M{left} {y + 3}h{w - 4:.1f}a4 4 0 0 1 4 4v12'
            f'a4 4 0 0 1-4 4h-{w - 4:.1f}z" fill="{fill}"/>',
            f'<text x="{left + w + 8:.1f}" y="{y + 17}" font-size="13" font-weight="{weight}" '
            f'fill="#0b0b0b">{alarm:.1%}</text>',
            f'<text x="{width - 20}" y="{y + 17}" font-size="12.5" text-anchor="end" '
            f'fill="#52514e">caught {caught:.1%}</text>',
        ]
    return "\n".join(out + ["</svg>"]) + "\n"


def main(rows_file, draw=False):
    data = Path(rows_file).read_bytes()
    if rows_file.endswith(".gz"):
        data = gzip.decompress(data)
    rows = [json.loads(line) for line in data.decode().splitlines()]
    rows = [r for r in rows if r["style"] == "exact"]
    scores = {name: rates(tally(rows, name)) for name, _ in SHOWN}
    caught_ci, alarm_ci = interval(rows, "cogni")
    print(f"cogni caught {scores['cogni'][0]:.1%} [{caught_ci[0]:.1%}, {caught_ci[1]:.1%}]")
    print(f"cogni false alarms {scores['cogni'][1]:.1%} [{alarm_ci[0]:.1%}, {alarm_ci[1]:.1%}]")
    print("\n| Repository | Checks | Outdated | Caught | False alarms | Text search false alarms |")
    print("|---|---|---|---|---|---|")
    for repo in sorted({r["repo"] for r in rows}):
        mine = [r for r in rows if r["repo"] == repo]
        c = tally(mine, "cogni")
        caught, alarm = rates(c)
        print(
            f"| {repo} | {len(mine)} | {c[0] + c[1]} | {caught:.1%} | {alarm:.1%} | "
            f"{rates(tally(mine, 'line-search'))[1]:.1%} |"
        )
    if draw:
        (ROOT / "docs").mkdir(exist_ok=True)
        (ROOT / "docs" / "false-alarms.svg").write_text(
            chart(scores), encoding="utf-8", newline="\n"
        )


if __name__ == "__main__":
    main(sys.argv[1], "--chart" in sys.argv[2:])
