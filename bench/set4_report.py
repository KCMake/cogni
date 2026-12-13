#!/usr/bin/env python3
# ruff: noqa: E501
"""Pool the fourth unseen set (bench/PREREGISTRATION-v6-set4.md) and judge its hypotheses.

Real run:
    set4_report.py --results DIR --repos bench/set4/repos.txt --out PREFIX [--claims FILE] [--audit-labels FILE]
DIR holds NAME.rows.jsonl and NAME.done per repository (NAME = OWNER__NAME, as `bench/set4/run.sh`
writes them); skipped.txt and pins.txt beside them are listed in the report.

Self-test on any rows (development rows, or an earlier set):
    set4_report.py --rows py=A.rows.jsonl.gz --rows js=B.rows.jsonl.gz --out PREFIX [--allow-missing-controls]

Writes PREFIX.md, PREFIX.json, PREFIX-audit-sample.jsonl, PREFIX-misses.jsonl and, in the real run,
PREFIX-{py,ts,js,go}.rows.jsonl.gz. Estimates and intervals are those of bench/report.py: 95%,
2,000 resamples of repository and starting-commit groups, seed 0.

A control that the rows do not carry (`cogni-no-renames`, `cogni-no-signatures`) makes the
hypotheses that need it "not testable"; in the real run that is an error unless
--allow-missing-controls is given.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

LANGS = ("py", "ts", "js", "go")
NAMES = {"py": "Python", "ts": "TypeScript", "js": "JavaScript", "go": "Go"}
STYLES = ("exact", "padded", "whole-symbol")
SEED = 20261213  # the seed of the pre-registration; also the seed of the audit sample
CONTROLS = {"py": ("cogni-no-renames", "cogni-no-signatures"), "ts": ("cogni-no-renames",)}
BASELINES = ("line-search", "line-search+moves", "symbol-hash", "symbol-ast-hash", "file-hash")
LABELS = ("detector-wrong", "key-wrong", "claim-narrower", "unestablished")
EPS = 1e-9

# Thresholds of the pre-registration (fractions, not points).
H1_CAUGHT, H2_FA = 0.971, 0.027  # Python, old kinds
H3_CAUGHT, H4_FA = 0.961, 0.040  # TypeScript, old kinds
H5_COST = 0.025  # rename following: strict-key catch drop at most
H6_NEW_FA = 0.001  # at most this much above the control
H7_BENEFIT = 0.001  # at least this much below the control
H8_RIGHT, H8_MIN = 0.95, 20
H9_CAUGHT, H9_GAIN, H9_MIN = 0.95, 0.05, 30
H10_FA = 0.005
H11_FA = 0.01
H12_CAUGHT, H12_FA = 0.95, 0.05
H15_WRONG = 0.10
AUDIT_LIMIT = 30

Row = dict[str, Any]
Key = Callable[[Row], bool]


def strict(r: Row) -> bool:
    return bool(r["true"])


def cols_of(r: Row) -> dict[str, Any]:
    """The `cogni` columns of a row (what Cogni answered, how it found the place), or {}."""
    cols = r.get("cogni")
    return cols if isinstance(cols, dict) else {}


def how_of(r: Row) -> str:
    return cols_of(r).get("how") or ""


def pure_rename(r: Row) -> bool:
    near = cols_of(r).get("pure_rename")
    return bool(r["true"] or (near and near["holds"]))


def line_similar(r: Row) -> bool:
    near = cols_of(r).get("similar_rename")
    return pure_rename(r) or bool(near and near["holds"])


# ---------------------------------------------------------------- statistics ---


def counts(rows: list[Row], det: str, key: Key = strict) -> list[int]:
    """caught, missed, false alarms, correctly quiet."""
    c = [0, 0, 0, 0]
    for r in rows:
        stale, flag = not key(r), r["flag"][det]
        c[(0 if flag else 1) if stale else (2 if flag else 3)] += 1
    return c


def rates(c: list[int]) -> tuple[float, float]:
    tp, fn, fp, tn = c
    nan = float("nan")
    return (tp / (tp + fn) if tp + fn else nan, fp / (fp + tn) if fp + tn else nan)


def interval(rows: list[Row], det: str, key: Key = strict, rounds: int = 2000):
    groups: dict[tuple, list[Row]] = defaultdict(list)
    for r in rows:
        groups[r["repo"], r["base"]].append(r)
    parts = [counts(g, det, key) for g in groups.values()]
    nan = float("nan")
    if not parts:
        return (nan, nan), (nan, nan)
    rng = random.Random(0)
    samples = [
        rates([sum(col) for col in zip(*rng.choices(parts, k=len(parts)))]) for _ in range(rounds)
    ]
    out = []
    for i in range(2):
        values = sorted(s[i] for s in samples if s[i] == s[i])
        if not values:
            out.append((nan, nan))
            continue
        lo = values[min(len(values) - 1, int(0.025 * len(values)))]
        hi = values[max(0, min(len(values) - 1, int(0.975 * len(values))))]
        out.append((lo, hi))
    return out[0], out[1]


def pct(x: float, digits: int = 1) -> str:
    return "n/a" if x != x else f"{x * 100:.{digits}f}%"


def show(rows: list[Row], det: str, key: Key = strict) -> tuple[str, str]:
    """`caught [lo, hi]` and `false alarms [lo, hi]` as text."""
    c = counts(rows, det, key)
    caught, alarm = rates(c)
    (cl, ch), (al, ah) = interval(rows, det, key)
    return (
        f"{pct(caught)} [{pct(cl)}, {pct(ch)}] ({c[0]}/{c[0] + c[1]})",
        f"{pct(alarm)} [{pct(al)}, {pct(ah)}] ({c[2]}/{c[2] + c[3]})",
    )


def has(rows: list[Row], det: str) -> bool:
    return bool(rows) and all(det in r["flag"] for r in rows[:50])


def repo_name(name: str) -> str:
    return name.replace("__", "/", 1)


# ------------------------------------------------------------------- loading ---


def load_rows(path: Path) -> list[Row]:
    data = path.read_bytes()
    if path.suffix == ".gz":
        data = gzip.decompress(data)
    rows = [json.loads(x) for x in data.decode("utf-8").splitlines() if x]
    seen: Counter[str] = Counter()
    for r in rows:  # the position in the repository's rows is the row id used by the audit
        r["_i"] = seen[r["repo"]]
        seen[r["repo"]] += 1
    return rows


def read_repos(path: Path) -> list[tuple[str, str, str]]:
    return [
        (p[0], p[1], p[2])
        for p in (line.split() for line in path.read_text(encoding="utf-8").splitlines())
        if len(p) == 3
    ]


def collect(results: Path, repos: list[tuple[str, str, str]]):
    """Rows per language, the repositories used, and what was skipped or missing."""
    rows: dict[str, list[Row]] = {lang: [] for lang in LANGS}
    used: dict[str, list[tuple[str, str]]] = {lang: [] for lang in LANGS}
    notes: list[str] = []
    for lang in LANGS:
        mine = [(slug, role) for lg, slug, role in repos if lg == lang]
        drawn = [s for s, role in mine if role == "drawn"]
        reserves = [s for s, role in mine if role.startswith("reserve")]
        finished = [s for s, _ in mine if (results / f"{s.replace('/', '__')}.done").exists()]
        for slug in drawn:
            if slug in finished:
                used[lang].append((slug, "drawn"))
            else:
                notes.append(f"{NAMES[lang]}: drawn project {slug} has no finished run")
        for slug in reserves:
            if len(used[lang]) >= len(drawn):
                if slug in finished:
                    notes.append(
                        f"{NAMES[lang]}: reserve {slug} finished but was not needed; not pooled"
                    )
                continue
            if slug in finished:
                used[lang].append((slug, "reserve"))
        for slug, _ in used[lang]:
            rows[lang] += load_rows(results / f"{slug.replace('/', '__')}.rows.jsonl")
    return rows, used, notes


# ------------------------------------------------------------ hypotheses ---


def verdict(ok: bool | None) -> str:
    return "not testable" if ok is None else ("supported" if ok else "NOT SUPPORTED")


class Hyp:
    def __init__(self, ident: str, text: str, ok: bool | None, detail: str):
        self.ident, self.text, self.ok, self.detail = ident, text, ok, detail

    def line(self) -> str:
        return f"- {self.ident} {self.text}: **{verdict(self.ok)}**. {self.detail}"

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.ident,
            "claim": self.text,
            "status": verdict(self.ok),
            "detail": self.detail,
        }


def untestable(ident: str, text: str, why: str) -> Hyp:
    return Hyp(ident, text, None, why)


def exact(rows: list[Row]) -> list[Row]:
    return [r for r in rows if r["style"] == "exact"]


def old_kinds(lang: str, rows: list[Row]) -> list[Row]:
    return [r for r in rows if not (lang == "py" and r["kind"] == "signature")]


def headline(
    lang: str, rows: list[Row], caught_min: float, fa_max: float, ids: tuple[str, str]
) -> list[Hyp]:
    label = NAMES[lang]
    if not rows:
        return [untestable(i, f"{label}: no rows", "not run") for i in ids]
    ex = exact(rows)
    old = old_kinds(lang, ex)
    caught, alarm = rates(counts(old, "cogni"))
    c_all, a_all = rates(counts(ex, "cogni"))
    c_cost = f"{pct(caught)} on old kinds ({pct(c_all)} on all kinds)"
    a_cost = f"{pct(alarm)} on old kinds ({pct(a_all)} on all kinds)"
    return [
        Hyp(
            ids[0],
            f"{label} caught >= {pct(caught_min)} (strict key, exact, old kinds)",
            caught >= caught_min - EPS,
            c_cost,
        ),
        Hyp(
            ids[1],
            f"{label} false alarms <= {pct(fa_max)} (strict key, exact, old kinds)",
            alarm <= fa_max + EPS,
            a_cost,
        ),
    ]


def rename_hyps(lang: str, rows: list[Row]) -> list[Hyp]:
    label, ex = NAMES[lang], exact(rows)
    ids = ("H5", "H6", "H7", "H8")
    if not rows:
        return [untestable(i, f"{label} rename following", "not run") for i in ids]
    if not has(rows, "cogni-no-renames"):
        return [
            untestable(i, f"{label} rename following", "rows carry no `cogni-no-renames` flag")
            for i in ids
        ]
    c1, a1 = rates(counts(ex, "cogni"))
    c0, a0 = rates(counts(ex, "cogni-no-renames"))
    out = [
        Hyp(
            "H5",
            f"{label} rename following costs at most 2.5 points of strict-key catch",
            c0 - c1 <= H5_COST + EPS,
            f"cogni {pct(c1)} against cogni-no-renames {pct(c0)} (drop {(c0 - c1) * 100:.2f} points)",
        ),
        Hyp(
            "H6",
            f"{label} rename following adds at most 0.1 points of false alarms",
            a1 - a0 <= H6_NEW_FA + EPS,
            f"cogni {pct(a1, 2)} against cogni-no-renames {pct(a0, 2)} (change {(a1 - a0) * 100:+.2f} points)",
        ),
        Hyp(
            "H7",
            f"{label} rename following lowers false alarms by at least 0.1 points",
            a0 - a1 >= H7_BENEFIT - EPS,
            f"cogni {pct(a1, 2)} against cogni-no-renames {pct(a0, 2)} (change {(a1 - a0) * 100:+.2f} points)",
        ),
    ]
    if not any(isinstance(r.get("cogni"), dict) for r in rows):
        out.append(
            untestable("H8", f"{label} the follows are right", "rows carry no `cogni` columns")
        )
        return out
    followed = [
        r
        for r in rows
        if r["flag"]["cogni-no-renames"] and not r["flag"]["cogni"] and "rename" in (how_of(r))
    ]
    if len(followed) < H8_MIN:
        out.append(
            untestable(
                "H8",
                f"{label} at least 95% of followed renames are right",
                f"only {len(followed)} followed rows (at least {H8_MIN} needed)",
            )
        )
    else:
        right = sum(bool(cols_of(r).get("holds_there")) for r in followed)
        out.append(
            Hyp(
                "H8",
                f"{label} at least 95% of followed renames are right",
                right / len(followed) >= H8_RIGHT - EPS,
                f"{right} of {len(followed)} followed rows hold at the named place ({pct(right / len(followed))}); three widths together",
            )
        )
    return out


def signature_hyps(rows: list[Row]) -> list[Hyp]:
    ids = ("H9", "H10", "H11")
    if not rows:
        return [untestable(i, "Python parameter list", "not run") for i in ids]
    if not has(rows, "cogni-no-signatures"):
        return [
            untestable(i, "Python parameter list", "rows carry no `cogni-no-signatures` flag")
            for i in ids
        ]
    ex = exact(rows)
    sig = [r for r in ex if r["kind"] == "signature"]
    old = old_kinds("py", ex)
    out: list[Hyp] = []
    c1, a1 = rates(counts(sig, "cogni"))
    c0, _ = rates(counts(sig, "cogni-no-signatures"))
    n_out = sum(1 for r in sig if not r["true"])
    if n_out < H9_MIN:
        out.append(
            untestable(
                "H9",
                "Python `signature` kind: caught >= 95% and 5 points above the control",
                f"{n_out} outdated signature rows (at least {H9_MIN} needed)",
            )
        )
    else:
        out.append(
            Hyp(
                "H9",
                "Python `signature` kind: caught >= 95% and 5 points above the control",
                c1 >= H9_CAUGHT - EPS and c1 - c0 >= H9_GAIN - EPS,
                f"cogni {pct(c1)}, cogni-no-signatures {pct(c0)} (gain {(c1 - c0) * 100:.1f} points), {n_out} outdated rows",
            )
        )
    _, a_new = rates(counts(old, "cogni"))
    _, a_old = rates(counts(old, "cogni-no-signatures"))
    out.append(
        Hyp(
            "H10",
            "Python old kinds: the parameter list adds at most 0.5 points of false alarms",
            a_new - a_old <= H10_FA + EPS,
            f"cogni {pct(a_new, 2)} against cogni-no-signatures {pct(a_old, 2)} (change {(a_new - a_old) * 100:+.2f} points)",
        )
    )
    if not sig:
        out.append(
            untestable("H11", "Python `signature` kind: false alarms <= 1.0%", "no signature rows")
        )
    else:
        out.append(
            Hyp(
                "H11",
                "Python `signature` kind: false alarms <= 1.0%",
                a1 <= H11_FA + EPS,
                pct(a1, 2),
            )
        )
    return out


def web_hyps(lang: str, rows: list[Row], ident: str) -> list[Hyp]:
    label = NAMES[lang]
    if not rows:
        return [untestable(ident, f"{label} caught >= 95% and false alarms <= 5%", "not run")]
    c, a = rates(counts(exact(rows), "cogni"))
    return [
        Hyp(
            ident,
            f"{label} caught >= 95% and false alarms <= 5.0% (strict key, exact, all kinds)",
            c >= H12_CAUGHT - EPS and a <= H12_FA + EPS,
            f"caught {pct(c)} ({'ok' if c >= H12_CAUGHT - EPS else 'below'}), false alarms {pct(a)} ({'ok' if a <= H12_FA + EPS else 'above'})",
        )
    ]


def text_search_hyps(pooled: dict[str, list[Row]]) -> list[Hyp]:
    parts, ok_all, any_rows = [], True, False
    for lang in LANGS:
        if not pooled[lang]:
            continue
        any_rows = True
        ex = exact(pooled[lang])
        cc, ca = rates(counts(ex, "cogni"))
        lc, la = rates(counts(ex, "line-search"))
        both = lang in ("py", "ts")
        ok = cc > lc and (ca < la if both else True)
        ok_all &= ok
        parts.append(
            f"{NAMES[lang]} caught {pct(cc)} vs {pct(lc)}"
            + (
                f", false alarms {pct(ca)} vs {pct(la)}"
                if both
                else f" (false alarms {pct(ca)} vs {pct(la)}, not part of the hypothesis)"
            )
            + f": {'yes' if ok else 'NO'}"
        )
    if not any_rows:
        return [
            untestable(
                "H14",
                "more caught (and, in Python and TypeScript, fewer false alarms) than line-search",
                "no rows",
            )
        ]
    return [
        Hyp(
            "H14",
            "more caught (and, in Python and TypeScript, fewer false alarms) than line-search, per language",
            ok_all,
            "; ".join(parts),
        )
    ]


# ----------------------------------------------------------------- the audit ---


def row_id(r: Row) -> str:
    return f"{r['repo']}#{r['_i']}"


def audit_sample(pooled: dict[str, list[Row]], seed: int = SEED, limit: int = AUDIT_LIMIT):
    """All disagreements at exact width, and the seeded sample of them to read by hand."""
    sample: list[dict[str, Any]] = []
    totals: dict[tuple[str, str], int] = {}
    for lang in LANGS:
        ex = exact(pooled[lang])
        groups = {
            "miss": [r for r in ex if not r["true"] and not r["flag"]["cogni"]],
            "false-alarm": [r for r in ex if r["true"] and r["flag"]["cogni"]],
        }
        for cat, rows in groups.items():
            totals[lang, cat] = len(rows)
            order = sorted(
                rows,
                key=lambda r: hashlib.sha256(
                    f"{seed}:audit:{lang}:{cat}:{row_id(r)}".encode()
                ).hexdigest(),
            )
            for r in order[:limit]:
                sample.append(
                    {
                        "lang": lang,
                        "category": cat,
                        "row_id": row_id(r),
                        "repo": r["repo"],
                        "index": r["_i"],
                        "base": r["base"],
                        "horizon": r["horizon"],
                        "kind": r["kind"],
                    }
                )
    return sample, totals


def read_labels(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            d = json.loads(line)
            if d["label"] not in LABELS:
                raise SystemExit(f"unknown audit label {d['label']!r}; use one of {LABELS}")
            out[d["row_id"]] = d["label"]
    return out


def audit_section(sample, totals, labels: dict[str, str] | None) -> tuple[list[str], list[Hyp]]:
    out = [
        "\n## Audit of the answer key (exact width, disagreements between `cogni` and the strict key)\n"
    ]
    out.append(
        "| language | misses (all) | misses sampled | false alarms (all) | false alarms sampled |"
    )
    out.append("|---|---|---|---|---|")
    for lang in LANGS:
        n = {
            c: sum(1 for s in sample if s["lang"] == lang and s["category"] == c)
            for c in ("miss", "false-alarm")
        }
        if totals.get((lang, "miss"), 0) + totals.get((lang, "false-alarm"), 0) == 0:
            continue
        out.append(
            f"| {NAMES[lang]} | {totals[lang, 'miss']} | {n['miss']} | {totals[lang, 'false-alarm']} | {n['false-alarm']} |"
        )
    if labels is None:
        out.append(
            "\nNo labels file was given: the sample is written to `-audit-sample.jsonl` and H15 is not judged yet."
        )
        return out, [
            untestable(
                "H15",
                "the answer key is wrong in at most 10% of the sampled disagreements, per language",
                "no labels yet",
            )
        ]
    out.append(
        "\n| language | sampled | labelled | detector-wrong | key-wrong | claim-narrower | unestablished | key-wrong share |"
    )
    out.append("|---|---|---|---|---|---|---|---|")
    results, any_lang = [], False
    for lang in LANGS:
        mine = [s for s in sample if s["lang"] == lang]
        if not mine:
            continue
        any_lang = True
        got = [labels[s["row_id"]] for s in mine if s["row_id"] in labels]
        tally = Counter(got)
        share = tally["key-wrong"] / len(mine)
        out.append(
            f"| {NAMES[lang]} | {len(mine)} | {len(got)} | {tally['detector-wrong']} | {tally['key-wrong']} | {tally['claim-narrower']} | {tally['unestablished']} | {pct(share)} |"
        )
        if len(got) < len(mine):
            results.append((lang, None, f"{len(mine) - len(got)} of {len(mine)} unlabelled"))
        else:
            results.append(
                (
                    lang,
                    share <= H15_WRONG + EPS,
                    f"key wrong in {tally['key-wrong']} of {len(mine)} ({pct(share)})",
                )
            )
    if not any_lang:
        return out, [
            untestable(
                "H15",
                "the answer key is wrong in at most 10% of the sampled disagreements, per language",
                "no disagreements to sample",
            )
        ]
    bad = [r for r in results if r[1] is False]
    waiting = [r for r in results if r[1] is None]
    ok: bool | None = False if bad else (None if waiting else True)
    detail = "; ".join(f"{NAMES[lang]}: {text}" for lang, _, text in results)
    out.append(
        "\nA share over the whole set of disagreements would be an extrapolation from this sample."
    )
    return out, [
        Hyp(
            "H15",
            "the answer key is wrong in at most 10% of the sampled disagreements, per language",
            ok,
            detail,
        )
    ]


# ---------------------------------------------------------------- the report ---


def width_table(lang: str, rows: list[Row]) -> list[str]:
    out = [
        "| width | detector | checks | outdated | caught [95%] | false alarms [95%] | precision |",
        "|---|---|---|---|---|---|---|",
    ]
    dets = ["cogni", *[d for d in CONTROLS.get(lang, ()) if has(rows, d)]]
    for style in STYLES:
        sub = [r for r in rows if r["style"] == style]
        if not sub:
            continue
        for det in dets:
            tp, fn, fp, _ = c = counts(sub, det)
            caught, alarm = rates(c)
            (cl, ch), (al, ah) = interval(sub, det)
            prec = tp / (tp + fp) if tp + fp else float("nan")
            out.append(
                f"| {style} | {det} | {len(sub)} | {tp + fn} | {pct(caught)} [{pct(cl)}, {pct(ch)}] | {pct(alarm)} [{pct(al)}, {pct(ah)}] | {pct(prec)} |"
            )
    return out


def baseline_table(rows: list[Row]) -> list[str]:
    out = ["| detector | caught [95%] | false alarms [95%] |", "|---|---|---|"]
    for det in (*BASELINES, "cogni"):
        if has(rows, det):
            a, b = show(rows, det)
            out.append(f"| {det} | {a} | {b} |")
    return out


def kind_table(rows: list[Row]) -> list[str]:
    out = [
        "| kind | checks | outdated | caught | false alarms | line-search caught | line-search false alarms |",
        "|---|---|---|---|---|---|---|",
    ]
    for kind in sorted({r["kind"] for r in rows}):
        ks = [r for r in rows if r["kind"] == kind]
        c, a = rates(counts(ks, "cogni"))
        lc, la = rates(counts(ks, "line-search"))
        out.append(
            f"| {kind} | {len(ks)} | {sum(1 for r in ks if not r['true'])} | {pct(c)} | {pct(a)} | {pct(lc)} | {pct(la)} |"
        )
    return out


def repo_table(rows: list[Row]) -> tuple[list[str], list[str]]:
    out = [
        "| repository | checks | outdated | caught | false alarms | text-search false alarms | note |",
        "|---|---|---|---|---|---|---|",
    ]
    flagged = []
    for repo in sorted({r["repo"] for r in rows}):
        mine = [r for r in rows if r["repo"] == repo]
        c, a = rates(counts(mine, "cogni"))
        _, la = rates(counts(mine, "line-search"))
        n_out = sum(1 for r in mine if not r["true"])
        notes = []
        if n_out and c < 0.85:
            notes.append("caught below 85%")
        if a > 0.06:
            notes.append("false alarms above 6%")
        if len(mine) < 100:
            notes.append("fewer than 100 checks")
        if n_out < 20:
            notes.append("fewer than 20 outdated")
        out.append(
            f"| {repo_name(repo)} | {len(mine)} | {n_out} | {pct(c)} | {pct(a)} | {pct(la)} | {'; '.join(notes)} |"
        )
        if notes:
            flagged.append(f"{repo_name(repo)}: {'; '.join(notes)}")
    return out, flagged


def rename_section(lang: str, rows: list[Row]) -> list[str]:
    out = [f"\n### Rename following, {NAMES[lang]} (`cogni` against `cogni-no-renames`)\n"]
    if not has(rows, "cogni-no-renames"):
        return out + ["The rows carry no `cogni-no-renames` flag: not computed."]
    has_cols = any(isinstance(r.get("cogni"), dict) for r in rows)
    keys: list[tuple[str, Key]] = [("strict key", strict)]
    if has_cols:
        keys += [
            ("rename-aware key (pure rename)", pure_rename),
            ("rename-aware key (pure or line-similar rename)", line_similar),
        ]
    for style in STYLES:
        sub = [r for r in rows if r["style"] == style]
        if not sub:
            continue
        out.append(f"\n{style} citations, {len(sub)} checks\n")
        out.append("| key | detector | caught [95%] | false alarms [95%] |")
        out.append("|---|---|---|---|")
        for name, key in keys:
            for det, label in (
                ("cogni-no-renames", "before (cogni-no-renames)"),
                ("cogni", "after (cogni)"),
            ):
                a, b = show(sub, det, key)
                out.append(f"| {name} | {label} | {a} | {b} |")
    gone = [r for r in rows if r["flag"]["cogni-no-renames"] and not r["flag"]["cogni"]]
    new = [r for r in rows if not r["flag"]["cogni-no-renames"] and r["flag"]["cogni"]]
    out.append(
        f"\nAll widths: flagged by the control and not by `cogni`: {len(gone)}; flagged by `cogni` and not by the control: {len(new)} (should be none).\n"
    )
    if has_cols and gone:
        by_how = Counter(how_of(r) for r in gone)
        followed = [r for r in gone if "rename" in (how_of(r))]
        out.append(f"- by how the place was found: {dict(by_how)}")
        out.append(
            f"- followed by rename: {len(followed)}; claim kinds {dict(Counter(r['kind'] for r in followed))}"
        )
        out.append(
            f"- of the followed rows, the strict key calls still true: {sum(strict(r) for r in followed)}; the pure-rename key: {sum(pure_rename(r) for r in followed)}; a pure rename was found by the key: {sum(1 for r in followed if r['cogni'].get('pure_rename'))}; a line-similar rename exists: {sum(1 for r in followed if r['cogni'].get('similar_rename'))}"
        )
        out.append(
            f"- the claim holds at the place Cogni named (the key's own check): {dict(Counter(bool(r['cogni'].get('holds_there')) for r in followed))}"
        )
        others = [r for r in gone if "rename" not in (how_of(r))]
        out.append(
            f"- not by a rename (a file moved by git, imported back): {len(others)}; strict key calls still true: {sum(strict(r) for r in others)}"
        )
    if new:
        out.append("\nRows flagged by `cogni` and not by the control:\n")
        out.append("| repo | width | kind | still true (strict) |")
        out.append("|---|---|---|---|")
        for r in new:
            out.append(f"| {repo_name(r['repo'])} | {r['style']} | {r['kind']} | {r['true']} |")
    return out


def signature_section(rows: list[Row]) -> list[str]:
    out = [
        "\n### Whole parameter list, Python (`cogni` against `cogni-no-signatures`), exact width\n"
    ]
    if not has(rows, "cogni-no-signatures"):
        return out + ["The rows carry no `cogni-no-signatures` flag: not computed."]
    ex = exact(rows)
    out.append("| kinds | detector | caught | false alarms |")
    out.append("|---|---|---|---|")
    groups = (
        ("`signature`", [r for r in ex if r["kind"] == "signature"]),
        ("old kinds", old_kinds("py", ex)),
        ("`param`", [r for r in ex if r["kind"] == "param"]),
        ("`default`", [r for r in ex if r["kind"] == "default"]),
        ("`method`", [r for r in ex if r["kind"] == "method"]),
        ("all kinds", ex),
    )
    for name, sub in groups:
        if not sub:
            continue
        for det in ("cogni-no-signatures", "cogni"):
            a, b = show(sub, det)
            out.append(f"| {name} | {det} | {a} | {b} |")
    return out


def misses_listing(
    lang: str, rows: list[Row], claims: dict[str, dict] | None
) -> tuple[list[str], list[dict]]:
    ex = exact(rows)
    missed = [r for r in ex if not r["true"] and not r["flag"]["cogni"]]
    out = [f"\nOutdated memories missed at exact width, {NAMES[lang]}: {len(missed)}\n"]
    records = [
        {
            "lang": lang,
            "row_id": row_id(r),
            "repo": r["repo"],
            "index": r["_i"],
            "base": r["base"],
            "horizon": r["horizon"],
            "kind": r["kind"],
        }
        for r in missed
    ]
    if not missed:
        return out, records
    if claims:
        out.append("| repository | kind | horizon | file | symbol |")
        out.append("|---|---|---|---|---|")
        for r in missed:
            c = claims.get(row_id(r), {})
            out.append(
                f"| {repo_name(r['repo'])} | {r['kind']} | {r['horizon']} | {c.get('path', '?')} | {c.get('qual', '?')} |"
            )
    else:
        out.append("| repository | kind | count |")
        out.append("|---|---|---|")
        for (repo, kind), n in sorted(Counter((r["repo"], r["kind"]) for r in missed).items()):
            out.append(f"| {repo_name(repo)} | {kind} | {n} |")
        out.append(
            "\n(file and symbol: run `bench/set4/explain_rows.py` on the rows of `-misses.jsonl` and pass `--claims`)"
        )
    return out, records


def build(
    pooled: dict[str, list[Row]], header: list[str], claims, labels
) -> tuple[str, dict[str, Any], list[dict], list[dict]]:
    hyps: list[Hyp] = []
    hyps += headline("py", pooled["py"], H1_CAUGHT, H2_FA, ("H1", "H2"))
    hyps += headline("ts", pooled["ts"], H3_CAUGHT, H4_FA, ("H3", "H4"))
    for lang in ("py", "ts"):
        hyps += [h for h in rename_hyps(lang, pooled[lang])]
    hyps += signature_hyps(pooled["py"])
    hyps += web_hyps("js", pooled["js"], "H12") + web_hyps("go", pooled["go"], "H13")
    hyps += text_search_hyps(pooled)
    sample, totals = audit_sample(pooled)
    audit_lines, audit_h = audit_section(sample, totals, labels)
    hyps += audit_h
    # rename hypotheses come out per language: label them
    out = [
        "# Set 4: results (detector level 6; pre-registered in PREREGISTRATION-v6-set4.md)\n",
        *header,
        "\n## Hypotheses (point estimates, exact width, strict key)\n",
    ]
    out += [h.line() for h in hyps]
    out.append(
        "\nNot supported or not testable hypotheses belong in the first paragraph of any text that quotes these results."
    )
    flagged_all: list[str] = []
    misses_all: list[dict] = []
    for lang in LANGS:
        rows = pooled[lang]
        if not rows:
            out.append(f"\n## {NAMES[lang]}: no rows\n")
            continue
        out.append(f"\n## {NAMES[lang]}, pooled\n")
        out += width_table(lang, rows)
        ex = exact(rows)
        out.append(f"\nBaselines at exact width, {NAMES[lang]}:\n")
        out += baseline_table(ex)
        if lang == "py":
            old = old_kinds("py", ex)
            a, b = show(old, "cogni")
            out.append(
                f"\nOld kinds only (everything but `signature`), exact: caught {a}, false alarms {b}."
            )
        out.append(f"\nPer claim kind at exact width, {NAMES[lang]} (exploratory):\n")
        out += kind_table(ex)
        out.append(f"\nPer repository at exact width, {NAMES[lang]}:\n")
        tbl, flagged = repo_table(ex)
        out += tbl
        flagged_all += [f"{NAMES[lang]}: {f}" for f in flagged]
        if lang in ("py", "ts"):
            out += rename_section(lang, rows)
        if lang == "py":
            out += signature_section(rows)
        lines, recs = misses_listing(lang, rows, claims)
        out += lines
        misses_all += recs
    out.append("\n## Outliers and thin evidence\n")
    out += [f"- {f}" for f in flagged_all] or ["- none"]
    out += audit_lines
    data = {
        "hypotheses": [h.as_dict() for h in hyps],
        "audit_totals": {f"{k[0]}:{k[1]}": v for k, v in totals.items()},
    }
    return "\n".join(out) + "\n", data, sample, misses_all


def parse_rows_args(items: list[str]) -> dict[str, list[Row]]:
    pooled: dict[str, list[Row]] = {lang: [] for lang in LANGS}
    for item in items:
        lang, _, path = item.partition("=")
        if lang not in LANGS or not path:
            raise SystemExit(f"--rows wants LANG=PATH with LANG in {LANGS}, got {item!r}")
        pooled[lang] += load_rows(Path(path))
    return pooled


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--results", type=Path)
    ap.add_argument(
        "--repos", type=Path, default=Path(__file__).resolve().parent / "set4" / "repos.txt"
    )
    ap.add_argument("--rows", action="append", default=[], metavar="LANG=PATH")
    ap.add_argument("--out", required=True, type=Path, help="prefix of the files written")
    ap.add_argument(
        "--claims", type=Path, help="JSONL of explain_rows.py output (row_id, path, qual)"
    )
    ap.add_argument(
        "--audit-labels", type=Path, help="JSONL of {row_id, label} for the audit sample"
    )
    ap.add_argument("--allow-missing-controls", action="store_true")
    args = ap.parse_args(argv)
    if bool(args.results) == bool(args.rows):
        ap.error("give --results DIR or one or more --rows LANG=PATH")
    header: list[str] = []
    if args.results:
        pooled, used, notes = collect(args.results, read_repos(args.repos))
        for lang in LANGS:
            header.append(
                f"- {NAMES[lang]}: {len(used[lang])} repositories run: "
                + (", ".join(f"{s} ({role})" for s, role in used[lang]) or "none")
            )
        header += [f"- {n}" for n in notes]
        for name in ("skipped.txt", "pins.txt"):
            p = args.results.parent / name
            if p.exists():
                header.append(f"\n{name}:\n\n```\n{p.read_text(encoding='utf-8').rstrip()}\n```")
    else:
        pooled = parse_rows_args(args.rows)
        header.append("- self-test on rows given with --rows; not the pre-registered run")
    if args.results and not args.allow_missing_controls:
        for lang, controls in CONTROLS.items():
            for c in controls:
                if pooled[lang] and not has(pooled[lang], c):
                    raise SystemExit(
                        f"{NAMES[lang]} rows carry no `{c}` flag; wrong harness (use --allow-missing-controls to override)"
                    )
    claims = None
    if args.claims:
        claims = {
            d["row_id"]: d
            for d in map(json.loads, args.claims.read_text(encoding="utf-8").splitlines())
            if d
        }
    labels = read_labels(args.audit_labels) if args.audit_labels else None
    text, data, sample, misses = build(pooled, header, claims, labels)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    Path(f"{args.out}.md").write_text(text, encoding="utf-8")
    Path(f"{args.out}.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    Path(f"{args.out}-audit-sample.jsonl").write_text(
        "".join(json.dumps(s) + "\n" for s in sample), encoding="utf-8"
    )
    Path(f"{args.out}-misses.jsonl").write_text(
        "".join(json.dumps(s) + "\n" for s in misses), encoding="utf-8"
    )
    if args.results:
        for lang in LANGS:
            if pooled[lang]:
                with gzip.open(f"{args.out}-{lang}.rows.jsonl.gz", "wt") as f:
                    f.writelines(
                        json.dumps({k: v for k, v in r.items() if k != "_i"}) + "\n"
                        for r in pooled[lang]
                    )
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
