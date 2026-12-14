"""Power simulation for agent study v3 (no model is run; pure standard library).

Design simulated: S sessions, each with 3 stale-target and 3 true-target questions, the
same questions in every arm. Outcomes come from a probit model:

    z(arm, session, question) = sqrt(rho_u) * u_session            (shared by all arms)
                                + sqrt(rho_w) * w_(arm, session)   (one run: not shared)
                                + sqrt(c)     * v_question         (shared by all arms)
                                + sqrt(1 - rho_u - rho_w - c) * e  (independent)
    correct  <=>  z < Phi^-1(p_arm)

so every arm has exactly its stated marginal accuracy p_arm and two questions of one
run (same arm, same session) have latent correlation ``rho = rho_u + rho_w`` (the
"within-session correlation"). ``--run-share`` is the fraction of rho that is run-level
(rho_w): the questions of a run share one tool budget and one agent, which is a run
effect that does not cancel in a paired comparison, so the default 1.0 is the pessimistic
case. With 0.0 all of rho is session difficulty shared by every arm, which cancels in a
paired comparison and makes the design look better. The same question in two arms has
latent correlation ``rho_u + c``. Assumption stated in PLAN-v3.md: the benefit itself
does not vary between sessions (heterogeneity would lower power slightly).

Decisions are exactly the pre-registered ones (analyze.py): H1 needs the larger of the
exact McNemar p and the exact session-level sign-flip p below 0.025 with a positive
difference; H2 needs the lowest of three 95% lower limits (session bootstrap, cluster t,
Newcombe) above -10 points; H3 needs a difference of at least 20 points and the same
decision p below 0.025. The bootstrap here uses fewer resamples than the real analysis
(--boot, default 500) to keep the run short.

Usage:
    python simulate_power.py --out power.json --md power.md
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from functools import cache
from pathlib import Path
from statistics import NormalDist
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import analyze as an  # noqa: E402

N = NormalDist()
Q_STALE = 3
Q_TRUE = 3

SESSIONS = (16, 24, 36, 48)
RHOS = (0.0, 0.2, 0.4)
PLAIN_WRONG = (0.30, 0.50, 0.70)  # plain wrong rate on stale-target questions
COGNI_WRONG = (0.10, 0.15, 0.25)  # cogni wrong rate on stale-target questions
FALSE_ALARM_DROP = (0.0, 0.05, 0.10)  # cogni true-target accuracy below plain
FILEHASH_DROP = (0.0, 0.05, 0.10, 0.20)  # filehash true-target accuracy below cogni (H4)
LIFT_GRID = tuple(round(0.05 * i, 2) for i in range(0, 13))  # 0 .. 0.60


@cache
def _mcnemar(b: int, c: int) -> float:
    return an.mcnemar_exact(b, c)


def _thr(p: float) -> float:
    return N.inv_cdf(min(max(p, 1e-6), 1 - 1e-6))


def _decide_superiority(
    z_a: list[float], z_b: list[float], thr_a: float, thr_b: float, sessions: int, per: int
) -> tuple[bool, bool, float]:
    """Return (decision-rule rejects with positive diff, mcnemar-only rejects, diff)."""
    a_only = b_only = 0
    d_s = []
    for s in range(sessions):
        d = 0
        for q in range(s * per, (s + 1) * per):
            ca = z_a[q] < thr_a
            cb = z_b[q] < thr_b
            if ca and not cb:
                a_only += 1
                d += 1
            elif cb and not ca:
                b_only += 1
                d -= 1
        d_s.append(d)
    n = sessions * per
    diff = (a_only - b_only) / n
    p_mc = _mcnemar(a_only, b_only)
    reject_mc = p_mc < an.ALPHA_PRIMARY and diff > 0
    if not reject_mc:
        return (False, False, diff)
    p_sf = an.signflip_exact(d_s)
    return (max(p_mc, p_sf) < an.ALPHA_PRIMARY, True, diff)


def _decide_h3(
    z_o: list[float], z_p: list[float], thr_o: float, thr_p: float, sessions: int, per: int
) -> bool:
    ok, _, diff = _decide_superiority(z_o, z_p, thr_o, thr_p, sessions, per)
    return ok and diff >= an.H3_MIN_LIFT


def _decide_ni(
    z_c: list[float],
    z_p: list[float],
    thr_c: float,
    thr_p: float,
    sessions: int,
    rng: random.Random,
    boot: int,
    per: int,
) -> tuple[bool, bool]:
    """Return (NI by lowest of three limits, NI by session bootstrap alone)."""
    both = a_only = b_only = neither = 0
    d_s = []
    for s in range(sessions):
        d = 0
        for q in range(s * per, (s + 1) * per):
            ca = z_c[q] < thr_c
            cb = z_p[q] < thr_p
            if ca and cb:
                both += 1
            elif ca:
                a_only += 1
                d += 1
            elif cb:
                b_only += 1
                d -= 1
            else:
                neither += 1
        d_s.append(d)
    n_s = [per] * sessions
    lo_b, _ = an.cluster_bootstrap_ci(d_s, n_s, boot, rng)
    lo_t, _ = an.cluster_t_ci(d_s, n_s)
    lo_n, _ = an.newcombe_paired(both, a_only, b_only, neither)
    lows = [x for x in (lo_b, lo_t, lo_n) if not math.isnan(x)]
    ni_all = bool(lows) and min(lows) > -an.NI_MARGIN
    return (ni_all, lo_b > -an.NI_MARGIN)


def simulate(
    sessions: int,
    rho: float,
    shared: float,
    *,
    nsim: int,
    seed: int,
    boot: int,
    plain_true: float,
    oracle: float,
    run_share: float = 1.0,
    q_stale: int = Q_STALE,
    q_true: int = Q_TRUE,
) -> dict[str, Any]:
    """Power for every scenario at one (sessions, rho). Latent draws are shared across
    scenarios (common random numbers), so power curves are smooth in the effect size."""
    tag = f"{seed}:{sessions}:{rho}:{shared}:{run_share}" + (
        "" if (q_stale, q_true) == (Q_STALE, Q_TRUE) else f":{q_stale}:{q_true}"
    )
    rng = random.Random(f"power:{tag}")
    brng = random.Random(f"powerboot:{tag}")
    resid = 1.0 - rho - shared
    if resid <= 0:
        raise ValueError("rho + shared must be below 1")
    a_u = math.sqrt(rho * (1 - run_share))
    a_w = math.sqrt(rho * run_share)
    a_v, a_e = math.sqrt(shared), math.sqrt(resid)
    gauss = rng.gauss
    nq_s = sessions * q_stale
    nq_t = sessions * q_true

    # scenario list: (plain_wrong, cogni accuracy) for stale; lift grid per plain level
    plain_levels = [1 - w for w in PLAIN_WRONG]
    named_cogni = {round(1 - w, 2) for w in COGNI_WRONG}
    stale_acc_cogni: dict[float, list[float]] = {}
    for pl in plain_levels:
        accs = {round(pl + lift, 2) for lift in LIFT_GRID if pl + lift <= 0.99}
        accs |= named_cogni
        stale_acc_cogni[pl] = sorted(accs)

    # counters
    h1 = {
        pl: {a: [0, 0] for a in stale_acc_cogni[pl]} for pl in plain_levels
    }  # [rule, mcnemar-only]
    h3 = {pl: 0 for pl in plain_levels}
    ni = {d: [0, 0] for d in FALSE_ALARM_DROP}
    h4 = {d: 0 for d in FILEHASH_DROP}
    r4 = random.Random(f"powerh4:{tag}")  # own stream: H1-H3 results do not depend on H4
    g4 = r4.gauss
    joint = {(pl, ca, d): 0 for pl in plain_levels for ca in named_cogni for d in FALSE_ALARM_DROP}

    thr_oracle = _thr(oracle)
    thr_pt = _thr(plain_true)
    thr_ct = {d: _thr(plain_true - d) for d in FALSE_ALARM_DROP}

    for _ in range(nsim):
        u_s = [gauss(0, 1) for _ in range(sessions)]
        w_plain = [gauss(0, 1) for _ in range(sessions)]
        w_cogni = [gauss(0, 1) for _ in range(sessions)]
        w_orc = [gauss(0, 1) for _ in range(sessions)]
        v = [gauss(0, 1) for _ in range(nq_s)]
        z_plain = []
        z_cogni = []
        z_orc = []
        for q in range(nq_s):
            s_i = q // q_stale
            base = a_u * u_s[s_i] + a_v * v[q]
            z_plain.append(base + a_w * w_plain[s_i] + a_e * gauss(0, 1))
            z_cogni.append(base + a_w * w_cogni[s_i] + a_e * gauss(0, 1))
            z_orc.append(base + a_w * w_orc[s_i] + a_e * gauss(0, 1))
        vt = [gauss(0, 1) for _ in range(nq_t)]
        zt_plain = []
        zt_cogni = []
        for q in range(nq_t):
            s_i = q // q_true
            base = a_u * u_s[s_i] + a_v * vt[q]
            zt_plain.append(base + a_w * w_plain[s_i] + a_e * gauss(0, 1))
            zt_cogni.append(base + a_w * w_cogni[s_i] + a_e * gauss(0, 1))

        # H4: cogni (as plain on true-target) vs filehash with accuracy lowered by `drop`
        w_file = [g4(0, 1) for _ in range(sessions)]
        zt_file = [
            a_u * u_s[q // q_true] + a_v * vt[q] + a_w * w_file[q // q_true] + a_e * g4(0, 1)
            for q in range(nq_t)
        ]
        for d in FILEHASH_DROP:
            ok4, _, _ = _decide_superiority(
                zt_plain, zt_file, thr_pt, _thr(plain_true - d), sessions, q_true
            )
            h4[d] += ok4

        ni_ok = {}
        for d in FALSE_ALARM_DROP:
            ok_all, ok_boot = _decide_ni(
                zt_cogni, zt_plain, thr_ct[d], thr_pt, sessions, brng, boot, q_true
            )
            ni_ok[d] = ok_all
            ni[d][0] += ok_all
            ni[d][1] += ok_boot

        for pl in plain_levels:
            thr_p = _thr(pl)
            h3_ok = _decide_h3(z_orc, z_plain, thr_oracle, thr_p, sessions, q_stale)
            h3[pl] += h3_ok
            for ca in stale_acc_cogni[pl]:
                rule, mc, _ = _decide_superiority(
                    z_cogni, z_plain, _thr(ca), thr_p, sessions, q_stale
                )
                h1[pl][ca][0] += rule
                h1[pl][ca][1] += mc
                if rule and h3_ok and ca in named_cogni:
                    for d in FALSE_ALARM_DROP:
                        if ni_ok[d]:
                            joint[(pl, ca, d)] += 1

    out: dict[str, Any] = {
        "sessions": sessions,
        "rho": rho,
        "shared": shared,
        "run_share": run_share,
        "questions_per_session": [q_stale, q_true],
        "nsim": nsim,
        "h1": {
            f"{pl:.2f}": {f"{a:.2f}": [v[0] / nsim, v[1] / nsim] for a, v in sorted(m.items())}
            for pl, m in h1.items()
        },
        "h3": {f"{pl:.2f}": v / nsim for pl, v in h3.items()},
        "h4": {f"{d:.2f}": v / nsim for d, v in h4.items()},
        "h2": {f"{d:.2f}": [v[0] / nsim, v[1] / nsim] for d, v in ni.items()},
        "joint": {f"{pl:.2f}|{ca:.2f}|{d:.2f}": v / nsim for (pl, ca, d), v in joint.items()},
    }
    out["mde"] = {
        f"{pl:.2f}": _mde({float(a): v[0] for a, v in out["h1"][f"{pl:.2f}"].items()}, pl)
        for pl in plain_levels
    }
    return out


def _mde(power_by_acc: dict[float, float], plain: float, target: float = 0.80) -> float | None:
    """Smallest lift (cogni accuracy minus plain) at 80% power, linear interpolation on the
    lift grid. None if the largest simulated lift does not reach it."""
    pts = sorted((round(a - plain, 2), p) for a, p in power_by_acc.items())
    pts = [(x, p) for x, p in pts if round(x / 0.05, 6) == round(x / 0.05)]  # grid points
    prev = None
    for x, p in pts:
        if p >= target:
            if prev is None or prev[1] >= target:
                return x
            (x0, p0) = prev
            return x0 + (target - p0) * (x - x0) / (p - p0)
        prev = (x, p)
    return None


def run_all(
    sessions: tuple[int, ...],
    rhos: tuple[float, ...],
    shared: float,
    *,
    nsim: int,
    seed: int,
    boot: int,
    plain_true: float,
    oracle: float,
    run_share: float = 1.0,
    q_stale: int = Q_STALE,
    q_true: int = Q_TRUE,
) -> dict[str, Any]:
    cells = []
    for s in sessions:
        for rho in rhos:
            cells.append(
                simulate(
                    s,
                    rho,
                    shared,
                    nsim=nsim,
                    seed=seed,
                    boot=boot,
                    plain_true=plain_true,
                    oracle=oracle,
                    run_share=run_share,
                    q_stale=q_stale,
                    q_true=q_true,
                )
            )
    return {
        "assumptions": {
            "questions_per_session": {"stale": q_stale, "true": q_true},
            "plain_wrong_stale": PLAIN_WRONG,
            "cogni_wrong_stale": COGNI_WRONG,
            "plain_true_accuracy": plain_true,
            "false_alarm_drop": FALSE_ALARM_DROP,
            "filehash_drop": FILEHASH_DROP,
            "oracle_accuracy": oracle,
            "shared_question_difficulty": shared,
            "run_share_of_rho": run_share,
            "nsim": nsim,
            "seed": seed,
            "boot_in_simulation": boot,
        },
        "cells": cells,
    }


# --------------------------------------------------------------------------- markdown


def _pc(x: float) -> str:
    return f"{100 * x:.0f}%"


def _find(res: dict[str, Any], s: int, rho: float) -> dict[str, Any]:
    for c in res["cells"]:
        if c["sessions"] == s and abs(c["rho"] - rho) < 1e-9:
            return c
    raise KeyError((s, rho))


def to_markdown(res: dict[str, Any]) -> str:
    a = res["assumptions"]
    sess = sorted({c["sessions"] for c in res["cells"]})
    rhos = sorted({c["rho"] for c in res["cells"]})
    L: list[str] = []
    L.append(
        f"Simulated with {a['nsim']} datasets per cell (seed {a['seed']}); Monte Carlo "
        "standard error of a power estimate is at most 0.016. Plain accuracy on "
        f"true-target questions {_pc(a['plain_true_accuracy'])}, oracle accuracy on "
        f"stale-target questions {_pc(a['oracle_accuracy'])}, shared question difficulty "
        f"{a['shared_question_difficulty']}; share of the within-session correlation "
        f"that is run-level (not shared across arms) {a['run_share_of_rho']}."
    )
    L.append("")
    L.append(
        "**H1 power** (decision rule: McNemar and session sign-flip both below 0.025). "
        "Rows: plain wrong rate -> cogni wrong rate on stale-target questions."
    )
    for rho in rhos:
        L.append("")
        L.append(f"Within-session correlation rho = {rho}")
        L.append("")
        L.append(
            "| Plain wrong -> cogni wrong | " + " | ".join(f"{s} sessions" for s in sess) + " |"
        )
        L.append("|---|" + "---|" * len(sess))
        for pw in PLAIN_WRONG:
            for cw in COGNI_WRONG:
                pl, ca = f"{1 - pw:.2f}", f"{1 - cw:.2f}"
                cells = []
                for s in sess:
                    c = _find(res, s, rho)
                    cells.append(_pc(c["h1"][pl][ca][0]))
                L.append(f"| {_pc(pw)} -> {_pc(cw)} | " + " | ".join(cells) + " |")
    L.append("")
    L.append(
        "**Minimum detectable lift in stale-target accuracy at 80% power** "
        "(cogni accuracy minus plain accuracy, linear interpolation on a 5-point grid; "
        "'>60' means not reached by a 60-point lift):"
    )
    L.append("")
    L.append("| Plain wrong rate | rho | " + " | ".join(f"{s} sessions" for s in sess) + " |")
    L.append("|---|---|" + "---|" * len(sess))
    for pw in PLAIN_WRONG:
        for rho in rhos:
            pl = f"{1 - pw:.2f}"
            cells = []
            for s in sess:
                m = _find(res, s, rho)["mde"][pl]
                cells.append(">60" if m is None else f"{100 * m:.0f} pts")
            L.append(f"| {_pc(pw)} | {rho} | " + " | ".join(cells) + " |")
    L.append("")
    L.append(
        "**H2 (non-inferiority, 10-point margin) power**: probability of claiming "
        "non-inferiority when cogni's true-target accuracy is 0, 5 or 10 points below "
        "plain. At 10 points this is the false-claim rate and should be at most 2.5%."
    )
    L.append("")
    L.append("| rho | Drop | " + " | ".join(f"{s} sessions" for s in sess) + " |")
    L.append("|---|---|" + "---|" * len(sess))
    for rho in rhos:
        for d in FALSE_ALARM_DROP:
            dk = f"{d:.2f}"
            cells = [
                f"{_pc(_find(res, s, rho)['h2'][dk][0])} ({_pc(_find(res, s, rho)['h2'][dk][1])})"
                for s in sess
            ]
            L.append(f"| {rho} | {int(100 * d)} pts | " + " | ".join(cells) + " |")
    L.append("")
    L.append(
        f"**H3 (positive control) power**: oracle at {_pc(a['oracle_accuracy'])} versus plain."
    )
    L.append("")
    L.append("| Plain wrong rate | rho | " + " | ".join(f"{s} sessions" for s in sess) + " |")
    L.append("|---|---|" + "---|" * len(sess))
    for pw in PLAIN_WRONG:
        for rho in rhos:
            pl = f"{1 - pw:.2f}"
            cells = [_pc(_find(res, s, rho)["h3"][pl]) for s in sess]
            L.append(f"| {_pc(pw)} | {rho} | " + " | ".join(cells) + " |")
    L.append("")
    L.append(
        "**H4 power**: cogni (true-target accuracy as plain's) versus filehash whose "
        "true-target accuracy is 0, 5, 10 or 20 points lower. The 0-point row is the "
        "false-claim rate."
    )
    L.append("")
    L.append("| rho | filehash lower by | " + " | ".join(f"{s} sessions" for s in sess) + " |")
    L.append("|---|---|" + "---|" * len(sess))
    for rho in rhos:
        for d in FILEHASH_DROP:
            cells = [_pc(_find(res, s, rho)["h4"][f"{d:.2f}"]) for s in sess]
            L.append(f"| {rho} | {int(100 * d)} pts | " + " | ".join(cells) + " |")
    L.append("")
    L.append(
        "**Joint power** (H1 and H2 and H3 all met, the pre-registered success "
        "criterion), rho = 0.2, cogni true-target accuracy equal to plain's (0 points "
        "lost) or 5 points lower:"
    )
    L.append("")
    L.append(
        "| Plain wrong -> cogni wrong | Drop | " + " | ".join(f"{s} sessions" for s in sess) + " |"
    )
    L.append("|---|---|" + "---|" * len(sess))
    for pw in PLAIN_WRONG:
        for cw in COGNI_WRONG:
            for d in (0.0, 0.05):
                key = f"{1 - pw:.2f}|{1 - cw:.2f}|{d:.2f}"
                cells = []
                for s in sess:
                    c = _find(res, s, 0.2)
                    cells.append(_pc(c["joint"][key]))
                L.append(
                    f"| {_pc(pw)} -> {_pc(cw)} | {int(100 * d)} pts | " + " | ".join(cells) + " |"
                )
    L.append("")
    L.append(
        "**Calibration of the decision rule under no effect** (cogni equal to plain on "
        "stale-target questions; share of simulated studies that claim H1): "
        "rule = the pre-registered one, McNemar only = question-level test alone."
    )
    L.append("")
    L.append(
        "| Plain wrong rate | rho | "
        + " | ".join(f"{s} sessions: rule / McNemar" for s in sess)
        + " |"
    )
    L.append("|---|---|" + "---|" * len(sess))
    for pw in PLAIN_WRONG:
        for rho in rhos:
            pl = f"{1 - pw:.2f}"
            cells = []
            for s in sess:
                v = _find(res, s, rho)["h1"][pl][pl]
                cells.append(f"{100 * v[0]:.1f}% / {100 * v[1]:.1f}%")
            L.append(f"| {_pc(pw)} | {rho} | " + " | ".join(cells) + " |")
    L.append("")
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--nsim", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=20261213)
    ap.add_argument("--boot", type=int, default=500)
    ap.add_argument("--sessions", type=int, nargs="+", default=list(SESSIONS))
    ap.add_argument("--rho", type=float, nargs="+", default=list(RHOS))
    ap.add_argument("--shared", type=float, default=0.25)
    ap.add_argument("--plain-true", type=float, default=0.90)
    ap.add_argument("--oracle", type=float, default=0.95)
    ap.add_argument(
        "--run-share",
        type=float,
        default=1.0,
        help="share of rho that is run-level (1.0 pessimistic, 0.0 optimistic)",
    )
    ap.add_argument(
        "--q-stale", type=int, default=Q_STALE, help="stale-target questions per session"
    )
    ap.add_argument("--q-true", type=int, default=Q_TRUE, help="true-target questions per session")
    ap.add_argument("--out", help="write the raw results as JSON")
    ap.add_argument("--md", help="write the tables as markdown")
    args = ap.parse_args(argv)
    res = run_all(
        tuple(args.sessions),
        tuple(args.rho),
        args.shared,
        nsim=args.nsim,
        seed=args.seed,
        boot=args.boot,
        plain_true=args.plain_true,
        oracle=args.oracle,
        run_share=args.run_share,
        q_stale=args.q_stale,
        q_true=args.q_true,
    )
    if args.out:
        Path(args.out).write_text(
            json.dumps(res, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
        )
    md = to_markdown(res)
    if args.md:
        Path(args.md).write_text(md, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
