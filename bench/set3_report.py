#!/usr/bin/env python3
# ruff: noqa: E501, E731
"""Pool the third unseen set (bench/PREREGISTRATION-v4-set3.md) and judge its hypotheses.

Usage: set3_report.py RESULTS_DIR OUT_PREFIX
RESULTS_DIR holds NAME.v4.rows.jsonl and NAME.v3.rows.jsonl per repository.
Writes OUT_PREFIX.md and gzipped raw rows OUT_PREFIX-{py,ts}-{v3,v4}.rows.jsonl.gz.
"""

import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from report import interval, rates, tally  # noqa: E402

PY = ["litestar", "prefect", "dask", "sqlalchemy", "poetry"]
TS = ["apollo-client", "react-router", "typescript-eslint", "mikro-orm", "react-hook-form"]
STYLES = ["exact", "padded", "whole"]


def load(res: Path, name: str, version: str) -> list[dict]:
    path = res / f"{name}.{version}.rows.jsonl"
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def pct(x: float) -> str:
    return f"{x:.1%}"


def main(res: Path, prefix: Path) -> None:
    out = ["# Set 3: results (detector v4 and v3, pre-registered in PREREGISTRATION-v4-set3.md)\n"]
    verdict: dict[str, dict] = {}
    pooled: dict[tuple[str, str], list[dict]] = {}
    for lang, names in (("py", PY), ("ts", TS)):
        for version in ("v3", "v4"):
            rows: list[dict] = []
            for n in names:
                rows += load(res, n, version)
            pooled[lang, version] = rows
            with gzip.open(f"{prefix}-{lang}-{version}.rows.jsonl.gz", "wt") as f:
                f.writelines(json.dumps(r) + "\n" for r in rows)
    styles = sorted({r["style"] for r in pooled["py", "v4"]})
    out.append(f"Styles found in the rows: {', '.join(styles)}.\n")
    for lang, label in (("py", "Python"), ("ts", "TypeScript")):
        out.append(f"\n## {label}, pooled\n")
        out.append(
            "| width | version | checks | outdated | caught [95%] | false alarms [95%] | precision |"
        )
        out.append("|---|---|---|---|---|---|---|")
        for style in styles:
            for version in ("v4", "v3"):
                rows = [r for r in pooled[lang, version] if r["style"] == style]
                tp, fn, fp, tn = tally(rows, "cogni")
                c, a = rates((tp, fn, fp, tn))
                ci, ai = interval(rows, "cogni")
                prec = tp / (tp + fp) if tp + fp else float("nan")
                out.append(
                    f"| {style} | {version} | {len(rows)} | {tp + fn} | {pct(c)} [{pct(ci[0])}, {pct(ci[1])}] | "
                    f"{pct(a)} [{pct(ai[0])}, {pct(ai[1])}] | {pct(prec)} |"
                )
                verdict[f"{lang}-{style}-{version}"] = {"caught": c, "fa": a}
        # baselines at exact width
        out.append(f"\nBaselines at exact width, {label} (v4 run):\n")
        out.append("| detector | caught [95%] | false alarms [95%] |")
        out.append("|---|---|---|")
        rows = [r for r in pooled[lang, "v4"] if r["style"] == "exact"]
        for name in ("line-search", "line-search+moves", "symbol-hash", "symbol-ast-hash", "cogni"):
            c, a = rates(tally(rows, name))
            ci, ai = interval(rows, name)
            out.append(
                f"| {name} | {pct(c)} [{pct(ci[0])}, {pct(ci[1])}] | {pct(a)} [{pct(ai[0])}, {pct(ai[1])}] |"
            )
        # per kind (exploratory)
        out.append(f"\nPer claim kind at exact width, {label}, v4 (exploratory):\n")
        out.append("| kind | checks | outdated | caught | false alarms |")
        out.append("|---|---|---|---|---|")
        for kind in sorted({r["kind"] for r in rows}):
            ks = [r for r in rows if r["kind"] == kind]
            tp, fn, fp, tn = tally(ks, "cogni")
            c, a = rates((tp, fn, fp, tn)) if tp + fn else (float("nan"), fp / (fp + tn))
            out.append(f"| {kind} | {len(ks)} | {tp + fn} | {pct(c)} | {pct(a)} |")
        # v3 vs v4 differing verdicts
        a4, a3 = pooled[lang, "v4"], pooled[lang, "v3"]
        keys = lambda r: (r["repo"], r["base"], r["horizon"], r["kind"], r["style"], r["true"])
        same_rows = len(a4) == len(a3) and all(keys(x) == keys(y) for x, y in zip(a4, a3))
        out.append(f"\nv3 and v4 rows line up one to one: {same_rows}.\n")
        diff = [(x, y) for x, y in zip(a4, a3) if x["flag"]["cogni"] != y["flag"]["cogni"]]
        ex = [(x, y) for x, y in diff if x["style"] == "exact"]
        n_exact = sum(r["style"] == "exact" for r in a4)
        out.append(
            f"Checks where v3 and v4 differ: {len(diff)} of {len(a4)} (exact width: {len(ex)} of {n_exact}, "
            f"{pct(len(ex) / n_exact)}).\n"
        )
        if diff:
            out.append("| repo | width | kind | still true | v3 flags | v4 flags |")
            out.append("|---|---|---|---|---|---|")
            for x, y in diff:
                out.append(
                    f"| {x['repo']} | {x['style']} | {x['kind']} | {x['true']} | "
                    f"{y['flag']['cogni']} | {x['flag']['cogni']} |"
                )
        # per repository
        out.append(f"\nPer repository, exact width, {label}, v4:\n")
        out.append(
            "| repository | checks | outdated | caught | false alarms | text-search false alarms |"
        )
        out.append("|---|---|---|---|---|---|")
        for repo in sorted({r["repo"] for r in rows}):
            mine = [r for r in rows if r["repo"] == repo]
            tp, fn, fp, tn = tally(mine, "cogni")
            c, a = rates((tp, fn, fp, tn)) if tp + fn else (float("nan"), fp / (fp + tn))
            out.append(
                f"| {repo} | {len(mine)} | {tp + fn} | {pct(c)} | {pct(a)} | "
                f"{pct(rates(tally(mine, 'line-search'))[1])} |"
            )
    # hypotheses
    out.append("\n## Hypotheses (point estimates, exact width)\n")
    v = verdict

    def h(label, ok, detail):
        out.append(f"- {label}: **{'supported' if ok else 'NOT SUPPORTED'}**. {detail}")

    h(
        "H1 Python caught >= 95%",
        v["py-exact-v4"]["caught"] >= 0.95,
        pct(v["py-exact-v4"]["caught"]),
    )
    h("H2 Python false alarms <= 3.0%", v["py-exact-v4"]["fa"] <= 0.03, pct(v["py-exact-v4"]["fa"]))
    h(
        "H3 TypeScript caught >= 96%",
        v["ts-exact-v4"]["caught"] >= 0.96,
        pct(v["ts-exact-v4"]["caught"]),
    )
    h(
        "H4 TypeScript false alarms <= 4.0%",
        v["ts-exact-v4"]["fa"] <= 0.04,
        pct(v["ts-exact-v4"]["fa"]),
    )
    for lang, label in (("py", "Python"), ("ts", "TypeScript")):
        rows = [r for r in pooled[lang, "v4"] if r["style"] == "exact"]
        cc, ca = rates(tally(rows, "cogni"))
        lc, la = rates(tally(rows, "line-search"))
        h(
            f"H5 {label}: more caught and fewer false alarms than line-search",
            cc > lc and ca < la,
            f"caught {pct(cc)} vs {pct(lc)}; false alarms {pct(ca)} vs {pct(la)}",
        )
        d4, d3 = v[f"{lang}-exact-v4"], v[f"{lang}-exact-v3"]
        ok = d4["caught"] >= d3["caught"] - 0.01 and d4["fa"] <= d3["fa"] + 0.005
        h(
            f"H6 {label}: v4 not worse than v3",
            ok,
            f"caught {pct(d4['caught'])} vs {pct(d3['caught'])}; false alarms {pct(d4['fa'])} vs {pct(d3['fa'])}",
        )
        a4, a3 = pooled[lang, "v4"], pooled[lang, "v3"]
        ex = sum(
            x["flag"]["cogni"] != y["flag"]["cogni"]
            for x, y in zip(a4, a3)
            if x["style"] == "exact"
        )
        n = sum(r["style"] == "exact" for r in a4)
        ok7 = (
            ex / n <= 0.01
            and abs(d4["caught"] - d3["caught"]) <= 0.003
            and abs(d4["fa"] - d3["fa"]) <= 0.003
        )
        h(
            f"H7 {label}: few verdicts move (<= 1.0% of checks, rates within 0.3 points)",
            ok7,
            f"{ex} of {n} checks differ ({pct(ex / n)})",
        )
    Path(f"{prefix}.md").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(out))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
