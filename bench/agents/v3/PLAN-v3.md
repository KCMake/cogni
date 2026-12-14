# Agent study v3 ("the briefing study"): design, analysis and power

Status: designed, analysis code written and tested on synthetic data. No arm under test
has been run. A first calibration failed and the design was revised: see section 12
(v3.1), which overrides sections 3, 4, 8 and 10 where they differ. The text to push before any run is
[PREREGISTRATION-agents-v3.md](PREREGISTRATION-agents-v3.md); the tooling that builds
sessions, prompts and grades is described in [README.md](README.md); this file is the
reasoning and the numbers. Files: `analyze.py` (analysis and report), `simulate_power.py`
(power), `choose_repos.py` (repository draw), `tests/test_agents_v3_analysis.py`.

## 1. Question

When an agent starts with many notes about a code base written in earlier sessions, and
cannot afford to re-check all of them, does it answer correctly more often if Cogni has
checked the notes (labels, and the code then and now for outdated ones)? And does that
come at a cost, because false alarms make it discard notes that are still true?

Cogni can only help where a note went stale because the code it cites, or something that
code reads, changed. It cannot see a new subclass or a new caller elsewhere, and the
families in this study are limited to facts Cogni verifies.

## 2. Why earlier studies could not show a benefit

- **Pilot ([RESULTS.md](../RESULTS.md)).** Every question could be re-checked with one
  read (the note cited the file and lines), so agents re-checked, got 12 of 12 right in
  every arm, and there was nothing for a checker to fix. A valid null, and a design that
  could not have shown anything else.
- **Plan v2 ([PLAN-v2.md](../PLAN-v2.md), [STAGE0-RESULTS.md](../STAGE0-RESULTS.md)).**
  The budget idea was right, but the study was restricted to cross-file `default` facts.
  Stage 0 on 19 Python repositories found 125 such facts and none stale at 400 commits
  (NO-GO, no agent run).
- **What v3 changes.** (a) 16 notes at once and one small shared tool budget, so an agent
  cannot verify them all; the value of an automatic check is verification at scale.
  (b) All families Cogni verifies and real history makes stale (same-file defaults,
  constants, parameter names), not only cross-file defaults. (c) Real history only, no
  injected changes. (d) Head-to-head arms against a coarse flag (file hash, the approach of
  competing tools) and against "just tell the agent to verify". (e) Stale-target and
  still-true-target questions, so benefit and harm are measured together. (f) An oracle
  arm as a positive control. (g) Hashed answer keys, mechanical grading, pre-registration
  before any run.

## 3. Design

**Session** = one run of one arm. Repository R (Python, from the Stage 0 qualifying list)
at a pinned new commit B; old commit A = B minus G first-parent commits, G in {150, 400}.
Sixteen notes written at A (one fact each, text like an agent would write, with the cited
lines at A). Six questions about B, each about one note: 3 stale-target, 3 true-target.
The other 10 notes are distractors. Gold answers are derived twice (syntax tree; text of
git at B), disagreements are dropped and counted, and the answers are stored only as salted
hashes. Details and the three fact families (`default`, `constant`, `params`) are in
[README.md](README.md).

**Agent.** Repository tree at B without `.git`; read-only tool (Read only, see section 12);
at most T tool calls for all six questions together; final lines `ANSWER n: ...`.

**Arms** (same sessions and questions; only the notes block differs):

| Arm | Notes block | Role |
|---|---|---|
| `none` | no notes | floor, calibration, "does an unchecked note help or hurt" |
| `plain` | the 16 notes, no label | the comparison for H1 and H2 |
| `verify` | plain plus "verify a note against the code before you rely on it" | does telling the agent to check do the same job |
| `filehash` | CHANGED or UNCHANGED by whether the cited file differs between A and B | what a file-hash tool can say (H4) |
| `cogni` | real Cogni output at B | treatment |
| `oracle` | perfect label and the correct current value for stale notes | positive control (H3) and ceiling |

**What the dry run showed (S-A, development repositories only).** About 90% of the stale
facts are `params` facts; defaults and constants rarely change. And on those repositories
every cited file differs between A and B, so `filehash` flags every note CHANGED. Two
consequences, both stated in the pre-registration:

1. A stale-target result is mostly a result about `params` facts. Per-family results are
   reported but a family with a handful of stale questions has no power (at 24 sessions
   there are 72 stale-target questions per arm; about 7 of them are not `params`; even
   seven discordant questions all in one direction give an exact p of 0.016, so nothing
   short of a clean sweep could show anything).
2. `filehash` may be close to a blanket "everything changed" warning. Then H4 (cogni vs
   filehash on true-target questions) measures whether a blanket warning makes agents
   throw away true notes, not whether Cogni's discrimination is better than a hash's.
   It may have little to measure, and the power table below shows how little: at 24
   sessions a 10-point difference is detected 17% of the time. The share of true-target
   notes the `filehash` arm labels CHANGED is computed from the prompts and reported
   before any run (the generator tries to give 2 of 3 true targets a changed file and 1 an
   unchanged one, so some discrimination remains if that holds).

**Grading** is mechanical (`grade.py`): no answer line, an invalid answer, or `UNSURE` is
wrong. `over_budget` = reported tool calls above T.

## 4. Budget and calibration rule

T is the smallest of {2, 3, 4, 6, 8} (widened after the first calibration, section 12)
for which, on development-repository calibration sessions only (click and requests with
the date filter; arms `none` and `oracle`, plus the closed-book control), `none`
accuracy over all questions is in [0.15, 0.60] and `oracle` accuracy is at least 0.90, and
closed-book accuracy on stale-target questions is at most 0.35 (`calibrate.py`, which never reads `plain`, `verify`, `filehash` or `cogni`). If no T
qualifies, the study does not go on: the tasks or tools are fixed and calibration is
repeated on fresh sessions. T is chosen without any result of the arms under test. A
critic can still say T was set so that notes matter; the rule is the only defence, plus
publishing `none` accuracy at the chosen T.

## 5. Hypotheses (pre-registered; wording of verdicts in `analyze.py`)

- **H1 (primary).** Accuracy on stale-target questions: `cogni` > `plain`. Alpha 0.025.
- **H2 (harm).** Accuracy on true-target questions: `cogni` not worse than `plain` by more
  than 10 points (non-inferiority, one-sided alpha 0.025; the interval is always reported).
- **H3 (positive control).** `oracle` - `plain` >= 20 points on stale-target questions
  (and p < 0.025). If not, the harness is VOID: it could not detect a large effect and
  no claim about Cogni is made.
- **H4.** Accuracy on true-target questions: `cogni` > `filehash`. Alpha 0.025.
- **Secondary (Holm, six tests):** cogni vs verify (stale, true); cogni vs filehash
  (stale); plain vs none (stale, true); oracle vs cogni (stale). Descriptive: tool calls,
  tokens, UNSURE rate, over-budget rate, per family.
- **Success criterion.** Benefit shown only if H1 shown, H2 non-inferiority shown and H3
  passed. Anything else is reported as not shown, inconclusive, void or harmful, in those
  words, with no "trend" language.

## 6. Analysis (implemented in `analyze.py`, tested on synthetic data)

All comparisons are paired on (session, question), the same questions in every arm.

- **Question-level test:** exact two-sided McNemar test on the discordant questions.
  It assumes the questions are independent. They are not: the six questions of a run share
  one tool budget and one agent.
- **Cluster-respecting test:** exact two-sided sign-flip permutation test on the
  per-session difference in the number of correct answers (sessions are the clusters;
  the distribution is enumerated exactly).
- **Decision p-value = the larger of the two.** A result counts only if both reject.
  The simulation below shows why: with run-level correlation 0.4, the McNemar test alone
  claims a benefit that does not exist in 2.4% to 4.0% of studies (one direction; nominal
  1.25%), and 1.2% to 1.8% at rho 0.2; the decision rule claims it in 1.0% or fewer.
- **Intervals** for the difference in accuracy: percentile bootstrap resampling whole
  sessions (10,000 resamples, fixed seed), cluster-robust t (linearised ratio,
  sessions - 1 degrees of freedom), and Newcombe's paired Wilson interval (ignores
  clustering but never collapses to a point when no questions are discordant). H2 uses
  the lowest of the three lower limits, because the bootstrap alone claims
  non-inferiority too often at 16 to 24 sessions (false-claim rate 3% to 6% at a true
  10-point loss, against 2% to 3% for the rule used).
- **Intention to treat is primary** (every run, over-budget runs graded as returned);
  per protocol (sessions where either arm of the comparison went over budget are
  dropped) is reported next to it and any disagreement is stated in the verdict.
- **Holm adjustment** over the six secondary tests (decision p-values).
- **Per family, leave-one-repository-out, effort (tool calls, tokens)** are descriptive.
- Everything is deterministic: bootstrap seeds derive from `--seed` and the name of the
  comparison; the report is a pure function of `graded.jsonl` and the seed.
- Verdict wording is fixed. For H1 and H4: SHOWN; NOT SHOWN (NO LARGE BENEFIT: upper
  limit below 10 points); NOT SHOWN (INCONCLUSIVE); OPPOSITE DIRECTION. For H2:
  NON-INFERIORITY SHOWN, INFERIOR, NOT SHOWN (INCONCLUSIVE). For H3: PASSED or FAILED
  (VOID, printed as a banner above every verdict).

## 7. Power

Simulation (`simulate_power.py`, 2,000 simulated studies per cell, seed 20261213;
Monte Carlo error at most 1.6 points; raw results in `power/`). Model: a probit model
with a session effect shared by all arms, an effect of one run (one arm in one session)
that is not shared, a question effect shared by all arms (shared difficulty 0.25), and
independent noise, so each arm has exactly its stated accuracy. "Within-session
correlation rho" (0, 0.2, 0.4) is the latent correlation between two questions of one
run; in the primary tables all of it is run-level, which is the pessimistic reading
(a shared session difficulty cancels in a paired comparison and helps the design).
Assumptions chosen before looking at results: plain wrong rate on stale-target 30%,
50%, 70%; cogni wrong rate 10%, 15%, 25%; plain accuracy on true-target 90%, cogni lower
by 0, 5 or 10 points (false alarms); oracle 95% on stale-target; the benefit does not vary
between sessions (heterogeneity would lower power further); 3 stale and 3 true questions
per session; the decision rules of section 6 (bootstrap with 500 resamples in the
simulation, 10,000 in the analysis). **The effects are assumptions, not predictions.** In
particular a cogni wrong rate of 10% to 25% on `params` facts has not been measured; the
H1 result tables should be read as "if the effect is this big, this is the chance".

### 7.1 Primary tables (rho 0, 0.2, 0.4; 16, 24, 36, 48 sessions)

Simulated with 2000 datasets per cell (seed 20261213); Monte Carlo standard error of a power estimate is at most 0.016. Plain accuracy on true-target questions 90%, oracle accuracy on stale-target questions 95%, shared question difficulty 0.25; share of the within-session correlation that is run-level (not shared across arms) 1.0.

**H1 power** (decision rule: McNemar and session sign-flip both below 0.025). Rows: plain wrong rate -> cogni wrong rate on stale-target questions.

Within-session correlation rho = 0.0

| Plain wrong -> cogni wrong | 16 sessions | 24 sessions | 36 sessions | 48 sessions |
|---|---|---|---|---|
| 30% -> 10% | 41% | 72% | 93% | 98% |
| 30% -> 15% | 18% | 36% | 63% | 79% |
| 30% -> 25% | 2% | 3% | 5% | 7% |
| 50% -> 10% | 98% | 100% | 100% | 100% |
| 50% -> 15% | 89% | 99% | 100% | 100% |
| 50% -> 25% | 50% | 78% | 94% | 99% |
| 70% -> 10% | 100% | 100% | 100% | 100% |
| 70% -> 15% | 100% | 100% | 100% | 100% |
| 70% -> 25% | 98% | 100% | 100% | 100% |

Within-session correlation rho = 0.2

| Plain wrong -> cogni wrong | 16 sessions | 24 sessions | 36 sessions | 48 sessions |
|---|---|---|---|---|
| 30% -> 10% | 37% | 64% | 86% | 96% |
| 30% -> 15% | 17% | 32% | 52% | 69% |
| 30% -> 25% | 2% | 4% | 5% | 7% |
| 50% -> 10% | 93% | 100% | 100% | 100% |
| 50% -> 15% | 81% | 97% | 100% | 100% |
| 50% -> 25% | 41% | 67% | 87% | 96% |
| 70% -> 10% | 100% | 100% | 100% | 100% |
| 70% -> 15% | 100% | 100% | 100% | 100% |
| 70% -> 25% | 94% | 100% | 100% | 100% |

Within-session correlation rho = 0.4

| Plain wrong -> cogni wrong | 16 sessions | 24 sessions | 36 sessions | 48 sessions |
|---|---|---|---|---|
| 30% -> 10% | 30% | 54% | 78% | 90% |
| 30% -> 15% | 14% | 27% | 43% | 60% |
| 30% -> 25% | 2% | 3% | 5% | 6% |
| 50% -> 10% | 87% | 99% | 100% | 100% |
| 50% -> 15% | 72% | 92% | 99% | 100% |
| 50% -> 25% | 35% | 56% | 80% | 92% |
| 70% -> 10% | 100% | 100% | 100% | 100% |
| 70% -> 15% | 98% | 100% | 100% | 100% |
| 70% -> 25% | 88% | 99% | 100% | 100% |

**Minimum detectable lift in stale-target accuracy at 80% power** (cogni accuracy minus plain accuracy, linear interpolation on a 5-point grid; '>60' means not reached by a 60-point lift):

| Plain wrong rate | rho | 16 sessions | 24 sessions | 36 sessions | 48 sessions |
|---|---|---|---|---|---|
| 30% | 0.0 | >60 | 22 pts | 18 pts | 15 pts |
| 30% | 0.2 | >60 | 23 pts | 19 pts | 17 pts |
| 30% | 0.4 | >60 | 24 pts | 20 pts | 18 pts |
| 50% | 0.0 | 33 pts | 26 pts | 21 pts | 18 pts |
| 50% | 0.2 | 35 pts | 28 pts | 23 pts | 20 pts |
| 50% | 0.4 | 38 pts | 31 pts | 25 pts | 22 pts |
| 70% | 0.0 | 34 pts | 27 pts | 21 pts | 18 pts |
| 70% | 0.2 | 38 pts | 29 pts | 24 pts | 20 pts |
| 70% | 0.4 | 41 pts | 33 pts | 26 pts | 22 pts |

**H2 (non-inferiority, 10-point margin) power**: probability of claiming non-inferiority when cogni's true-target accuracy is 0, 5 or 10 points below plain. At 10 points this is the false-claim rate and should be at most 2.5%.

| rho | Drop | 16 sessions | 24 sessions | 36 sessions | 48 sessions |
|---|---|---|---|---|---|
| 0.0 | 0 pts | 31% (44%) | 47% (61%) | 68% (74%) | 82% (86%) |
| 0.0 | 5 pts | 10% (17%) | 12% (22%) | 19% (24%) | 24% (31%) |
| 0.0 | 10 pts | 2% (5%) | 2% (4%) | 3% (4%) | 2% (3%) |
| 0.2 | 0 pts | 30% (41%) | 46% (58%) | 62% (65%) | 75% (79%) |
| 0.2 | 5 pts | 10% (15%) | 14% (21%) | 17% (20%) | 24% (28%) |
| 0.2 | 10 pts | 2% (5%) | 3% (5%) | 3% (4%) | 3% (4%) |
| 0.4 | 0 pts | 29% (38%) | 40% (49%) | 56% (59%) | 71% (73%) |
| 0.4 | 5 pts | 10% (15%) | 13% (19%) | 17% (19%) | 21% (25%) |
| 0.4 | 10 pts | 3% (4%) | 3% (5%) | 2% (3%) | 2% (3%) |

**H3 (positive control) power**: oracle at 95% versus plain.

| Plain wrong rate | rho | 16 sessions | 24 sessions | 36 sessions | 48 sessions |
|---|---|---|---|---|---|
| 30% | 0.0 | 70% | 80% | 86% | 90% |
| 30% | 0.2 | 65% | 77% | 83% | 88% |
| 30% | 0.4 | 55% | 74% | 80% | 84% |
| 50% | 0.0 | 100% | 100% | 100% | 100% |
| 50% | 0.2 | 99% | 100% | 100% | 100% |
| 50% | 0.4 | 97% | 100% | 100% | 100% |
| 70% | 0.0 | 100% | 100% | 100% | 100% |
| 70% | 0.2 | 100% | 100% | 100% | 100% |
| 70% | 0.4 | 100% | 100% | 100% | 100% |

**H4 power**: cogni (true-target accuracy as plain's) versus filehash whose true-target accuracy is 0, 5, 10 or 20 points lower. The 0-point row is the false-claim rate.

| rho | filehash lower by | 16 sessions | 24 sessions | 36 sessions | 48 sessions |
|---|---|---|---|---|---|
| 0.0 | 0 pts | 0% | 0% | 0% | 0% |
| 0.0 | 5 pts | 2% | 4% | 7% | 12% |
| 0.0 | 10 pts | 9% | 18% | 35% | 50% |
| 0.0 | 20 pts | 41% | 73% | 92% | 99% |
| 0.2 | 0 pts | 0% | 0% | 1% | 1% |
| 0.2 | 5 pts | 2% | 4% | 8% | 12% |
| 0.2 | 10 pts | 7% | 17% | 30% | 45% |
| 0.2 | 20 pts | 38% | 63% | 86% | 96% |
| 0.4 | 0 pts | 0% | 0% | 1% | 1% |
| 0.4 | 5 pts | 1% | 4% | 6% | 10% |
| 0.4 | 10 pts | 6% | 15% | 26% | 37% |
| 0.4 | 20 pts | 28% | 54% | 79% | 91% |

**Joint power** (H1 and H2 and H3 all met, the pre-registered success criterion), rho = 0.2, cogni true-target accuracy equal to plain's (0 points lost) or 5 points lower:

| Plain wrong -> cogni wrong | Drop | 16 sessions | 24 sessions | 36 sessions | 48 sessions |
|---|---|---|---|---|---|
| 30% -> 10% | 0 pts | 13% | 30% | 49% | 66% |
| 30% -> 10% | 5 pts | 5% | 9% | 15% | 22% |
| 30% -> 15% | 0 pts | 7% | 18% | 34% | 52% |
| 30% -> 15% | 5 pts | 3% | 6% | 11% | 19% |
| 30% -> 25% | 0 pts | 1% | 2% | 4% | 6% |
| 30% -> 25% | 5 pts | 0% | 1% | 2% | 3% |
| 50% -> 10% | 0 pts | 29% | 46% | 62% | 75% |
| 50% -> 10% | 5 pts | 9% | 14% | 17% | 24% |
| 50% -> 15% | 0 pts | 27% | 46% | 62% | 75% |
| 50% -> 15% | 5 pts | 9% | 14% | 17% | 24% |
| 50% -> 25% | 0 pts | 16% | 35% | 56% | 73% |
| 50% -> 25% | 5 pts | 6% | 12% | 16% | 24% |
| 70% -> 10% | 0 pts | 30% | 46% | 62% | 75% |
| 70% -> 10% | 5 pts | 10% | 14% | 17% | 24% |
| 70% -> 15% | 0 pts | 30% | 46% | 62% | 75% |
| 70% -> 15% | 5 pts | 10% | 14% | 17% | 24% |
| 70% -> 25% | 0 pts | 30% | 46% | 62% | 75% |
| 70% -> 25% | 5 pts | 10% | 14% | 17% | 24% |

**Calibration of the decision rule under no effect** (cogni equal to plain on stale-target questions; share of simulated studies that claim H1): rule = the pre-registered one, McNemar only = question-level test alone.

| Plain wrong rate | rho | 16 sessions: rule / McNemar | 24 sessions: rule / McNemar | 36 sessions: rule / McNemar | 48 sessions: rule / McNemar |
|---|---|---|---|---|---|
| 30% | 0.0 | 0.5% / 0.8% | 0.5% / 0.8% | 0.7% / 0.9% | 0.9% / 1.1% |
| 30% | 0.2 | 0.6% / 1.8% | 0.9% / 1.7% | 0.9% / 1.6% | 0.8% / 1.7% |
| 30% | 0.4 | 0.5% / 2.7% | 1.0% / 2.6% | 0.5% / 2.6% | 0.9% / 3.2% |
| 50% | 0.0 | 0.4% / 0.7% | 0.7% / 0.9% | 0.5% / 1.0% | 0.9% / 1.1% |
| 50% | 0.2 | 0.4% / 1.2% | 0.9% / 1.8% | 0.9% / 1.9% | 0.9% / 1.7% |
| 50% | 0.4 | 0.5% / 2.5% | 0.4% / 2.6% | 0.8% / 3.3% | 0.9% / 4.0% |
| 70% | 0.0 | 0.4% / 0.5% | 0.5% / 0.8% | 0.8% / 1.2% | 0.8% / 1.1% |
| 70% | 0.2 | 0.7% / 1.7% | 0.7% / 1.3% | 0.8% / 1.8% | 0.9% / 1.8% |
| 70% | 0.4 | 0.6% / 2.6% | 0.6% / 2.4% | 0.9% / 2.9% | 0.9% / 3.0% |

### 7.2 Sensitivity of the main numbers to the assumptions

One row per changed assumption (everything else as in the primary run), rho 0.2.
H1 columns are power; "Min. detectable lift" is the smallest lift in stale-target accuracy
(cogni minus plain) with 80% power when plain is wrong 50% of the time.

| Scenario (rho 0.2) | Sessions | H1 power, 50% -> 15% wrong | H1 power, 30% -> 15% wrong | Min. detectable lift (plain 50% wrong) | H2 power, no loss | H3 power, plain 30% wrong | Joint H1+H2+H3, 50% -> 15%, no loss |
|---|---|---|---|---|---|---|---|
| Primary (run-level share 1.0, shared difficulty 0.25, plain true 90%, oracle 95%) | 24 | 97% | 32% | 28 pts | 46% | 77% | 46% |
|  | 36 | 100% | 52% | 23 pts | 62% | 83% | 62% |
| Optimistic: within-session correlation is shared difficulty (run-level share 0) | 24 | 100% | 42% | 24 pts | 52% | 81% | 52% |
|  | 36 | 100% | 68% | 20 pts | 71% | 86% | 71% |
| No shared question difficulty across arms (0) | 24 | 95% | 27% | 30 pts | 42% | 75% | 41% |
|  | 36 | 100% | 48% | 24 pts | 58% | 82% | 57% |
| Plain true-target accuracy 80% (more room for harm, more noise) | 24 | 97% | 32% | 28 pts | 29% | 77% | 28% |
|  | 36 | 100% | 52% | 23 pts | 39% | 83% | 39% |
| Oracle accuracy 90% (instead of 95%) | 24 | 97% | 32% | 28 pts | 46% | 49% | 45% |
|  | 36 | 100% | 52% | 23 pts | 62% | 51% | 62% |
| 4 stale + 4 true questions per session | 24 | 99% | 41% | 26 pts | 53% | 78% | 53% |
|  | 36 | 100% | 65% | 21 pts | 72% | 86% | 72% |
| 3 stale + 6 true questions per session | 24 | 97% | 33% | 28 pts | 67% | 77% | 66% |
|  | 36 | 100% | 54% | 23 pts | 84% | 84% | 84% |

### 7.3 What the tables say

- **H1 at 24 sessions is under-powered at plausible effects.** With plain wrong half the
  time, 80% power needs a lift of about 28 points (rho 0.2); with plain right 70% of the
  time (30% wrong), about 23 points. A cogni wrong rate of 15% against plain's 30% (a
  15-point lift) is detected in 32% of studies at 24 sessions, 52% at 36, 69% at 48. When
  the lift is 35 points or more (plain 50% wrong, cogni 15% wrong) 24 sessions are enough
  (97%).
- **H2 is the bottleneck of the success criterion, not H1.** Non-inferiority within 10
  points is shown in only 46% of studies at 24 sessions, 62% at 36 and 75% at 48 even when
  cogni loses nothing on true-target questions (it falls to 10% to 24% if cogni really
  loses 5 points, and the false-claim rate at a true 10-point loss stays at 3% or less).
  The cause is the number of true-target questions (72 per arm at 24 sessions), not the
  rule. The joint power of H1 and H2 and H3 therefore tops out at the H2 power: 46%, 62%,
  75% at 24, 36, 48 sessions in the best case, and less where H1 is also marginal.
- **H3 is safe unless plain is already good.** When plain is wrong 50% of the time or
  more, oracle (95%) passes in about 100% of studies. When plain is wrong only 30% of the
  time the oracle lift is about 25 points against the required 20, and H3 passes in 65%,
  77%, 83% and 88% of studies at 16, 24, 36, 48 sessions; with an oracle at 90% it
  passes in about half. The calibration rule (`none` between 15% and 60%) makes a plain
  accuracy of 70% on stale-target questions unlikely but not impossible.
- **H4 can only see big differences.** If `filehash` loses 10 points on true-target
  questions relative to cogni, H4 is shown in 17% (24 sessions), 30% (36) and 45% (48) of
  studies; for 20 points, 63%, 86% and 96%. If `filehash` flags almost every note (the
  dry-run finding), a difference of 20 points or more is the only realistic way to see
  something.
- **Per family.** About 90% of stale facts are `params`; no per-family test of the other
  two has power. Family results are descriptive.
- **Heterogeneity and dependence.** Sessions from one repository are correlated beyond
  what rho captures; the leave-one-repository-out table is reported, and with 8 to 12
  repositories only a gross dependence on one repository would show.

## 8. Cost in runs

One run = one agent session with up to T tool calls (T from 2 to 8, section 12) and six
answers.

| Stage | What | Runs |
|---|---|---|
| Calibration | development repositories, `none` and `oracle` at T = 2, 3, 4, 6, 8, plus the closed-book control | `<<to be filled at registration: depends on the number of sessions the census allows>>` |
| Pilot | 6 sessions on 3 other repositories x (`none`, `plain`, `cogni`, `oracle`) | 24 |
| Main, 24 sessions | 24 x 6 arms; 144 runs, 864 questions (432 stale-target) | 144 |
| Main, 36 sessions | 36 x 6; 1,296 questions (648 stale-target) | 216 |
| Main, 48 sessions | 48 x 6; 1,728 questions (864 stale-target) | 288 |
| Allowance | repeats for harness failures (stop if more than 2%), rate-limit restarts | at most a few percent |
| **Total** | calibration + pilot + main | **200 (24 sessions), 272 (36), 344 (48)** |

Tokens are **not measured**. The first pilot used about 77k to 106k tokens per run of 12
answers with 4 to 11 tool calls ([RESULTS.md](../RESULTS.md)); a v3 run carries 16 notes
and up to T calls, so 60k to 200k per run is a plausible range, which would be 12M to 40M
tokens for 200 runs and 21M to 69M for 344 (arithmetic on an assumption). Calibration
measures the real figure before anything else is committed to. Dropping the `none` arm
from the main study would save a sixth of the runs and lose S4, S5 and the main-study
floor; it is not recommended.

## 9. Recommendation on the number of sessions

Power for H1 is under 80% at 24 sessions for any lift below about 23 to 29 points, and
the success criterion cannot be met more than 46% of the time at 24 sessions even if
Cogni helps a lot and harms nothing. **Recommended: 36 sessions (216 main runs, 272 in
all)** as the smallest size where H1 reaches 80% power for a lift of about 19 to 24
points and joint power is 62% in the best case; **48 sessions (288 main runs)** if the
budget allows (80% power for 17 to 20 points, joint power 75%). `choose_repos.py` takes
`--main-repos 12 --sessions-per-main-repo 3` (36 sessions, 4 reserve repositories) or
`--main-repos 12 --sessions-per-main-repo 4` (48 sessions).

If only 24 sessions are affordable, the study can still show a large effect (35 points or
more) and can still fail H3; but the most likely outcome for a moderate effect is
"inconclusive", and the report will say that in those words. A cheaper way to raise H2
power than more sessions is more true-target questions per session (3 stale + 6 true gives
H2 power of 67% at 24 sessions and 84% at 36 sessions, 4 + 4 gives 53% and 72%, at the cost
of longer runs and a recalibrated T). The generator in this folder builds 3 + 3; changing
it is not part of this work and not assumed anywhere in the pre-registration.

There is no sequential or interim design: peeking and stopping is ruled out in the
pre-registration, so the size must be chosen up front.

## 10. Threats to validity

- **Tool restrictions are instructed, not enforced.** Agents may use tools outside Read,
  Grep and Glob (the agents here have Read only), and `over_budget` only sees the reported count of calls. The run folders
  sit under one study root; an agent that ignores its instructions could list other
  runs' folders and prompts (`README.md`). Mitigations: instructions, reported counts, the
  over-budget rate by arm, transcripts where kept. An arm that cheats more (for example
  `plain`, which has the most reason to verify) shrinks the measured benefit.
- **Same author.** The people who built Cogni built the study, the arms and the
  prompts. Defences: pre-registration before any run, answer-key-only selection of facts
  (never Cogni's verdict), hashed keys, mechanical grading, all results published,
  an `oracle` arm and a `filehash` arm that can embarrass Cogni.
- **One model family**, one pinned name, one run per (session, arm). Other agents
  may trust or verify differently; a stronger model verifies more cheaply under the same
  budget, which would shrink any effect.
- **Mature open-source Python only** (django, pandas, mlflow...). Small, young or
  private code bases, other languages, and code with a different history are not tested.
- **The budget is shared across the six questions and chosen by us.** An agent can spend
  the budget on the first questions; that is a real effect of the design, and the choice
  of T decides how costly checking is. Real agents often have far more room, in which
  case this study says little about them.
- **Possible answer leakage through familiarity with public repositories.** A model may
  remember a library's signatures or defaults. This happened in the first calibration
  (section 12). The date filter removes it for stale targets only if the model's knowledge
  really ends before the cutoff; the closed-book control tests that on the calibration
  sessions (and on the main sessions, `<<to be filled at registration>>`). True-target answers may still be
  memorised.
- **Real-world agents differ.** Notes here are generated from history by a process and
  have exact citations; real notes are vaguer, are written by agents in the middle of
  work, and are stale far less often than the 50% of target questions forced here. The
  study estimates the effect per stale note under a fixed budget, not on a workload.
- **Family mix.** About 90% of stale facts are `params`. The result is a result about
  parameter-name facts; defaults and constants are almost untested.
- **Facts that are gone are not asked** (renamed, moved or deleted subjects are dropped
  and counted), which removes the easiest case for an "outdated, the code is gone" label.
- **`filehash` may be a blanket warning** (every cited file differs on the development
  repositories), so H4 and secondary test S3 compare against "everything is suspect",
  which is also close to `verify`.
- **No length-matched control.** The `cogni` arm shows each note with code then and now,
  so it is longer than the `plain` arm. A difference cannot be attributed to the checking
  rather than to the extra text.
- **The oracle gives away the answer** for stale notes. It tests that the harness can see
  a large effect, not that Cogni can deliver one.
- **Dependence between sessions.** Sessions from one repository share structure and
  distractors; the session-level test treats sessions as independent. Leave-one-repository-out
  results are reported.
- **Small clusters.** 24 to 48 sessions: the bootstrap and t intervals are
  approximations and are checked only by simulation (the decision rule's false-claim
  rates are in the tables).
- **Dropped candidates.** Facts on which the two derivations disagree are dropped, which
  biases the set towards tidy code.
- **Assumed effects.** The power analysis assumes effect sizes nobody has measured.

## 11. What is not done

- No agent was run; T, the number of sessions, models and seeds are not chosen here.
- The study repositories are drawn by `choose_repos.py` once the seed is chosen and recorded in the pre-registration;
  nothing has been drawn.
- The power simulation is a model, not a measurement; its checks against the analysis code
  are the tests and the calibration tables (false-claim rates under no effect).
- Tokens and cost per run are not measured.
- Nothing here claims Cogni helps agents. If the study is run and H3 fails, H1 and H2 are
  void; if H1 or H2 is not shown, the README says "not shown".

## 12. v3.1: changes after the first calibration

This section was written after the first calibration run on the development repositories.
It changes the design; sections 3, 4, 8 and 10 are updated where they conflict. Nothing
below reports a result of the arms under test (`plain`, `verify`, `filehash`, `cogni`);
none of them has been run.

**What failed.** The first calibration (arms `none` and `oracle`, development repositories
only) did not pass its rule. The `none` arm, which gets no notes and only the Read tool,
answered 92% of the questions correctly at T=6 and 90% at T=2, far above the 60% ceiling of
the rule, and the agents reported that they answered from memory: the development
repositories (click, jinja) are famous, and the model remembers their signatures and
defaults. With that much knowledge in the model, no budget separates agents that have a
note from agents that do not, and the study could not show a benefit or a harm. The rule
in section 4 did what it was for: it stopped the study before the main runs. The record of
that calibration is `<<to be filled at registration: location or commit of the calibration record>>`.

**Changes (fixed before any further run).**

1. **Stale targets must have changed after the model's knowledge.** A new option of
   `make_sessions.py generate` and `census`, `--changed-after DATE`, is used with
   `DATE = 2026-07-01`. Every stale-target fact must have first taken its current value
   (its value at B) in a first-parent commit between A and B whose committer date is on or
   after DATE (UTC, start of the day). The commit is found by following the fact back from
   B to its last transition (`transitions.py`); a fact that changed back and forth is
   judged by its last change, a fact whose file path cannot be followed back to A is
   dropped and counted, and `changed_commit` and `changed_date` are recorded for every
   stale note in `tasks.private.json` and re-checked by `make_sessions.py check`. The
   rationale: the cutoff is after the agent model's stated knowledge cutoff
   (`<<to be filled at registration: the model's stated cutoff and where it is stated>>`), so the model cannot know
   the value at B; closed book it can at best know the old value, which is wrong. The
   committer date on the main line is when a change reached the main branch (for a merge
   commit, when it was merged); a change developed earlier on a branch and merged after
   DATE counts as after DATE. Consequences: B must be well after DATE (the repositories'
   pinned new commits must be dated after it), and only the changes of the months between
   DATE and B are eligible, which cuts the number of stale candidates sharply and may make
   a gap of 150 or 400 reach back much further than the window that matters. The census
   (`make_sessions.py census --changed-after 2026-07-01 --gap 150 400 800`) must show enough
   surviving stale targets before repositories are drawn: `<<to be filled at registration: census table and the
   decision on repositories, gaps and number of sessions>>`.
2. **True-target facts are not filtered and may be memorised.** The model may know the
   current value of a true-target fact, because it has not changed for years. Those
   questions only support H2 (`cogni` not worse than `plain` on true-target questions) and
   H4. A memorised true value makes both arms more accurate on those questions, so a
   ceiling effect will make non-inferiority easier to show than it would be for notes the
   model does not know; H2 is read with that in mind and `none` and closed-book accuracy on
   true-target questions are reported next to it.
3. **Closed-book control.** The arm `none` at budget 0: no tools, the agent answers from
   memory only (the prompt says so and names no folder; the questions name the files).
   `render_arms.py --budget 0` renders it, `make_run_dirs.py` makes a prompt-only run
   folder, and `analyze.py` reports it as the arm `closed`. Rule: accuracy of the
   closed-book control on **stale-target** questions must be at most 0.35. If it is higher
   the stale values are in the model's memory and **the design is void**: no T is chosen
   (`calibrate.py` exits 3 and prints why) and, if it happens in the main study,
   `analyze.py` marks the whole analysis VOID like a failed positive control. The value
   0.35 is a judgement fixed before the data, not derived. The control is run on the
   calibration sessions and on `<<to be filled at registration: every main session or a stated subset>>`.
4. **Wider budget grid.** The grid for T is now (2, 3, 4, 6, 8); it was (6, 8, 10, 12).
   It was widened after the first calibration, because `none` already answered about 90%
   at T=2, the smallest budget tried, and larger budgets could only do worse. The rule
   for choosing T is otherwise unchanged (smallest T with `none` accuracy in [0.15, 0.60]
   and `oracle` at least 0.90). A small T is consistent with the aim of the design: a
   budget too small to verify 16 notes.
5. **Read-only tool set.** The agents in this study have only the Read tool (no Grep, no
   Glob, no shell), as the prompt says. Earlier text that lists Grep and Glob is out of
   date.

**Calibration must be repeated** on fresh development sessions generated with the new
options. Only click and requests have a new commit dated after DATE; jinja's last commit
is older than DATE and cannot be used with the filter. How many sessions that gives is
`<<to be filled at registration: census result>>`; if it is too few for the calibration to mean anything, that is
reported and no T is chosen from it.

**Not changed:** hypotheses, tests, arms, power analysis (written for the earlier design;
fewer stale candidates and different questions mean it is an assumption, not a result) and
the pilot rule.
