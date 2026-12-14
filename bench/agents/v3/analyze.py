"""Analysis of the agent study v3 (the "briefing study").

Reads ``graded.jsonl`` (one row per question and arm, format in
PLAN-v3.md) and prints a markdown report with a
fixed verdict template for every hypothesis. Pure standard library, deterministic
(every bootstrap uses a seed derived from ``--seed`` and the name of the comparison),
and it calls no model.

Statistics, all paired on (session, question):

* Exact McNemar test (two-sided exact binomial test on the discordant pairs). It treats
  the questions as independent, which they are not: the questions of one session share
  the notes and one tool budget.
* Session-level exact sign-flip permutation test: per session, the difference in the
  number of correct answers between the two arms; under "no difference" the sign of each
  session's difference is exchangeable, and the exact distribution is enumerated. This
  respects the clustering by session.
* The **decision p-value is the larger of the two**. A hypothesis counts as shown only if
  both reject, so the clustering cannot make a result look better than the
  question-level test says, and the question-level test cannot hide a lack of
  session-level evidence.
* Intervals for a paired difference: percentile bootstrap that resamples whole SESSIONS
  (primary), a cluster-robust t interval (linearised ratio, S-1 degrees of freedom) and
  Newcombe's paired Wilson interval (ignores clustering, but never collapses to a
  point). The non-inferiority decision uses the lowest of the three lower limits.

Intention to treat (ITT, every graded run, over-budget ones included) decides the
verdicts. Per protocol (PP, sessions where either arm of the comparison went over budget
are dropped) is reported next to it and any disagreement is stated.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from collections import defaultdict
from collections.abc import Iterable, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

ARMS = ("none", "plain", "verify", "filehash", "cogni", "oracle", "closed")
# The closed-book control (v3.1): grade.py rows of arm `none` at budget 0 (no tools). It is
# kept apart from the `none` arm, which has tools, under the arm name `closed`.
CLOSED_ARM = "closed"
CLOSED_BOOK_MAX_STALE = 0.35  # above this the design is void: stale values are in memory
REQUIRED_FIELDS = (
    "session_id",
    "qid",
    "arm",
    "correct",
    "unsure",
    "stale_target",
    "family",
    "tool_calls",
    "tokens",
    "over_budget",
)

ALPHA_PRIMARY = 0.025  # H1 and H4, two-sided exact tests
ALPHA_SECONDARY = 0.05  # Holm family-wise
NI_MARGIN = 0.10  # H2: cogni may be at most 10 points worse than plain on true-target
H3_MIN_LIFT = 0.20  # positive control: oracle - plain on stale-target
EFFECT_OF_INTEREST = 0.10  # used only to word "no benefit of this size" vs "inconclusive"
DEFAULT_SEED = 0
DEFAULT_BOOT = 10000
CI_LEVEL = 0.95  # two-sided 95% = one-sided 97.5%, matching alpha 0.025


# --------------------------------------------------------------------------- loading


def load_rows(path: Path | str) -> list[dict[str, Any]]:
    """Read and validate graded.jsonl. Duplicates and missing fields are errors."""
    rows: list[dict[str, Any]] = []
    with open(path, encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{lineno}: not valid JSON ({exc})") from exc
            rows.append(row)
    return validate_rows(rows)


def validate_rows(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str]] = set()
    for i, row in enumerate(rows):
        missing = [f for f in REQUIRED_FIELDS if f not in row]
        if missing:
            raise ValueError(f"row {i}: missing fields {missing}")
        for f in ("correct", "unsure", "stale_target", "over_budget"):
            if not isinstance(row[f], bool):
                raise ValueError(f"row {i}: {f} must be a boolean, got {row[f]!r}")
        if row["arm"] not in ARMS:
            raise ValueError(f"row {i}: unknown arm {row['arm']!r}")
        arm = CLOSED_ARM if row["arm"] == "none" and row.get("budget") == 0 else row["arm"]
        key = (row["session_id"], row["qid"], arm)
        if key in seen:
            raise ValueError(f"row {i}: duplicate row for {key}")
        seen.add(key)
    return list(rows)


class Data:
    """Graded rows indexed by arm, session and question."""

    def __init__(self, rows: Sequence[dict[str, Any]]) -> None:
        self.rows = [
            {**r, "arm": CLOSED_ARM} if r["arm"] == "none" and r.get("budget") == 0 else r
            for r in rows
        ]
        self.cell: dict[tuple[str, str, str], dict[str, Any]] = {}
        self.runs: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for r in self.rows:
            self.cell[(r["arm"], r["session_id"], r["qid"])] = r
            self.runs[(r["arm"], r["session_id"])].append(r)
        self.sessions = sorted({r["session_id"] for r in self.rows})
        self.arms = [a for a in ARMS if any(k[0] == a for k in self.runs)]
        self.inconsistent_runs: list[str] = []
        self._run_meta: dict[tuple[str, str], dict[str, Any]] = {}
        for key, rs in self.runs.items():
            self._run_meta[key] = self._summarise_run(key, rs)

    def _summarise_run(self, key: tuple[str, str], rs: list[dict[str, Any]]) -> dict[str, Any]:
        over = {bool(r["over_budget"]) for r in rs}
        calls = {r["tool_calls"] for r in rs}
        toks = {r["tokens"] for r in rs}
        if len(over) > 1 or len(calls) > 1 or len(toks) > 1:
            self.inconsistent_runs.append(f"{key[0]}/{key[1]}")
        # A run is over budget if any of its rows says so (ITT stays conservative).
        calls_v = [c for c in calls if c is not None]
        toks_v = [t for t in toks if t is not None]
        return {
            "over_budget": any(over),
            "tool_calls": max(calls_v) if calls_v else None,
            "tokens": max(toks_v) if toks_v else None,
        }

    def restrict(self, sessions: Iterable[str]) -> Data:
        keep = set(sessions)
        return Data([r for r in self.rows if r["session_id"] in keep])

    def run_meta(self, arm: str, session: str) -> dict[str, Any] | None:
        return self._run_meta.get((arm, session))

    def over_budget(self, arm: str, session: str) -> bool:
        m = self.run_meta(arm, session)
        return bool(m and m["over_budget"])

    def has_run(self, arm: str, session: str) -> bool:
        return (arm, session) in self.runs

    def questions(self, arm: str, session: str, subset: str) -> list[dict[str, Any]]:
        rs = self.runs.get((arm, session), [])
        return sorted((r for r in rs if _in_subset(r, subset)), key=lambda r: r["qid"])


def _in_subset(row: dict[str, Any], subset: str) -> bool:
    if subset == "all":
        return True
    if subset == "stale":
        return bool(row["stale_target"])
    if subset == "true":
        return not row["stale_target"]
    raise ValueError(f"unknown subset {subset!r}")


# --------------------------------------------------------------------------- statistics


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p: 2 * P(X <= min(b, c)), X ~ Binomial(b + c, 1/2)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1))
    return min(1.0, 2.0 * tail / 2**n)


@lru_cache(maxsize=4096)
def _signflip_tails(values: tuple[int, ...]) -> dict[int, int]:
    """For sorted positive integers, count of sign patterns with |T| >= t, for each t."""
    dist: dict[int, int] = {0: 1}
    for v in values:
        nxt: dict[int, int] = defaultdict(int)
        for s, cnt in dist.items():
            nxt[s + v] += cnt
            nxt[s - v] += cnt
        dist = nxt
    abs_counts: dict[int, int] = defaultdict(int)
    for s, cnt in dist.items():
        abs_counts[abs(s)] += cnt
    tails: dict[int, int] = {}
    running = 0
    for t in sorted(abs_counts, reverse=True):
        running += abs_counts[t]
        tails[t] = running
    return tails


def signflip_exact(diffs: Iterable[int]) -> float:
    """Exact two-sided sign-flip permutation p on per-session integer differences."""
    nz = tuple(sorted(abs(int(d)) for d in diffs if int(d) != 0))
    if not nz:
        return 1.0
    obs = abs(sum(int(d) for d in diffs))
    tails = _signflip_tails(nz)
    # smallest attainable |T| >= obs
    ge = [t for t in tails if t >= obs]
    count = tails[min(ge)] if ge else 0
    return min(1.0, count / 2 ** len(nz))


def holm(pvals: Sequence[float]) -> list[float]:
    """Holm step-down adjusted p-values, in the input order."""
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvals[i]))
        adj[i] = running
    return adj


def wilson(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if n == 0:
        return (math.nan, math.nan)
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, centre - half), min(1.0, centre + half))


def newcombe_paired(both: int, a_only: int, b_only: int, neither: int) -> tuple[float, float]:
    """Newcombe (1998) method 10 interval for p1 - p2 from paired counts."""
    n = both + a_only + b_only + neither
    if n == 0:
        return (math.nan, math.nan)
    p1 = (both + a_only) / n
    p2 = (both + b_only) / n
    l1, u1 = wilson(both + a_only, n)
    l2, u2 = wilson(both + b_only, n)
    a, b, c, d = both, a_only, b_only, neither
    denom = (a + b) * (c + d) * (a + c) * (b + d)
    if denom == 0:
        phi = 0.0
    else:
        e = a * d - b * c
        cc = e - n / 2 if e > n / 2 else (0.0 if e >= 0 else float(e))
        phi = cc / math.sqrt(denom)
    diff = p1 - p2
    lo = diff - math.sqrt(
        max(0.0, (p1 - l1) ** 2 + (u2 - p2) ** 2 - 2 * phi * (p1 - l1) * (u2 - p2))
    )
    hi = diff + math.sqrt(
        max(0.0, (u1 - p1) ** 2 + (p2 - l2) ** 2 - 2 * phi * (u1 - p1) * (p2 - l2))
    )
    return (max(-1.0, lo), min(1.0, hi))


def _betacf(a: float, b: float, x: float) -> float:
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    d = tiny if abs(d) < tiny else d
    d = 1.0 / d
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = tiny if abs(d) < tiny else d
        c = 1.0 + aa / c
        c = tiny if abs(c) < tiny else c
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = tiny if abs(d) < tiny else d
        c = 1.0 + aa / c
        c = tiny if abs(c) < tiny else c
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-14:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(lbeta + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def t_cdf(t: float, df: float) -> float:
    x = df / (df + t * t)
    tail = 0.5 * _betainc(df / 2.0, 0.5, x)
    return 1.0 - tail if t > 0 else tail


@lru_cache(maxsize=256)
def t_quantile(p: float, df: int) -> float:
    """Student t quantile by bisection (p in (0.5, 1))."""
    lo, hi = 0.0, 1000.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def cluster_t_ci(
    d: Sequence[int], n: Sequence[int], level: float = CI_LEVEL
) -> tuple[float, float]:
    """Cluster-robust t interval for the ratio sum(d)/sum(n) (clusters = sessions)."""
    s = len(d)
    tot = sum(n)
    if s < 2 or tot == 0:
        return (math.nan, math.nan)
    est = sum(d) / tot
    resid2 = sum((di - est * ni) ** 2 for di, ni in zip(d, n))
    se = math.sqrt(s / (s - 1) * resid2) / tot
    tc = t_quantile(0.5 + level / 2, s - 1)
    return (est - tc * se, est + tc * se)


def cluster_bootstrap_ci(
    d: Sequence[int],
    n: Sequence[int],
    boot: int,
    rng: random.Random,
    level: float = CI_LEVEL,
) -> tuple[float, float]:
    """Percentile bootstrap that resamples whole sessions."""
    s = len(d)
    if s == 0:
        return (math.nan, math.nan)
    idx = range(s)
    est: list[float] = []
    for _ in range(boot):
        ch = rng.choices(idx, k=s)
        sn = sum(n[i] for i in ch)
        if sn:
            est.append(sum(d[i] for i in ch) / sn)
    if not est:
        return (math.nan, math.nan)
    est.sort()
    m = len(est)
    alpha = 1 - level
    lo = est[max(0, math.floor(m * alpha / 2))]
    hi = est[min(m - 1, math.ceil(m * (1 - alpha / 2)) - 1)]
    return (lo, hi)


# --------------------------------------------------------------------------- comparisons


class Comparison:
    """Paired comparison of arm A against arm B on one subset of questions."""

    def __init__(self, **kw: Any) -> None:
        self.__dict__.update(kw)

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def compare(
    data: Data,
    arm_a: str,
    arm_b: str,
    subset: str,
    *,
    per_protocol: bool = False,
    family: str | None = None,
    seed: int = DEFAULT_SEED,
    boot: int = DEFAULT_BOOT,
) -> Comparison:
    """Accuracy of A minus accuracy of B, paired by (session, question)."""
    both = a_only = b_only = neither = 0
    d_s: list[int] = []
    n_s: list[int] = []
    sessions_used: list[str] = []
    dropped_incomplete = 0
    dropped_over = 0
    for sid in data.sessions:
        if not (data.has_run(arm_a, sid) and data.has_run(arm_b, sid)):
            dropped_incomplete += 1
            continue
        if per_protocol and (data.over_budget(arm_a, sid) or data.over_budget(arm_b, sid)):
            dropped_over += 1
            continue
        qa = {r["qid"]: r for r in data.questions(arm_a, sid, subset)}
        qb = {r["qid"]: r for r in data.questions(arm_b, sid, subset)}
        common = sorted(set(qa) & set(qb))
        if family is not None:
            common = [q for q in common if qa[q]["family"] == family]
        if not common:
            continue
        d = 0
        for q in common:
            ca, cb = bool(qa[q]["correct"]), bool(qb[q]["correct"])
            d += int(ca) - int(cb)
            if ca and cb:
                both += 1
            elif ca:
                a_only += 1
            elif cb:
                b_only += 1
            else:
                neither += 1
        d_s.append(d)
        n_s.append(len(common))
        sessions_used.append(sid)
    n = both + a_only + b_only + neither
    acc_a = (both + a_only) / n if n else math.nan
    acc_b = (both + b_only) / n if n else math.nan
    diff = acc_a - acc_b if n else math.nan
    p_mc = mcnemar_exact(a_only, b_only)
    p_sf = signflip_exact(d_s)
    label = f"{arm_a}|{arm_b}|{subset}|{family}|{int(per_protocol)}"
    rng = random.Random(f"{seed}:{label}")
    boot_ci = cluster_bootstrap_ci(d_s, n_s, boot, rng)
    t_ci = cluster_t_ci(d_s, n_s)
    nc_ci = newcombe_paired(both, a_only, b_only, neither)
    lows = [x[0] for x in (boot_ci, t_ci, nc_ci) if not math.isnan(x[0])]
    highs = [x[1] for x in (boot_ci, t_ci, nc_ci) if not math.isnan(x[1])]
    return Comparison(
        arm_a=arm_a,
        arm_b=arm_b,
        subset=subset,
        family=family,
        per_protocol=per_protocol,
        n_sessions=len(d_s),
        n_questions=n,
        correct_a=both + a_only,
        correct_b=both + b_only,
        acc_a=acc_a,
        acc_b=acc_b,
        diff=diff,
        both=both,
        a_only=a_only,
        b_only=b_only,
        neither=neither,
        p_mcnemar=p_mc,
        p_signflip=p_sf,
        p_decision=max(p_mc, p_sf),
        ci_bootstrap=boot_ci,
        ci_t=t_ci,
        ci_newcombe=nc_ci,
        ci_low_conservative=min(lows) if lows else math.nan,
        ci_high_conservative=max(highs) if highs else math.nan,
        dropped_incomplete=dropped_incomplete,
        dropped_over_budget=dropped_over,
    )


# --------------------------------------------------------------------------- hypotheses


def _pct(x: float) -> str:
    return "n/a" if math.isnan(x) else f"{100 * x:+.1f}"


def _acc(x: float) -> str:
    return "n/a" if math.isnan(x) else f"{100 * x:.1f}%"


def _pv(x: float) -> str:
    if x is None or math.isnan(x):
        return "n/a"
    return "<0.0001" if x < 1e-4 else f"{x:.4f}"


def _p(x: float) -> str:
    if math.isnan(x):
        return "n/a"
    return "< 0.0001" if x < 1e-4 else f"= {x:.4f}"


def _ci(ci: tuple[float, float]) -> str:
    return f"[{_pct(ci[0])}, {_pct(ci[1])}]"


def _summary_lines(c: Comparison) -> list[str]:
    return [
        f"- {c.arm_a}: {c.correct_a}/{c.n_questions} correct ({_acc(c.acc_a)}); "
        f"{c.arm_b}: {c.correct_b}/{c.n_questions} ({_acc(c.acc_b)}); "
        f"{c.n_sessions} sessions.",
        f"- Difference ({c.arm_a} minus {c.arm_b}): {_pct(c.diff)} points. "
        f"95% CI, session-clustered bootstrap {_ci(c.ci_bootstrap)}; "
        f"cluster-robust t {_ci(c.ci_t)}; Newcombe paired {_ci(c.ci_newcombe)}.",
        f"- Discordant questions: only {c.arm_a} right = {c.a_only}, "
        f"only {c.arm_b} right = {c.b_only} (both right {c.both}, both wrong {c.neither}).",
        f"- Exact McNemar p {_p(c.p_mcnemar)}; session-level exact sign-flip p "
        f"{_p(c.p_signflip)}; decision p (the larger) {_p(c.p_decision)}.",
    ]


def superiority_verdict(c: Comparison, alpha: float, better: str, worse: str) -> tuple[str, str]:
    """Return (status, sentence) for 'A beats B' tests. Fixed wording, no spin."""
    if c.n_questions == 0 or math.isnan(c.diff):
        return ("NO DATA", "NO DATA: the comparison has no paired questions.")
    lo, hi = c.ci_bootstrap
    if c.p_decision < alpha and c.diff > 0:
        return (
            "SHOWN",
            f"SHOWN: {better} had higher accuracy than {worse} "
            f"(difference {_pct(c.diff)} points, decision p {_p(c.p_decision)}; alpha {alpha}).",
        )
    if c.p_decision < alpha and c.diff < 0:
        return (
            "OPPOSITE",
            f"OPPOSITE DIRECTION: {worse} had significantly higher accuracy than {better} "
            f"(difference {_pct(c.diff)} points, decision p {_p(c.p_decision)}; alpha {alpha}).",
        )
    base = (
        f"NOT SHOWN: decision p {_p(c.p_decision)} (needs < {alpha}); "
        f"the estimated difference was {_pct(c.diff)} points (95% CI {_ci(c.ci_bootstrap)})."
    )
    if not math.isnan(hi) and hi < EFFECT_OF_INTEREST:
        return (
            "NOT SHOWN (NO LARGE BENEFIT)",
            base + f" The upper limit is below {100 * EFFECT_OF_INTEREST:.0f} points, "
            "so a benefit of that size is excluded in this setting.",
        )
    return (
        "NOT SHOWN (INCONCLUSIVE)",
        base + " This is inconclusive: the interval contains both no effect and a benefit of "
        f"{100 * EFFECT_OF_INTEREST:.0f} points or more"
        + (
            ", and the point estimate being positive is not evidence of benefit."
            if lo <= 0 < c.diff
            else "."
        ),
    )


def noninferiority_verdict(c: Comparison, margin: float) -> tuple[str, str]:
    if c.n_questions == 0 or math.isnan(c.diff):
        return ("NO DATA", "NO DATA: the comparison has no paired questions.")
    lo = c.ci_low_conservative
    hi = c.ci_high_conservative
    desc = (
        f"difference {_pct(c.diff)} points, lowest 95% lower limit {_pct(lo)} "
        f"(margin {_pct(-margin)})"
    )
    if lo > -margin:
        return (
            "SHOWN",
            f"NON-INFERIORITY SHOWN: {desc}. Cogni-checked notes were not worse than plain "
            f"notes by more than {100 * margin:.0f} points on true-target questions.",
        )
    if hi < -margin:
        return (
            "INFERIOR",
            f"INFERIOR: {desc}; the whole interval is below the margin. "
            "Cogni-checked notes were worse than plain notes by more than "
            f"{100 * margin:.0f} points on true-target questions.",
        )
    return (
        "NOT SHOWN (INCONCLUSIVE)",
        f"NON-INFERIORITY NOT SHOWN: {desc}. The data cannot rule out a loss of "
        f"{100 * margin:.0f} points or more; this is inconclusive, not evidence of no harm.",
    )


class Results:
    """Everything the report needs, in plain data."""

    def __init__(self) -> None:
        self.d: dict[str, Any] = {}


def evaluate(
    data: Data,
    *,
    seed: int = DEFAULT_SEED,
    boot: int = DEFAULT_BOOT,
    expected_sessions: int | None = None,
    repo_of: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run the whole pre-registered analysis and return a JSON-friendly dict.

    ``repo_of`` (session id -> repository), optional, adds a leave-one-repository-out
    robustness table for H1 and H2.
    """
    res: dict[str, Any] = {
        "seed": seed,
        "boot": boot,
        "n_rows": len(data.rows),
        "n_sessions": len(data.sessions),
        "expected_sessions": expected_sessions,
        "arms_present": data.arms,
        "inconsistent_runs": sorted(data.inconsistent_runs),
    }
    banners: list[str] = []
    if expected_sessions is not None and len(data.sessions) != expected_sessions:
        banners.append(
            f"INCOMPLETE DATA: {len(data.sessions)} sessions present, "
            f"{expected_sessions} pre-registered. Verdicts below are for the data present only."
        )
    missing_runs = [
        f"{a}/{s}"
        for a in data.arms
        if a != CLOSED_ARM  # a control: it may be run on some of the sessions only
        for s in data.sessions
        if not data.has_run(a, s)
    ]
    if missing_runs:
        banners.append(
            f"MISSING RUNS: {len(missing_runs)} (arm, session) cells have no graded rows; "
            "paired comparisons drop those sessions."
        )
    if data.inconsistent_runs:
        banners.append(
            "INCONSISTENT RUN FIELDS: tool_calls, tokens or over_budget differ between "
            f"rows of the same run for {len(data.inconsistent_runs)} runs; the maximum is used."
        )
    res["missing_runs"] = missing_runs

    def cmp(a: str, b: str, subset: str, pp: bool = False, family: str | None = None) -> Comparison:
        return compare(data, a, b, subset, per_protocol=pp, family=family, seed=seed, boot=boot)

    out: dict[str, Any] = {}
    # ---- H3 first: it gates everything else
    h3: dict[str, Any] = {
        "hypothesis": "H3 positive control: oracle - plain >= 20 points, stale-target"
    }
    if "oracle" in data.arms and "plain" in data.arms:
        itt = cmp("oracle", "plain", "stale")
        pp = cmp("oracle", "plain", "stale", pp=True)

        def h3_pass(c: Comparison) -> bool:
            return c.n_questions > 0 and c.diff >= H3_MIN_LIFT and c.p_decision < ALPHA_PRIMARY

        h3.update(itt=itt.as_dict(), pp=pp.as_dict(), passed=h3_pass(itt), passed_pp=h3_pass(pp))
        if h3["passed"]:
            h3["verdict"] = (
                f"PASSED: oracle beat plain by {_pct(itt.diff)} points on stale-target "
                f"questions (decision p {_p(itt.p_decision)}); the harness can detect a "
                "large effect."
            )
        else:
            h3["verdict"] = (
                f"FAILED: oracle minus plain was {_pct(itt.diff)} points on stale-target "
                f"questions (decision p {_p(itt.p_decision)}); a pass needs at least "
                f"{100 * H3_MIN_LIFT:.0f} points and p < {ALPHA_PRIMARY}. VOID: the harness "
                "could not detect a large effect, so no claim is made about Cogni."
            )
    else:
        h3.update(
            passed=False,
            verdict="VOID: the oracle or plain arm is missing, so the "
            "positive control cannot be evaluated. No claim is made about Cogni.",
        )
    out["H3"] = h3
    void = not h3["passed"]
    if void:
        banners.insert(
            0,
            "VOID: the positive control (H3) failed or could not be evaluated. "
            "Every verdict below is for the record only; no claim is made about Cogni.",
        )
    closed = closed_book(data)
    out["closed_book"] = closed
    if closed["status"] == "VOID":
        void = True
        banners.insert(0, closed["verdict"])

    # ---- H1, H2, H4
    def with_pp(key: str, a: str, b: str, subset: str, kind: str) -> None:
        if not (a in data.arms and b in data.arms):
            out[key] = {"verdict": f"NO DATA: arm {a} or {b} is missing.", "status": "NO DATA"}
            return
        itt = cmp(a, b, subset)
        pp = cmp(a, b, subset, pp=True)
        if kind == "superiority":
            status, text = superiority_verdict(itt, ALPHA_PRIMARY, a, b)
            status_pp, text_pp = superiority_verdict(pp, ALPHA_PRIMARY, a, b)
        else:
            status, text = noninferiority_verdict(itt, NI_MARGIN)
            status_pp, text_pp = noninferiority_verdict(pp, NI_MARGIN)
        out[key] = {
            "itt": itt.as_dict(),
            "pp": pp.as_dict(),
            "status": status,
            "status_pp": status_pp,
            "verdict": text,
            "verdict_pp": text_pp,
            "pp_agrees": status == status_pp,
        }

    with_pp("H1", "cogni", "plain", "stale", "superiority")
    with_pp("H2", "cogni", "plain", "true", "noninferiority")
    with_pp("H4", "cogni", "filehash", "true", "superiority")
    out["voided"] = void

    # ---- overall success criterion from the plan
    h1, h2 = out["H1"], out["H2"]
    shown = not void and h1.get("status") == "SHOWN" and h2.get("status") == "SHOWN"
    out["overall"] = (
        "BENEFIT SHOWN (H1 and H2 hold and the positive control H3 passed), in this study's "
        "setting only: a fixed small tool budget, notes written by a template-like process, "
        "one model family, mature open-source Python."
        if shown
        else "BENEFIT NOT SHOWN. The pre-registered success criterion (H1 shown, H2 "
        "non-inferiority shown, H3 passed) was not met; see each hypothesis for whether the "
        "result is a null, inconclusive, void or harmful."
    )

    # ---- secondary tests, Holm family
    sec_defs = [
        ("S1 cogni vs verify, stale-target", "cogni", "verify", "stale"),
        ("S2 cogni vs verify, true-target", "cogni", "verify", "true"),
        ("S3 cogni vs filehash, stale-target", "cogni", "filehash", "stale"),
        ("S4 plain vs none, stale-target (does an unchecked note hurt?)", "plain", "none", "stale"),
        ("S5 plain vs none, true-target", "plain", "none", "true"),
        ("S6 oracle vs cogni, stale-target (left on the table)", "oracle", "cogni", "stale"),
    ]
    sec: list[dict[str, Any]] = []
    for name, a, b, subset in sec_defs:
        if a in data.arms and b in data.arms:
            c = cmp(a, b, subset)
            cp = cmp(a, b, subset, pp=True)
            sec.append({"name": name, "itt": c.as_dict(), "pp": cp.as_dict()})
        else:
            sec.append({"name": name, "itt": None, "pp": None})
    ps = [s["itt"]["p_decision"] for s in sec if s["itt"] is not None and s["itt"]["n_questions"]]
    adj = holm(ps) if ps else []
    it = iter(adj)
    for s in sec:
        if s["itt"] is not None and s["itt"]["n_questions"]:
            s["p_holm"] = next(it)
            s["significant_holm"] = s["p_holm"] < ALPHA_SECONDARY
        else:
            s["p_holm"] = None
            s["significant_holm"] = None
    out["secondary"] = sec

    # ---- descriptive tables (ITT and PP)
    out["arm_table"] = {"itt": arm_table(data, False), "pp": arm_table(data, True)}
    out["family_table"] = family_table(data)
    out["family_cogni_vs_plain"] = family_comparisons(data, cmp)
    out["effort"] = effort_comparisons(data, seed, boot)
    out["leave_one_repo_out"] = leave_one_repo_out(data, repo_of, seed, boot) if repo_of else []
    res["banners"] = banners
    res["hypotheses"] = out
    return res


def leave_one_repo_out(
    data: Data, repo_of: dict[str, str], seed: int, boot: int
) -> list[dict[str, Any]]:
    """H1 and H2 estimates with each repository dropped in turn (robustness, descriptive)."""
    out: list[dict[str, Any]] = []
    if not ("cogni" in data.arms and "plain" in data.arms):
        return out
    repos = sorted({repo_of[s] for s in data.sessions if s in repo_of})
    for repo in repos:
        keep = [s for s in data.sessions if repo_of.get(s) != repo]
        sub = data.restrict(keep)
        h1 = compare(sub, "cogni", "plain", "stale", seed=seed, boot=boot)
        h2 = compare(sub, "cogni", "plain", "true", seed=seed, boot=boot)
        out.append(
            {
                "dropped_repo": repo,
                "sessions_left": len(keep),
                "h1_diff": h1.diff,
                "h1_p_decision": h1.p_decision,
                "h2_diff": h2.diff,
                "h2_lowest_lower_limit": h2.ci_low_conservative,
            }
        )
    return out


def closed_book(data: Data) -> dict[str, Any]:
    """The closed-book control: accuracy on stale-target questions with no tools at all.

    Above CLOSED_BOOK_MAX_STALE the stale values are in the model's memory, the questions
    do not test whether a note can mislead, and the design is void."""
    rows = [r for r in data.rows if r["arm"] == CLOSED_ARM]
    stale = [r for r in rows if r["stale_target"]]
    if not stale:
        return {
            "status": "NOT RUN",
            "n_stale": 0,
            "accuracy_stale": None,
            "verdict": "NOT RUN: no closed-book control rows (arm none at budget 0) in the "
            "data, so it is not shown that the stale values are unknown without the code.",
        }
    k = sum(1 for r in stale if r["correct"])
    acc = k / len(stale)
    ok = acc <= CLOSED_BOOK_MAX_STALE
    verdict = (
        f"closed-book accuracy on stale-target questions was {k}/{len(stale)} "
        f"({100 * acc:.0f}%); the limit is {100 * CLOSED_BOOK_MAX_STALE:.0f}%."
    )
    return {
        "status": "PASSED" if ok else "VOID",
        "n_stale": len(stale),
        "k_stale": k,
        "accuracy_stale": acc,
        "verdict": ("PASSED: " if ok else "VOID: the design cannot test the question, ") + verdict,
    }


def arm_table(data: Data, per_protocol: bool) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for arm in data.arms:
        kept = [
            s
            for s in data.sessions
            if data.has_run(arm, s) and not (per_protocol and data.over_budget(arm, s))
        ]
        qs = [r for s in kept for r in data.runs[(arm, s)]]
        stale = [r for r in qs if r["stale_target"]]
        true = [r for r in qs if not r["stale_target"]]
        metas = [data.run_meta(arm, s) for s in kept]
        calls = [m["tool_calls"] for m in metas if m and m["tool_calls"] is not None]
        toks = [m["tokens"] for m in metas if m and m["tokens"] is not None]
        n_runs_all = sum(1 for s in data.sessions if data.has_run(arm, s))
        over = sum(1 for s in data.sessions if data.has_run(arm, s) and data.over_budget(arm, s))

        def acc(rs: list[dict[str, Any]]) -> dict[str, Any]:
            k = sum(1 for r in rs if r["correct"])
            return {"k": k, "n": len(rs), "acc": k / len(rs) if rs else math.nan}

        rows.append(
            {
                "arm": arm,
                "runs": len(kept),
                "overall": acc(qs),
                "stale": acc(stale),
                "true": acc(true),
                "unsure_rate": (sum(1 for r in qs if r["unsure"]) / len(qs)) if qs else math.nan,
                "mean_tool_calls": sum(calls) / len(calls) if calls else math.nan,
                "n_tool_calls": len(calls),
                "mean_tokens": sum(toks) / len(toks) if toks else math.nan,
                "n_tokens": len(toks),
                "over_budget_runs": over,
                "over_budget_rate": over / n_runs_all if n_runs_all else math.nan,
            }
        )
    return rows


def family_table(data: Data) -> list[dict[str, Any]]:
    fams = sorted({r["family"] for r in data.rows})
    rows = []
    for fam in fams:
        for arm in data.arms:
            rs = [r for r in data.rows if r["arm"] == arm and r["family"] == fam]
            for subset in ("stale", "true"):
                sub = [r for r in rs if _in_subset(r, subset)]
                k = sum(1 for r in sub if r["correct"])
                rows.append(
                    {
                        "family": fam,
                        "arm": arm,
                        "subset": subset,
                        "k": k,
                        "n": len(sub),
                        "acc": k / len(sub) if sub else math.nan,
                    }
                )
    return rows


def family_comparisons(data: Data, cmp: Any) -> list[dict[str, Any]]:
    out = []
    if not ("cogni" in data.arms and "plain" in data.arms):
        return out
    for fam in sorted({r["family"] for r in data.rows}):
        for subset in ("stale", "true"):
            c = cmp("cogni", "plain", subset, False, fam)
            if c.n_questions:
                out.append(c.as_dict())
    return out


def effort_comparisons(data: Data, seed: int, boot: int) -> list[dict[str, Any]]:
    """Paired session-level differences in tool calls and tokens, with a clustered CI."""
    out: list[dict[str, Any]] = []
    for a, b in (("cogni", "plain"), ("cogni", "verify"), ("cogni", "filehash")):
        if not (a in data.arms and b in data.arms):
            continue
        for metric in ("tool_calls", "tokens"):
            diffs: list[float] = []
            for s in data.sessions:
                ma, mb = data.run_meta(a, s), data.run_meta(b, s)
                if ma and mb and ma[metric] is not None and mb[metric] is not None:
                    diffs.append(ma[metric] - mb[metric])
            if not diffs:
                out.append({"a": a, "b": b, "metric": metric, "n": 0})
                continue
            rng = random.Random(f"{seed}:effort:{a}:{b}:{metric}")
            means = []
            for _ in range(boot):
                ch = rng.choices(diffs, k=len(diffs))
                means.append(sum(ch) / len(ch))
            means.sort()
            lo = means[max(0, math.floor(boot * 0.025))]
            hi = means[min(boot - 1, math.ceil(boot * 0.975) - 1)]
            out.append(
                {
                    "a": a,
                    "b": b,
                    "metric": metric,
                    "n": len(diffs),
                    "mean_diff": sum(diffs) / len(diffs),
                    "ci": (lo, hi),
                }
            )
    return out


# --------------------------------------------------------------------------- report

CAVEATS = """\
- Same author: the people who built Cogni built this study. Protection comes from the
  pre-registration, hashed answer keys, mechanical grading and publishing every result.
- Tool restrictions (read-only tools, a call budget) are instructed, not enforced; the
  reported tool counts and the over-budget rate are the only audit.
- One model family, one run per (session, arm), mature open-source Python repositories.
- The budget is shared across the six questions of a session; the questions of a session
  are correlated, which is why session-clustered intervals and the session-level test are
  used next to the question-level McNemar test.
- Notes are generated, not written by real agents over real work; real agents differ.
- Facts that Cogni cannot see (a new subclass, a new caller elsewhere) are included only
  if the task generator included them; the per-family table shows where any effect sits."""


def _arm_rows_md(rows: list[dict[str, Any]]) -> list[str]:
    lines = [
        "| Arm | Runs | Overall | Stale-target | True-target | UNSURE | Tool calls (mean) "
        "| Tokens (mean) | Over budget (runs, of all runs) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:

        def cell(x: dict[str, Any]) -> str:
            return f"{x['k']}/{x['n']} ({_acc(x['acc'])})"

        calls = "n/a" if math.isnan(r["mean_tool_calls"]) else f"{r['mean_tool_calls']:.1f}"
        toks = "n/a" if math.isnan(r["mean_tokens"]) else f"{r['mean_tokens']:.0f}"
        lines.append(
            f"| {r['arm']} | {r['runs']} | {cell(r['overall'])} | {cell(r['stale'])} | "
            f"{cell(r['true'])} | {_acc(r['unsure_rate'])} | {calls} (n={r['n_tool_calls']}) | "
            f"{toks} (n={r['n_tokens']}) | "
            f"{r['over_budget_runs']} ({_acc(r['over_budget_rate'])}) |"
        )
    return lines


def _cmp_from_dict(d: dict[str, Any]) -> Comparison:
    return Comparison(**d)


def render_report(res: dict[str, Any]) -> str:
    """Markdown report from evaluate() output. Pure function of its input."""
    h = res["hypotheses"]
    L: list[str] = []
    L.append("# Agent study v3: analysis report")
    L.append("")
    L.append(
        f"Rows: {res['n_rows']}; sessions: {res['n_sessions']}"
        + (f" of {res['expected_sessions']} pre-registered" if res["expected_sessions"] else "")
        + f"; arms present: {', '.join(res['arms_present'])}; bootstrap seed {res['seed']}, "
        f"{res['boot']} resamples (whole sessions)."
    )
    L.append("")
    for b in res["banners"]:
        L.append(f"> **{b}**")
        L.append("")
    cb = h.get("closed_book")
    if cb:
        L.append(f"**Closed-book control:** {cb['verdict']}")
        L.append("")
    L.append("## Verdicts (intention to treat)")
    L.append("")
    L.append(f"**Overall:** {h['overall']}")
    L.append("")
    names = {
        "H1": "H1 (primary): benefit. cogni vs plain, stale-target accuracy",
        "H2": "H2 (harm): non-inferiority. cogni vs plain, true-target accuracy, margin 10 points",
        "H3": "H3 (positive control): oracle vs plain, stale-target accuracy, at least 20 points",
        "H4": "H4: cogni vs filehash, true-target accuracy (do false flags cost accuracy?)",
    }
    for key in ("H1", "H2", "H3", "H4"):
        blk = h[key]
        L.append(f"### {names[key]}")
        L.append("")
        if key == "H3":
            if "itt" in blk:
                L.extend(_summary_lines(_cmp_from_dict(blk["itt"])))
            L.append(f"- **Verdict:** {blk['verdict']}")
            if "passed_pp" in blk and blk["passed_pp"] != blk["passed"]:
                L.append(
                    "- Per-protocol analysis gives a different pass/fail outcome; "
                    "see the per-protocol section."
                )
        else:
            if "itt" in blk:
                L.extend(_summary_lines(_cmp_from_dict(blk["itt"])))
                v = blk["verdict"]
                if h["voided"]:
                    v = "VOID (positive control failed). For the record only: " + v
                L.append(f"- **Verdict:** {v}")
                pp = _cmp_from_dict(blk["pp"])
                agree = "agrees" if blk["pp_agrees"] else "DOES NOT AGREE"
                L.append(
                    f"- Per protocol (sessions with an over-budget run dropped: "
                    f"{pp.dropped_over_budget}; {pp.n_sessions} sessions left): "
                    f"difference {_pct(pp.diff)} points, decision p {_p(pp.p_decision)}; "
                    f"{agree} with the ITT verdict ({blk['status_pp']})."
                )
            else:
                L.append(f"- **Verdict:** {blk['verdict']}")
        L.append("")
    L.append("## Per arm (intention to treat)")
    L.append("")
    L.extend(_arm_rows_md(h["arm_table"]["itt"]))
    L.append("")
    L.append("## Per arm (per protocol: over-budget runs excluded)")
    L.append("")
    L.extend(_arm_rows_md(h["arm_table"]["pp"]))
    L.append("")
    L.append("## Secondary tests (Holm adjusted over these six, alpha 0.05)")
    L.append("")
    L.append(
        "| Test | A | B | Difference (pts) | Discordant (A only / B only) | Decision p "
        "| Holm p | Significant |"
    )
    L.append("|---|---|---|---|---|---|---|---|")
    for s in h["secondary"]:
        if s["itt"] is None or not s["itt"]["n_questions"]:
            L.append(f"| {s['name']} | no data | | | | | | |")
            continue
        c = _cmp_from_dict(s["itt"])
        L.append(
            f"| {s['name']} | {_acc(c.acc_a)} | {_acc(c.acc_b)} | {_pct(c.diff)} | "
            f"{c.a_only} / {c.b_only} | {_pv(c.p_decision)} | {_pv(s['p_holm'])} | "
            f"{'yes' if s['significant_holm'] else 'no'} |"
        )
    L.append("")
    L.append("## Effort: paired per-session differences (cogni minus other arm)")
    L.append("")
    L.append("| Comparison | Metric | Sessions | Mean difference | 95% CI (session bootstrap) |")
    L.append("|---|---|---|---|---|")
    for e in h["effort"]:
        if not e["n"]:
            L.append(f"| {e['a']} vs {e['b']} | {e['metric']} | 0 | n/a | n/a |")
        else:
            L.append(
                f"| {e['a']} vs {e['b']} | {e['metric']} | {e['n']} | {e['mean_diff']:+.1f} | "
                f"[{e['ci'][0]:+.1f}, {e['ci'][1]:+.1f}] |"
            )
    L.append("")
    if h["leave_one_repo_out"]:
        L.append("## Leave one repository out (robustness; descriptive)")
        L.append("")
        L.append(
            "| Repository dropped | Sessions left | H1 difference (pts) | H1 decision p "
            "| H2 difference (pts) | H2 lowest lower limit (pts) |"
        )
        L.append("|---|---|---|---|---|---|")
        for r in h["leave_one_repo_out"]:
            L.append(
                f"| {r['dropped_repo']} | {r['sessions_left']} | {_pct(r['h1_diff'])} | "
                f"{_pv(r['h1_p_decision'])} | {_pct(r['h2_diff'])} | "
                f"{_pct(r['h2_lowest_lower_limit'])} |"
            )
        L.append("")
    L.append("## Per family (exploratory; no adjustment, small cells)")
    L.append("")
    L.append("Accuracy by arm: correct / questions.")
    L.append("")
    arms = res["arms_present"]
    L.append("| Family | Targets | " + " | ".join(arms) + " |")
    L.append("|---|---|" + "---|" * len(arms))
    by: dict[tuple[str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
    for r in h["family_table"]:
        by[(r["family"], r["subset"])][r["arm"]] = r
    for (fam, subset), cells in sorted(by.items()):
        parts = []
        for a in arms:
            x = cells.get(a)
            parts.append(f"{x['k']}/{x['n']} ({_acc(x['acc'])})" if x and x["n"] else "n/a")
        L.append(f"| {fam} | {subset} | " + " | ".join(parts) + " |")
    L.append("")
    if h["family_cogni_vs_plain"]:
        L.append("cogni vs plain by family (exploratory, raw decision p, not adjusted):")
        L.append("")
        L.append(
            "| Family | Targets | Questions | Difference (pts) | Cogni only / plain only | p |"
        )
        L.append("|---|---|---|---|---|---|")
        for d in h["family_cogni_vs_plain"]:
            c = _cmp_from_dict(d)
            L.append(
                f"| {c.family} | {c.subset} | {c.n_questions} | {_pct(c.diff)} | "
                f"{c.a_only} / {c.b_only} | {_pv(c.p_decision)} |"
            )
        L.append("")
    L.append("## Reading this report")
    L.append("")
    L.append(CAVEATS)
    L.append("")
    return "\n".join(L)


# --------------------------------------------------------------------------- cli


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Analyse agent study v3 graded.jsonl")
    ap.add_argument("graded", help="path to graded.jsonl")
    ap.add_argument("--out", help="write the markdown report here (default: stdout)")
    ap.add_argument("--json", dest="json_out", help="write the full results as JSON here")
    ap.add_argument(
        "--seed", type=int, default=DEFAULT_SEED, help="bootstrap seed (pre-registered)"
    )
    ap.add_argument("--boot", type=int, default=DEFAULT_BOOT, help="bootstrap resamples")
    ap.add_argument("--tasks", help="tasks.private.json: adds a leave-one-repository-out table")
    ap.add_argument(
        "--expected-sessions",
        type=int,
        default=None,
        help="pre-registered number of sessions; a banner is added if different",
    )
    args = ap.parse_args(argv)
    data = Data(load_rows(args.graded))
    repo_of = None
    if args.tasks:
        spec = json.loads(Path(args.tasks).read_text(encoding="utf-8"))
        repo_of = {s["session_id"]: s["repo"] for s in spec["sessions"]}
    res = evaluate(
        data,
        seed=args.seed,
        boot=args.boot,
        expected_sessions=args.expected_sessions,
        repo_of=repo_of,
    )
    text = render_report(res)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    else:
        sys.stdout.write(text + "\n")
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(res, indent=2, sort_keys=True, default=_json_default) + "\n",
            encoding="utf-8",
        )
    return 0


def _json_default(o: Any) -> Any:
    if isinstance(o, float) and math.isnan(o):
        return None
    if isinstance(o, tuple):
        return list(o)
    raise TypeError(f"not serialisable: {type(o)}")


if __name__ == "__main__":
    raise SystemExit(main())
