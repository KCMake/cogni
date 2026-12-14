"""Tests for the agent study v3 analysis, on synthetic graded data. No model is run."""

import json
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bench" / "agents" / "v3"))

import analyze as an  # noqa: E402
import choose_repos as cr  # noqa: E402
import simulate_power as sp  # noqa: E402

FAMILIES = ("param_default", "module_constant", "param_names")


def synth(
    acc: dict[str, tuple[float, float]],
    sessions: int = 24,
    seed: int = 1,
    over_budget: dict[tuple[str, int], bool] | None = None,
) -> list[dict]:
    """acc[arm] = (stale accuracy, true accuracy). Same latent difficulty across arms."""
    rng = random.Random(seed)
    rows = []
    for s in range(sessions):
        sid = f"s{s:02d}"
        for q in range(6):
            stale = q < 3
            difficulty = rng.random()  # shared by all arms: paired structure
            for arm, (a_stale, a_true) in acc.items():
                p = a_stale if stale else a_true
                noise = rng.random()
                correct = (0.7 * difficulty + 0.3 * noise) < p if 0 < p < 1 else p >= 1
                ob = bool((over_budget or {}).get((arm, s), False))
                rows.append(
                    {
                        "session_id": sid,
                        "qid": f"{sid}-q{q}",
                        "arm": arm,
                        "correct": bool(correct),
                        "unsure": False,
                        "stale_target": stale,
                        "family": FAMILIES[q % 3],
                        "tool_calls": 8 + (s % 3),
                        "tokens": 100000 + 1000 * s,
                        "over_budget": ob,
                    }
                )
    return rows


def run(rows, **kw):
    return an.evaluate(an.Data(rows), boot=300, **kw)


# ------------------------------------------------------------------ exact tests, by hand


def test_mcnemar_hand_computed():
    # b=7, c=1: P(X<=1) over n=8 is (1+8)/256; two-sided doubles it.
    assert an.mcnemar_exact(7, 1) == pytest.approx(18 / 256)
    assert an.mcnemar_exact(1, 7) == pytest.approx(18 / 256)
    assert an.mcnemar_exact(0, 0) == 1.0
    assert an.mcnemar_exact(5, 5) == 1.0
    # b=10, c=0: 2 * (1/1024)
    assert an.mcnemar_exact(10, 0) == pytest.approx(2 / 1024)


def test_signflip_hand_computed():
    # three sessions each +1: T=3, only the all-plus and all-minus patterns reach |T|>=3.
    assert an.signflip_exact([1, 1, 1]) == pytest.approx(2 / 8)
    # +2,+1,+1: sums are 4,2,2,0,0,-2,-2,-4 -> |T|>=4 for 2 of 8 patterns
    assert an.signflip_exact([2, 1, 1]) == pytest.approx(2 / 8)
    # zeros are ignored; mixed signs: observed T=0 so p = 1
    assert an.signflip_exact([1, -1, 0, 0]) == 1.0
    assert an.signflip_exact([0, 0]) == 1.0
    # eight sessions all +1: p = 2/256
    assert an.signflip_exact([1] * 8) == pytest.approx(2 / 256)


def test_holm_known_values():
    adj = an.holm([0.01, 0.04, 0.03])
    assert adj == pytest.approx([0.03, 0.06, 0.06])
    assert an.holm([0.5]) == [0.5]
    assert an.holm([0.001, 0.002]) == pytest.approx([0.002, 0.002])


def test_t_quantile_matches_tables():
    assert an.t_quantile(0.975, 23) == pytest.approx(2.0687, abs=1e-3)
    assert an.t_quantile(0.975, 10) == pytest.approx(2.2281, abs=1e-3)


def test_newcombe_never_degenerate_and_symmetric():
    lo, hi = an.newcombe_paired(72, 0, 0, 0)
    assert lo < 0 < hi or (lo < 0 and hi >= 0)
    lo2, hi2 = an.newcombe_paired(40, 10, 10, 12)
    assert lo2 == pytest.approx(-hi2, abs=1e-9)


def test_paired_counts_hand_example():
    """Two sessions, hand-built, check the 2x2 table and the difference."""
    rows = []

    def add(sid, qid, arm, correct, stale=True):
        rows.append(
            {
                "session_id": sid,
                "qid": qid,
                "arm": arm,
                "correct": correct,
                "unsure": False,
                "stale_target": stale,
                "family": "f",
                "tool_calls": 3,
                "tokens": 10,
                "over_budget": False,
            }
        )

    # session A: q1 both right, q2 cogni only, q3 plain only
    for q, (c, p) in {"q1": (1, 1), "q2": (1, 0), "q3": (0, 1)}.items():
        add("A", q, "cogni", bool(c))
        add("A", q, "plain", bool(p))
    # session B: q1 cogni only, q2 cogni only, q3 both wrong
    for q, (c, p) in {"q1": (1, 0), "q2": (1, 0), "q3": (0, 0)}.items():
        add("B", q, "cogni", bool(c))
        add("B", q, "plain", bool(p))
    c = an.compare(an.Data(rows), "cogni", "plain", "stale", boot=200)
    assert (c.both, c.a_only, c.b_only, c.neither) == (1, 3, 1, 1)
    assert c.n_questions == 6 and c.n_sessions == 2
    assert c.diff == pytest.approx((4 - 2) / 6)
    assert c.p_mcnemar == pytest.approx(an.mcnemar_exact(3, 1))
    # session differences: A: +1-1 = 0 ; B: +2 -> sign-flip over [2] only
    assert c.p_signflip == pytest.approx(1.0)


# ------------------------------------------------------------------ whole analysis


GOOD = {
    "none": (0.2, 0.7),
    "plain": (0.35, 0.9),
    "verify": (0.45, 0.9),
    "filehash": (0.55, 0.75),
    "cogni": (0.85, 0.9),
    "oracle": (0.97, 0.97),
}


def test_planted_large_effect_is_detected():
    res = run(synth(GOOD, sessions=24), seed=7, expected_sessions=24)
    h = res["hypotheses"]
    assert h["H3"]["passed"] is True
    assert h["H1"]["status"] == "SHOWN"
    assert h["H2"]["status"] == "SHOWN"
    assert h["H4"]["status"] == "SHOWN"
    assert h["overall"].startswith("BENEFIT SHOWN")
    assert not res["banners"]
    text = an.render_report(res)
    assert "SHOWN" in text and "VOID" not in text.split("## Per arm")[0]


def test_null_is_not_declared_a_benefit():
    null = {a: (0.5, 0.9) for a in an.ARMS if a != an.CLOSED_ARM}
    null["oracle"] = (0.97, 0.97)
    res = run(synth(null, sessions=24, seed=3), seed=7)
    h = res["hypotheses"]
    assert h["H1"]["status"].startswith("NOT SHOWN")
    assert h["overall"].startswith("BENEFIT NOT SHOWN")
    assert "NOT SHOWN" in h["H1"]["verdict"]


def test_inconclusive_wording_for_small_sample():
    small = dict(GOOD)
    small["cogni"] = (0.6, 0.9)
    small["plain"] = (0.5, 0.9)
    res = run(synth(small, sessions=8, seed=11), seed=7)
    h1 = res["hypotheses"]["H1"]
    assert h1["status"] in {"NOT SHOWN (INCONCLUSIVE)", "NOT SHOWN (NO LARGE BENEFIT)"}
    assert "NOT SHOWN" in h1["verdict"]
    assert "evidence of benefit" in h1["verdict"] or "excluded" in h1["verdict"]


def test_positive_control_failure_voids_everything():
    # oracle no better than plain: harness cannot detect a large effect
    arms = dict(GOOD)
    arms["oracle"] = arms["plain"]
    res = run(synth(arms, sessions=24), seed=7)
    h = res["hypotheses"]
    assert h["H3"]["passed"] is False
    assert "VOID" in h["H3"]["verdict"]
    assert h["voided"] is True
    assert h["overall"].startswith("BENEFIT NOT SHOWN")
    text = an.render_report(res)
    assert text.index("VOID") < text.index("## Verdicts")  # banner before verdicts
    assert "VOID (positive control failed)" in text


def test_missing_oracle_arm_is_void():
    arms = {k: v for k, v in GOOD.items() if k != "oracle"}
    res = run(synth(arms), seed=7)
    assert res["hypotheses"]["voided"] is True
    assert "missing" in res["hypotheses"]["H3"]["verdict"]


def test_over_budget_itt_vs_per_protocol():
    # make 6 sessions over budget in the cogni arm, and wrong on stale there
    ob = {("cogni", s): True for s in range(6)}
    rows = synth(GOOD, sessions=24, over_budget=ob)
    for r in rows:
        if r["arm"] == "cogni" and int(r["session_id"][1:]) < 6 and r["stale_target"]:
            r["correct"] = False
    data = an.Data(rows)
    itt = an.compare(data, "cogni", "plain", "stale", boot=200)
    pp = an.compare(data, "cogni", "plain", "stale", per_protocol=True, boot=200)
    assert itt.n_sessions == 24 and itt.dropped_over_budget == 0
    assert pp.n_sessions == 18 and pp.dropped_over_budget == 6
    assert pp.diff > itt.diff  # the over-budget wrong answers only pull ITT down
    res = an.evaluate(data, boot=200)
    cog = next(r for r in res["hypotheses"]["arm_table"]["itt"] if r["arm"] == "cogni")
    assert cog["over_budget_runs"] == 6 and cog["over_budget_rate"] == pytest.approx(0.25)
    cog_pp = next(r for r in res["hypotheses"]["arm_table"]["pp"] if r["arm"] == "cogni")
    assert cog_pp["runs"] == 18
    text = an.render_report(res)
    assert "Per protocol" in text and "over-budget" in text


def test_incomplete_data_banner_and_missing_cells():
    rows = synth(GOOD, sessions=10)
    rows = [r for r in rows if not (r["arm"] == "verify" and r["session_id"] == "s03")]
    res = run(rows, expected_sessions=24)
    assert any("INCOMPLETE DATA" in b for b in res["banners"])
    assert any("MISSING RUNS" in b for b in res["banners"])
    assert "verify/s03" in res["missing_runs"]


def test_reruns_are_identical():
    rows = synth(GOOD, sessions=24, seed=5)
    a = an.render_report(an.evaluate(an.Data(rows), boot=500, seed=42))
    b = an.render_report(an.evaluate(an.Data(list(reversed(rows))), boot=500, seed=42))
    assert a == b
    j1 = json.dumps(an.evaluate(an.Data(rows), boot=500, seed=42), sort_keys=True, default=str)
    j2 = json.dumps(an.evaluate(an.Data(rows), boot=500, seed=42), sort_keys=True, default=str)
    assert j1 == j2
    c = an.render_report(an.evaluate(an.Data(rows), boot=500, seed=43))
    assert c != a  # the seed matters for the bootstrap interval


def test_validation_errors(tmp_path):
    rows = synth(GOOD, sessions=2)
    bad = [dict(r) for r in rows]
    del bad[0]["family"]
    with pytest.raises(ValueError, match="missing fields"):
        an.validate_rows(bad)
    with pytest.raises(ValueError, match="duplicate"):
        an.validate_rows(rows + [rows[0]])
    worse = [dict(r) for r in rows]
    worse[0]["correct"] = 1
    with pytest.raises(ValueError, match="boolean"):
        an.validate_rows(worse)
    worse = [dict(r) for r in rows]
    worse[0]["arm"] = "mystery"
    with pytest.raises(ValueError, match="unknown arm"):
        an.validate_rows(worse)


def test_cli_writes_report_and_json(tmp_path):
    rows = synth(GOOD, sessions=12)
    p = tmp_path / "graded.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    out = tmp_path / "report.md"
    js = tmp_path / "res.json"
    rc = an.main(
        [
            str(p),
            "--out",
            str(out),
            "--json",
            str(js),
            "--boot",
            "200",
            "--seed",
            "9",
            "--expected-sessions",
            "12",
        ]
    )
    assert rc == 0
    assert out.read_text().startswith("# Agent study v3: analysis report")
    assert json.loads(js.read_text())["seed"] == 9


def test_unsure_and_effort_columns():
    rows = synth(GOOD, sessions=6)
    for r in rows:
        if r["arm"] == "plain" and r["qid"].endswith("q0"):
            r["unsure"] = True
            r["correct"] = False
    res = run(rows)
    plain = next(r for r in res["hypotheses"]["arm_table"]["itt"] if r["arm"] == "plain")
    assert plain["unsure_rate"] == pytest.approx(1 / 6)
    assert plain["mean_tool_calls"] > 0
    assert res["hypotheses"]["effort"]


# ------------------------------------------------------------------ repository draw


TABLE = (
    Path(__file__).resolve().parent.parent / "bench" / "agents" / "STAGE0-RESULTS.md"
).read_text()


def test_draw_uses_only_qualifying_python_rows():
    rows = cr.parse_table(TABLE)
    names = {r["repo"] for r in rows}
    assert len(rows) == 19
    assert "encode/starlette" not in names and "tornadoweb/tornado" not in names
    assert not any(r["repo"].startswith(("vitejs", "rollup")) for r in rows)
    assert all(len(r["new_sha12"]) == 12 for r in rows)


def test_draw_is_deterministic_balanced_and_disjoint():
    a = cr.draw(TABLE, 123)
    b = cr.draw(TABLE, 123)
    assert a == b
    assert cr.draw(TABLE, 124) != a
    main = {r["repo"] for r in a["main"]}
    pilot = {r["repo"] for r in a["pilot"]}
    reserve = {r["repo"] for r in a["reserve"]}
    assert len(main) == 8 and len(pilot) == 3 and len(reserve) == 8
    assert not (main & pilot) and not (main & reserve) and not (pilot & reserve)
    sessions = [s for r in a["main"] for s in r["sessions"]]
    assert len(sessions) == 24
    assert sorted(s["gap"] for s in sessions).count(150) == 12
    psess = [s for r in a["pilot"] for s in r["sessions"]]
    assert len(psess) == 6 and sorted(s["gap"] for s in psess).count(150) == 3


def test_draw_ignores_table_order():
    lines = TABLE.splitlines()
    py = [ln for ln in lines if ln.startswith("| py |")]
    other = [ln for ln in lines if not ln.startswith("| py |")]
    shuffled = "\n".join(other + list(reversed(py)))
    assert cr.draw(shuffled, 7)["main"] == cr.draw(TABLE, 7)["main"]


# ------------------------------------------------------------------ power simulation


def test_power_simulation_is_deterministic_and_sensible():
    kw = dict(nsim=60, seed=1, boot=100, plain_true=0.9, oracle=0.95)
    a = sp.simulate(24, 0.2, 0.25, **kw)
    b = sp.simulate(24, 0.2, 0.25, **kw)
    assert a == b
    h1 = a["h1"]["0.50"]
    assert h1["0.95"][0] >= h1["0.60"][0]  # more lift, more power
    assert h1["0.50"][0] <= 0.1  # no lift, almost never "shown"
    assert a["h3"]["0.50"] >= 0.9  # oracle vs a 50% plain is easy to see
    assert a["h2"]["0.10"][0] <= a["h2"]["0.00"][0]
    assert a["h4"]["0.20"] >= a["h4"]["0.00"]  # a bigger filehash loss is easier to see
    md = sp.to_markdown(
        {
            "assumptions": {
                "nsim": 60,
                "seed": 1,
                "plain_true_accuracy": 0.9,
                "oracle_accuracy": 0.95,
                "shared_question_difficulty": 0.25,
                "run_share_of_rho": 1.0,
            },
            "cells": [a],
        }
    )
    assert "H1 power" in md and "24 sessions" in md


def test_leave_one_repo_out_and_tasks_file(tmp_path):
    rows = synth(GOOD, sessions=12)
    spec = {"sessions": [{"session_id": f"s{i:02d}", "repo": f"o/r{i % 4}"} for i in range(12)]}
    tasks = tmp_path / "tasks.private.json"
    tasks.write_text(json.dumps(spec))
    p = tmp_path / "graded.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    out = tmp_path / "r.md"
    assert an.main([str(p), "--out", str(out), "--boot", "100", "--tasks", str(tasks)]) == 0
    text = out.read_text()
    assert "Leave one repository out" in text
    res = an.evaluate(
        an.Data(rows), boot=100, repo_of={s["session_id"]: s["repo"] for s in spec["sessions"]}
    )
    loo = res["hypotheses"]["leave_one_repo_out"]
    assert len(loo) == 4 and all(r["sessions_left"] == 9 for r in loo)


# ----------------------------------------------------------- closed-book control


def closed_rows(right_stale: int, total_stale: int = 20) -> list[dict]:
    """Closed-book rows as grade.py writes them: arm `none`, budget 0."""
    rows = []
    for i in range(total_stale + 6):
        stale = i < total_stale
        rows.append(
            {
                "session_id": f"c{i // 6:02d}",
                "qid": f"c{i // 6:02d}-q{i % 6}",
                "arm": "none",
                "budget": 0,
                "correct": i < right_stale if stale else True,
                "unsure": False,
                "stale_target": stale,
                "family": "param_names",
                "tool_calls": 0,
                "tokens": 10,
                "over_budget": False,
            }
        )
    return rows


def test_closed_book_rows_are_a_separate_arm_from_none_with_tools():
    rows = synth({"none": (0.2, 0.7), "plain": (0.3, 0.9)}, sessions=6)
    for r in rows:
        r["budget"] = 8
    closed = [dict(r, session_id=r["session_id"]) for r in closed_rows(2, 18)]
    for r in closed:  # the same session and question ids as the arm with tools
        r["session_id"], r["qid"] = "s00", "s00-q" + r["qid"][-1]
    validated = an.validate_rows(rows + closed[:6])
    data = an.Data(validated)  # same ids in `none` and in the closed-book control: no clash
    assert {r["arm"] for r in data.rows} == {"none", "plain", "closed"}
    assert data.arms == ["none", "plain", "closed"]


def test_closed_book_at_or_below_the_limit_passes_and_above_voids():
    base = synth(GOOD, sessions=24)
    ok = run(base + closed_rows(7, 20), seed=7)  # 0.35 exactly
    assert ok["hypotheses"]["closed_book"]["status"] == "PASSED"
    assert ok["hypotheses"]["voided"] is False
    bad = run(base + closed_rows(8, 20), seed=7)  # 0.40
    cb = bad["hypotheses"]["closed_book"]
    assert cb["status"] == "VOID" and cb["accuracy_stale"] == pytest.approx(0.4)
    assert bad["hypotheses"]["voided"] is True
    assert bad["hypotheses"]["overall"].startswith("BENEFIT NOT SHOWN")
    text = an.render_report(bad)
    assert "closed-book accuracy on stale-target questions was 8/20" in text
    assert text.index("VOID") < text.index("## Verdicts")


def test_a_missing_closed_book_control_is_reported_and_is_not_a_void():
    res = run(synth(GOOD, sessions=24), seed=7)
    assert res["hypotheses"]["closed_book"]["status"] == "NOT RUN"
    assert res["hypotheses"]["voided"] is False
    assert "Closed-book control:** NOT RUN" in an.render_report(res)
    assert not res["missing_runs"]


def test_the_closed_book_control_may_cover_fewer_sessions_than_the_other_arms():
    res = run(synth(GOOD, sessions=24) + closed_rows(2, 18), seed=7)
    assert not any(m.startswith("closed/") for m in res["missing_runs"])
