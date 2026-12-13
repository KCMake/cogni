"""The set 4 report script and the row explainer, on synthetic rows and a tiny repository."""

import gzip
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bench"))
sys.path.insert(0, str(ROOT / "bench" / "set4"))

import explain_rows as er  # noqa: E402
import set4_report as sr  # noqa: E402
from report import interval as report_interval  # noqa: E402
from report import rates as report_rates  # noqa: E402
from report import tally as report_tally  # noqa: E402

FLAGS = ["cogni", "cogni-no-renames", "cogni-no-signatures", "line-search", "line-search+moves"]


def row(
    repo,
    base,
    kind,
    true,
    cogni,
    *,
    style="exact",
    no_renames=None,
    no_sig=None,
    search=None,
    cols=None,
):
    r = {
        "repo": repo,
        "base": base,
        "horizon": 25,
        "kind": kind,
        "style": style,
        "true": true,
        "true_strict": true,
        "flag": {
            "cogni": cogni,
            "cogni-no-renames": cogni if no_renames is None else no_renames,
            "cogni-no-signatures": cogni if no_sig is None else no_sig,
            "line-search": (not true) if search is None else search,
            "line-search+moves": (not true) if search is None else search,
            "symbol-hash": not true,
            "symbol-ast-hash": not true,
            "file-hash": True,
        },
    }
    if cols is not None:
        r["cogni"] = cols
    return r


def write(path: Path, rows: list[dict]) -> Path:
    data = "".join(json.dumps(r) + "\n" for r in rows).encode()
    path.write_bytes(gzip.compress(data) if path.suffix == ".gz" else data)
    return path


def many(n, **kw):
    return [row(kw.pop("repo", "r"), kw.pop("base", "b"), **kw) for _ in range(n)]


def load(tmp_path, name, rows):
    return sr.load_rows(write(tmp_path / name, rows))


# ----------------------------------------------------------------- statistics ---


def test_statistics_match_bench_report(tmp_path):
    rows = []
    for i in range(6):
        rows += [
            row("a", f"b{i}", "param", True, i == 0),
            row("a", f"b{i}", "param", False, i != 5),
            row("b", f"b{i}", "calls", False, True),
            row("b", f"b{i}", "calls", True, False),
        ]
    for det in ("cogni", "line-search"):
        assert sr.counts(rows, det) == report_tally(rows, det)
        assert sr.rates(sr.counts(rows, det)) == report_rates(report_tally(rows, det))
        assert sr.interval(rows, det) == tuple(report_interval(rows, det))


def test_interval_and_rates_are_nan_safe():
    quiet = [row("a", "b", "param", True, False)]
    caught, alarm = sr.rates(sr.counts(quiet, "cogni"))
    assert caught != caught and alarm == 0.0
    (lo, hi), _ = sr.interval(quiet, "cogni")
    assert lo != lo and hi != hi
    assert sr.interval([], "cogni")[0][0] != sr.interval([], "cogni")[0][0]


# ------------------------------------------------------------------ hypotheses ---


def status(hyps, ident):
    return {h.ident: h for h in hyps}[ident]


def test_headline_uses_old_kinds_and_judges_the_thresholds(tmp_path):
    # 200 outdated old-kind rows, 195 caught = 97.5%; 1000 true, 20 flagged = 2.0%.
    rows = (
        many(195, kind="param", true=False, cogni=True)
        + many(5, kind="param", true=False, cogni=False)
        + many(20, kind="default", true=True, cogni=True)
        + many(980, kind="default", true=True, cogni=False)
        # signature rows must not count: all missed, many false alarms
        + many(50, kind="signature", true=False, cogni=False)
        + many(50, kind="signature", true=True, cogni=True)
    )
    h = sr.headline("py", rows, sr.H1_CAUGHT, sr.H2_FA, ("H1", "H2"))
    assert h[0].ok is True and "97.5%" in h[0].detail and "all kinds" in h[0].detail
    assert h[1].ok is True
    # the same rows judged as TypeScript (no old-kind filter) fall on the signature rows
    t = sr.headline("ts", rows, sr.H3_CAUGHT, sr.H4_FA, ("H3", "H4"))
    assert t[0].ok is False and t[1].ok is False


def test_headline_edges_are_inclusive():
    rows = many(971, kind="param", true=False, cogni=True) + many(
        29, kind="param", true=False, cogni=False
    )
    assert sr.headline("py", rows, sr.H1_CAUGHT, sr.H2_FA, ("H1", "H2"))[0].ok is True
    rows = many(970, kind="param", true=False, cogni=True) + many(
        30, kind="param", true=False, cogni=False
    )
    assert sr.headline("py", rows, sr.H1_CAUGHT, sr.H2_FA, ("H1", "H2"))[0].ok is False


def cols(how="rename", holds=True):
    return {"status": "moved", "how": how, "path": "a.py", "holds_there": holds, "renames": []}


def rename_rows(followed_right=20, followed_wrong=0, drop=0, extra_fa=0, benefit=0):
    """Exact rows: `drop` outdated rows that cogni misses because of a followed rename."""
    rows = many(200, kind="param", true=False, cogni=True)
    rows += many(1000, kind="param", true=True, cogni=False)
    rows += many(drop, kind="param", true=False, cogni=False, no_renames=True, cols=cols())
    rows += many(
        extra_fa, kind="param", true=True, cogni=True, no_renames=False, cols=cols("", False)
    )
    rows += many(benefit, kind="param", true=True, cogni=False, no_renames=True, cols=cols())
    rows += many(followed_right, kind="param", true=True, cogni=False, no_renames=True, cols=cols())
    rows += many(
        followed_wrong,
        kind="param",
        true=True,
        cogni=False,
        no_renames=True,
        cols=cols(holds=False),
    )
    return rows


def test_rename_hypotheses_judge_cost_new_false_alarms_benefit_and_follows():
    # 3 followed-rename misses of 203 outdated = -1.5 points; benefit 20 of 1020 true rows = 2.0 points
    rows = rename_rows(drop=3)
    h = {x.ident: x for x in sr.rename_hyps("py", rows)}
    assert h["H5"].ok is True and "drop 1.48" in h["H5"].detail
    assert h["H6"].ok is True and h["H7"].ok is True
    assert h["H8"].ok is True and "23 of 23" in h["H8"].detail
    # a bigger drop fails H5
    h = {x.ident: x for x in sr.rename_hyps("py", rename_rows(drop=10))}
    assert h["H5"].ok is False
    # new false alarms fail H6 and H7 (6 extra of 1006 true rows: +0.6 points)
    h = {
        x.ident: x
        for x in sr.rename_hyps("ts", rename_rows(extra_fa=6, followed_right=0, benefit=0))
    }
    assert h["H6"].ok is False and h["H7"].ok is False
    # no change in false alarms: H6 holds, H7 does not (the prediction is withdrawn)
    rows = many(200, kind="param", true=False, cogni=True) + many(
        1000, kind="param", true=True, cogni=False
    )
    h = {x.ident: x for x in sr.rename_hyps("py", rows)}
    assert h["H6"].ok is True and h["H7"].ok is False and h["H8"].ok is None


def test_h8_needs_20_rows_and_95_percent():
    h = {x.ident: x for x in sr.rename_hyps("py", rename_rows(followed_right=19))}
    assert h["H8"].ok is None and "only 19" in h["H8"].detail
    h = {x.ident: x for x in sr.rename_hyps("py", rename_rows(followed_right=19, followed_wrong=1))}
    assert h["H8"].ok is True  # 19 of 20
    h = {x.ident: x for x in sr.rename_hyps("py", rename_rows(followed_right=18, followed_wrong=2))}
    assert h["H8"].ok is False  # 18 of 20 = 90%


def test_rename_hypotheses_without_the_control_are_not_testable():
    rows = many(10, kind="param", true=False, cogni=True)
    for r in rows:
        del r["flag"]["cogni-no-renames"]
    assert all(h.ok is None for h in sr.rename_hyps("py", rows))
    assert all(h.ok is None for h in sr.rename_hyps("ts", []))


def sig_rows(caught=40, missed=0, old_caught=10, fa_sig=0, fa_old=0, control_caught=30):
    rows = many(caught, kind="signature", true=False, cogni=True, no_sig=False)
    rows[:control_caught] = [
        dict(r, flag={**r["flag"], "cogni-no-signatures": True}) for r in rows[:control_caught]
    ]
    rows += many(missed, kind="signature", true=False, cogni=False)
    rows += many(1000 - fa_sig, kind="signature", true=True, cogni=False)
    rows += many(fa_sig, kind="signature", true=True, cogni=True, no_sig=False)
    rows += many(old_caught, kind="param", true=False, cogni=True)
    rows += many(1000 - fa_old, kind="param", true=True, cogni=False)
    rows += many(fa_old, kind="param", true=True, cogni=True, no_sig=False)
    return rows


def test_signature_hypotheses():
    h = {x.ident: x for x in sr.signature_hyps(sig_rows(caught=40, control_caught=30))}
    assert h["H9"].ok is True and h["H10"].ok is True and h["H11"].ok is True
    # not enough outdated rows
    assert {x.ident: x for x in sr.signature_hyps(sig_rows(caught=29, control_caught=20))}[
        "H9"
    ].ok is None
    # no gain over the control
    assert {x.ident: x for x in sr.signature_hyps(sig_rows(caught=40, control_caught=40))}[
        "H9"
    ].ok is False
    # a miss below 95%
    assert {
        x.ident: x for x in sr.signature_hyps(sig_rows(caught=38, missed=3, control_caught=10))
    }["H9"].ok is False
    # false alarms
    h = {x.ident: x for x in sr.signature_hyps(sig_rows(fa_sig=11, fa_old=6))}
    assert h["H11"].ok is False  # 1.1% of 1000
    assert h["H10"].ok is False  # +0.6 points on old kinds
    assert {x.ident: x for x in sr.signature_hyps(sig_rows(fa_old=5))}[
        "H10"
    ].ok is True  # exactly +0.5


def test_web_hypotheses_need_both_parts():
    good = (
        many(100, kind="calls", true=False, cogni=True)
        + many(950, kind="calls", true=True, cogni=False)
        + many(50, kind="calls", true=True, cogni=True)
    )
    assert sr.web_hyps("js", good, "H12")[0].ok is True  # 5.0% exactly
    worse = (
        many(100, kind="calls", true=False, cogni=True)
        + many(949, kind="calls", true=True, cogni=False)
        + many(51, kind="calls", true=True, cogni=True)
    )
    assert sr.web_hyps("go", worse, "H13")[0].ok is False
    missed = (
        many(94, kind="calls", true=False, cogni=True)
        + many(6, kind="calls", true=False, cogni=False)
        + many(1000, kind="calls", true=True, cogni=False)
    )
    assert sr.web_hyps("go", missed, "H13")[0].ok is False
    assert sr.web_hyps("js", [], "H12")[0].ok is None


def test_text_search_hypothesis():
    cogni_better = many(100, kind="calls", true=False, cogni=True, search=False) + many(
        900, kind="calls", true=True, cogni=False, search=True
    )
    pooled = {"py": cogni_better, "ts": cogni_better, "js": [], "go": []}
    assert sr.text_search_hyps(pooled)[0].ok is True
    worse_fa = many(100, kind="calls", true=False, cogni=True, search=False) + many(
        900, kind="calls", true=True, cogni=True, search=False
    )
    # JavaScript and Go: only the catch rate counts; Python and TypeScript need fewer false alarms too
    assert sr.text_search_hyps({"py": [], "ts": [], "js": worse_fa, "go": []})[0].ok is True
    assert sr.text_search_hyps({"py": worse_fa, "ts": [], "js": [], "go": []})[0].ok is False
    equal = (
        many(50, kind="calls", true=False, cogni=True, search=False)
        + many(50, kind="calls", true=False, cogni=False, search=True)
        + many(100, kind="calls", true=True, cogni=False, search=False)
    )
    # equal catch rates are not "more"
    assert sr.text_search_hyps({"py": [], "ts": [], "js": [], "go": equal})[0].ok is False


# ------------------------------------------------------------------- the audit ---


def audit_rows():
    rows = []
    for i in range(80):
        r = row("o__r", f"b{i % 8}", "param", False, False)  # misses
        rows.append(r)
    for i in range(50):
        rows.append(row("o__r", f"b{i % 8}", "calls", True, True))  # false alarms
    rows += many(30, repo="o__r", kind="param", true=True, cogni=False)
    for i, r in enumerate(rows):
        r["_i"] = i
    return rows


def test_audit_sample_is_seeded_capped_and_exact_width_only():
    rows = audit_rows() + [row("o__r", "b", "param", False, False, style="padded")]
    pooled = {"py": rows, "ts": [], "js": [], "go": []}
    for i, r in enumerate(rows):
        r["_i"] = i
    s1, totals = sr.audit_sample(pooled)
    s2, _ = sr.audit_sample(pooled)
    assert s1 == s2
    assert totals["py", "miss"] == 80 and totals["py", "false-alarm"] == 50
    assert sum(1 for s in s1 if s["category"] == "miss") == 30
    assert sum(1 for s in s1 if s["category"] == "false-alarm") == 30
    assert all(s["row_id"] == f"{s['repo']}#{s['index']}" for s in s1)
    assert len({s["row_id"] for s in s1}) == len(s1)
    other, _ = sr.audit_sample(pooled, seed=1)
    assert {s["row_id"] for s in other} != {s["row_id"] for s in s1}
    # fewer than the cap: all of them
    small = {"py": rows[:5] + rows[80:85], "ts": [], "js": [], "go": []}
    s3, t3 = sr.audit_sample(small)
    assert len(s3) == t3["py", "miss"] + t3["py", "false-alarm"] == 10


def test_audit_labels_judge_h15(tmp_path):
    pooled = {"py": audit_rows(), "ts": [], "js": [], "go": []}
    sample, totals = sr.audit_sample(pooled)
    lines, hyps = sr.audit_section(sample, totals, None)
    assert hyps[0].ok is None
    labels = {s["row_id"]: "detector-wrong" for s in sample}
    _, hyps = sr.audit_section(sample, totals, labels)
    assert hyps[0].ok is True
    for s in sample[:6]:  # 6 of 60 = 10%: still within
        labels[s["row_id"]] = "key-wrong"
    assert sr.audit_section(sample, totals, labels)[1][0].ok is True
    labels[sample[6]["row_id"]] = "key-wrong"  # 7 of 60 = 11.7%
    assert sr.audit_section(sample, totals, labels)[1][0].ok is False
    del labels[sample[7]["row_id"]]
    del labels[sample[6]["row_id"]]  # incomplete labelling cannot pass
    assert sr.audit_section(sample, totals, labels)[1][0].ok is None


def test_read_labels_rejects_unknown_labels(tmp_path):
    p = tmp_path / "labels.jsonl"
    p.write_text(json.dumps({"row_id": "a#1", "label": "fine"}) + "\n")
    with pytest.raises(SystemExit):
        sr.read_labels(p)
    p.write_text(json.dumps({"row_id": "a#1", "label": "key-wrong"}) + "\n")
    assert sr.read_labels(p) == {"a#1": "key-wrong"}


# --------------------------------------------------------------- the whole script ---


def test_script_on_rows_with_all_columns(tmp_path):
    py = write(
        tmp_path / "py.rows.jsonl.gz",
        rename_rows(drop=3) + many(300, kind="signature", true=False, cogni=True, no_sig=False),
    )
    js = write(
        tmp_path / "js.rows.jsonl",
        many(100, kind="calls", true=False, cogni=True)
        + many(900, kind="calls", true=True, cogni=False),
    )
    out = tmp_path / "rep"
    assert sr.main(["--rows", f"py={py}", "--rows", f"js={js}", "--out", str(out)]) == 0
    text = Path(f"{out}.md").read_text()
    for needle in (
        "## Hypotheses",
        "H1 Python caught",
        "H5 Python rename",
        "H9 Python `signature`",
        "H12 JavaScript",
        "H15 the answer key",
        "Rename following, Python",
        "Whole parameter list, Python",
        "## Audit of the answer key",
    ):
        assert needle in text, needle
    data = json.loads(Path(f"{out}.json").read_text())
    assert {h["id"] for h in data["hypotheses"]} >= {f"H{i}" for i in range(1, 16)}
    assert all(
        h["status"] in ("supported", "NOT SUPPORTED", "not testable") for h in data["hypotheses"]
    )
    assert Path(f"{out}-audit-sample.jsonl").exists() and Path(f"{out}-misses.jsonl").exists()


def test_script_survives_rows_without_any_control_or_cogni_columns(tmp_path):
    rows = many(100, kind="param", true=False, cogni=True) + many(
        400, kind="param", true=True, cogni=False
    )
    for r in rows:
        r["flag"].pop("cogni-no-renames")
        r["flag"].pop("cogni-no-signatures")
    f = write(tmp_path / "ts.rows.jsonl", rows)
    out = tmp_path / "rep"
    assert sr.main(["--rows", f"ts={f}", "--out", str(out)]) == 0
    text = Path(f"{out}.md").read_text()
    assert "rows carry no `cogni-no-renames` flag" in text and "H3 TypeScript caught" in text


def make_results(tmp_path, with_controls=True, extra_reserve=False):
    res = tmp_path / "results"
    res.mkdir()
    (tmp_path / "repos.txt").write_text(
        "py a/one drawn\npy a/two drawn\npy a/res reserve1\nts t/one drawn\njs j/one drawn\ngo g/one drawn\n"
    )
    for slug, kind in (
        ("a/one", "param"),
        ("a/res", "param"),
        ("t/one", "param"),
        ("j/one", "calls"),
        ("g/one", "calls"),
    ):
        name = slug.replace("/", "__")
        rows = many(30, repo=name, kind=kind, true=False, cogni=True) + many(
            200, repo=name, kind=kind, true=True, cogni=False
        )
        if not with_controls:
            for r in rows:
                r["flag"].pop("cogni-no-renames")
        write(res / f"{name}.rows.jsonl", rows)
        if slug != "a/res" or extra_reserve:
            (res / f"{name}.done").write_text("")
    (tmp_path / "skipped.txt").write_text("a/two FILTER 4 first-parent commits 120\n")
    return res


def test_script_results_mode_uses_the_reserve_for_a_missing_drawn_project(tmp_path):
    res = make_results(tmp_path, extra_reserve=True)
    out = tmp_path / "rep"
    assert (
        sr.main(["--results", str(res), "--repos", str(tmp_path / "repos.txt"), "--out", str(out)])
        == 0
    )
    text = Path(f"{out}.md").read_text()
    assert "a/one (drawn), a/res (reserve)" in text
    assert "drawn project a/two has no finished run" in text
    assert "a/two FILTER 4 first-parent commits 120" in text
    assert Path(f"{out}-py.rows.jsonl.gz").exists()
    with gzip.open(f"{out}-py.rows.jsonl.gz", "rt") as f:
        rows = [json.loads(x) for x in f]
    assert len(rows) == 460 and "_i" not in rows[0]


def test_script_results_mode_does_not_pool_an_unneeded_reserve(tmp_path):
    res = make_results(tmp_path, extra_reserve=True)
    (tmp_path / "repos.txt").write_text(
        "py a/one drawn\npy a/res reserve1\nts t/one drawn\njs j/one drawn\ngo g/one drawn\n"
    )
    out = tmp_path / "rep"
    assert (
        sr.main(["--results", str(res), "--repos", str(tmp_path / "repos.txt"), "--out", str(out)])
        == 0
    )
    text = Path(f"{out}.md").read_text()
    assert "reserve a/res finished but was not needed" in text
    assert "Python: 1 repositories run: a/one (drawn)" in text


def test_script_results_mode_refuses_rows_without_controls(tmp_path):
    res = make_results(tmp_path, with_controls=False)
    with pytest.raises(SystemExit, match="cogni-no-renames"):
        sr.main(
            [
                "--results",
                str(res),
                "--repos",
                str(tmp_path / "repos.txt"),
                "--out",
                str(tmp_path / "rep"),
            ]
        )
    assert (
        sr.main(
            [
                "--results",
                str(res),
                "--repos",
                str(tmp_path / "repos.txt"),
                "--out",
                str(tmp_path / "rep"),
                "--allow-missing-controls",
            ]
        )
        == 0
    )


def test_misses_listing_uses_claims_when_given(tmp_path):
    rows = load(
        tmp_path,
        "x.rows.jsonl",
        [row("o__r", "b", "param", False, False), row("o__r", "b", "param", False, True)],
    )
    lines, records = sr.misses_listing("py", rows, {"o__r#0": {"path": "pkg/a.py", "qual": "f"}})
    assert records == [
        {
            "lang": "py",
            "row_id": "o__r#0",
            "repo": "o/r".replace("/", "__"),
            "index": 0,
            "base": "b",
            "horizon": 25,
            "kind": "param",
        }
    ]
    assert any("pkg/a.py" in line and "| f |" in line for line in lines)
    lines, _ = sr.misses_listing("py", rows, None)
    assert any("| o/r | param | 1 |" in line for line in lines)


def test_pure_and_similar_keys_read_the_cogni_columns():
    base = row(
        "a",
        "b",
        "param",
        False,
        False,
        cols={"how": "rename", "holds_there": True, "pure_rename": {"holds": True}},
    )
    assert (
        sr.strict(base) is False and sr.pure_rename(base) is True and sr.line_similar(base) is True
    )
    near = row(
        "a", "b", "param", False, False, cols={"how": "rename", "similar_rename": {"holds": True}}
    )
    assert sr.pure_rename(near) is False and sr.line_similar(near) is True
    assert sr.pure_rename(row("a", "b", "param", False, False)) is False


# ---------------------------------------------------------------- explain_rows ---

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]


def tiny_repo(path: Path, commits: int = 70) -> None:
    import datetime as dt
    import os

    path.mkdir(parents=True)
    subprocess.run([*GIT, "init", "-q", "-b", "main", str(path)], check=True)
    day = dt.datetime(2026, 3, 1, 12, 0, tzinfo=dt.timezone.utc)
    for i in range(commits):
        (path / "pkg").mkdir(exist_ok=True)
        for m in range(3):
            step = i // (8 + m)
            extra = ", extra=None" if step % 3 == 2 else ""
            (path / "pkg" / f"mod{m}.py").write_text(
                f"LIMIT = {10 * (step + 1)}\n\n\ndef run{m}(url, retries={step + 1}{extra}):\n"
                f"    if not url:\n        raise ValueError('url')\n    return url, retries, LIMIT\n"
            )
        (path / "N.txt").write_text(f"{i}\n")
        when = (day + dt.timedelta(days=i)).strftime("%Y-%m-%dT%H:%M:%S+0000")
        env = {**os.environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
        subprocess.run([*GIT, "-C", str(path), "add", "-A"], check=True, env=env)
        subprocess.run([*GIT, "-C", str(path), "commit", "-q", "-m", f"c{i}"], check=True, env=env)


def test_explain_rows_recovers_the_claim_behind_each_row(tmp_path):
    clone = tmp_path / "o__lib"
    tiny_repo(clone)
    rows, claims = er.replay("py", clone, bases=3, horizons=(10,), per_kind=4)
    assert rows and len(rows) == 3 * len(claims)
    stored = tmp_path / "o__lib.rows.jsonl"
    write(stored, rows)
    er.check(er.load_rows(stored), rows, claims)
    out = er.explain(er.load_rows(stored), claims, None)
    assert len(out) == len(rows)
    for i, e in enumerate(out):
        assert e["row_id"] == f"o__lib#{i}" and e["kind"] == rows[i]["kind"]
        assert e["path"].startswith("pkg/") and e["qual"] is not None
    only = er.explain(er.load_rows(stored), claims, {"o__lib#3", "o__lib#4"})
    assert [e["row_id"] for e in only] == ["o__lib#3", "o__lib#4"]
    assert only[0]["style"] == "exact" and only[1]["style"] == "padded"


def test_explain_rows_refuses_rows_that_do_not_match(tmp_path):
    clone = tmp_path / "o__lib"
    tiny_repo(clone)
    rows, claims = er.replay("py", clone, bases=3, horizons=(10,), per_kind=4)
    bad = [dict(r) for r in rows]
    bad[5]["true"] = not bad[5]["true"]
    with pytest.raises(SystemExit, match="true differs"):
        er.check(bad, rows, claims)
    with pytest.raises(SystemExit, match="stored file has"):
        er.check(bad[:-1], rows, claims)
    with pytest.raises(SystemExit, match="grader calls"):
        er.check(rows, rows, claims[:-1])


def test_explain_rows_cli(tmp_path):
    clone = tmp_path / "o__lib"
    tiny_repo(clone)
    rows, _ = er.replay("py", clone, bases=8, horizons=(25, 100, 400), per_kind=25, seed=0)
    stored = write(tmp_path / "o__lib.rows.jsonl", rows)
    ids = tmp_path / "ids.jsonl"
    ids.write_text(
        json.dumps({"row_id": "o__lib#0"}) + "\n" + json.dumps({"row_id": "other#2"}) + "\n"
    )
    out = tmp_path / "claims.jsonl"
    assert er.main(["py", str(clone), str(stored), "--ids", str(ids), "--out", str(out)]) == 0
    lines = [json.loads(x) for x in out.read_text().splitlines()]
    assert [e["row_id"] for e in lines] == ["o__lib#0"]
    other = tmp_path / "other__name"
    other.mkdir()
    subprocess.run(["cp", "-r", str(clone / ".git"), str(other / ".git")], check=True)
    with pytest.raises(SystemExit, match="the clone is"):
        er.main(["py", str(other), str(stored), "--all", "--out", str(out)])
