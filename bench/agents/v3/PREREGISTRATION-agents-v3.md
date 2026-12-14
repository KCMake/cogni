# Pre-registration: agent study v3 (the "briefing study")

**Status: DRAFT until every `<<to be filled at registration>>` field is filled and this file is pushed. It must
be pushed (and its commit id recorded in the first line of the study report) BEFORE any
agent run: calibration, pilot or main.** Nothing in this file was decided after seeing
any output of the arms under test (`plain`, `verify`, `filehash`, `cogni`), and none
exists. The first calibration (arms `none` and `oracle`) did fail, and section 10 (v3.1)
records the design changes made after it. Design rationale, power analysis and threats
are in [PLAN-v3.md](PLAN-v3.md). Anything not listed here is exploratory and will be
labelled so.

## 0. Fields filled before the first run

| Field | Value |
|---|---|
| Registration commit (this file) | `<<to be filled at registration: commit id after push>>` |
| Agent model, exact name or snapshot | `<<to be filled at registration: model name>>` (one name for every run; recorded in every result file) |
| Temperature and other sampling settings | `<<to be filled at registration: e.g. provider default or 0>>` |
| Tool definitions and prompt templates | files under `bench/agents/v3/`, sha256 of each arm's prompt template: `<<to be filled at registration>>` |
| Task generator commit id | `<<to be filled at registration>>` |
| Analysis code commit id (frozen: `analyze.py`, `simulate_power.py`, `choose_repos.py`) | `<<to be filled at registration>>` |
| `SEED_REPOS` (integer, for `choose_repos.py`) | `<<to be filled at registration>>` |
| `SEED_TASKS` (integer, task generator) | `<<to be filled at registration>>` |
| `SEED_RUN_ORDER` (integer, run order and wave assignment) | `<<to be filled at registration>>` |
| `SEED_BOOT` (integer, `analyze.py --seed`) | `<<to be filled at registration>>` |
| `N_MAIN_SESSIONS` (see PLAN-v3.md section 9 for the recommendation) | `<<to be filled at registration: 24, 36 or 48>>` |
| Gap values G (first-parent commits between old and new commit) | 150 and 400, half of the sessions each; revisit after the census of section 10: `<<to be filled at registration: gaps used>>` |
| Cutoff date for stale targets (`--changed-after`) | 2026-07-01 |
| Closed-book control (arm `none`, budget 0): limit on stale-target accuracy | 0.35 (void above it) |
| Salt for the hashed answer keys | kept by the person running the study and not published until the study is over; its sha256 is `<<to be filled at registration>>` |
| `tasks.private.json` sha256, after generation and before any run | `<<to be filled at registration>>` |

The public draw of repositories is the output of

```
python bench/agents/v3/choose_repos.py --seed <SEED_REPOS> --main-repos <R> \
    --sessions-per-main-repo <K> --out repo-draw.json
```

on the table of qualifying Python repositories in `bench/agents/STAGE0-RESULTS.md`
(rows whose last column is `yes`, 19 repositories, each with its pinned new commit).
`repo-draw.json` (with the sha256 of the table it read) is committed together with this
file. Drawn repositories, in order:

| Role | Repository (pinned new commit, 12 characters) |
|---|---|
| Main | `<<to be filled at registration, from repo-draw.json: R repositories>>` |
| Pilot (never used in the main study) | `<<to be filled at registration: 3 repositories>>` |
| Reserve, used strictly in this order | `<<to be filled at registration: the rest>>` |

A drawn repository is replaced by the next reserve repository only if the task generator
cannot build its sessions under the rules below; every replacement and its reason are
listed in the report. No repository is added, dropped or swapped for any other reason,
in particular not after any agent result is known. Calibration uses only the development
repositories click, requests and jinja. No repository from an earlier benchmark set
(`bench/PREREGISTRATION-*.md`, `docs/BENCHMARK.md`) is used.

## 1. Question

Does an automatic check of stored code notes (Cogni) help an agent that holds many notes
and a small tool budget, and does it do so without making the agent worse on notes that
are still true? Section 2 of PLAN-v3.md says why earlier studies could not answer this.

## 2. Design (fixed)

- **Unit.** One session = one run of one arm. A session has a repository R at its pinned
  new commit B, an old commit A = B minus G first-parent commits, 16 notes written at A
  (each one fact, with the cited lines), and 6 questions about B, each about one note:
  3 stale-target (the answer changed between A and B) and 3 true-target (unchanged). The
  other 10 notes are distractors. Gold answers are derived twice (syntax tree and text of
  git at B); disagreements are dropped and counted; gold answers are stored only as
  salted sha256 of the normalised answer.
- **Agent.** Repository at B exported without git history; read-only tool (Read only;
  the agents in this study have no Grep or Glob); at most T tool calls for all 6 questions together; the final lines are
  `ANSWER 1: ...` to `ANSWER 6: ...`. The prompt differs between arms only in the notes
  block.
- **Families.** `default` (default value of one parameter), `constant` (value of a
  module-level constant), `params` (set of parameter names of a function). On the
  development repositories about 90% of the stale facts were `params`; the study's
  stale-target result is therefore mostly a result about `params` facts and is not
  reported as general.
- **Arms** (same sessions and questions in each arm): `none` (no notes), `plain` (the 16
  notes as written, with cited lines), `verify` (plain plus the instruction to verify
  notes before relying on them), `filehash` (each note flagged CHANGED if its cited file
  differs between A and B, else UNCHANGED; on repositories with much history almost every
  cited file differs, so this arm may flag nearly every note), `cogni` (the real
  `cogni check` output at B), `oracle` (perfect label and the correct current value for stale notes).
- **Sessions.** `N_MAIN_SESSIONS` main sessions, every arm on every session
  (6 x `N_MAIN_SESSIONS` runs). Pilot: 6 sessions on 3 other repositories, arms `none`,
  `plain`, `cogni`, `oracle` (24 runs). Calibration: development repositories only.
- **Budget rule (calibration).** T is the smallest value in {2, 3, 4, 6, 8} (widened
  after the first calibration, section 10) for which, on the development-repository
  calibration sessions (arms `none`, `oracle` and the closed-book control only, no
  `plain`, `verify`, `filehash` or `cogni` run is made or looked at), the `none` accuracy
  over all questions is in [0.15, 0.60] and the `oracle` accuracy is at least 0.90, and
  the closed-book accuracy on stale-target questions is at most 0.35. If no T qualifies, the study stops; the tasks or tools are fixed and
  calibration is repeated on fresh development sessions; the main study does not start.
  The chosen T is committed as a dated addendum to this file before the pilot.
- **Randomisation.** Repositories and gaps: `choose_repos.py` with `SEED_REPOS`. Notes,
  distractors, question order and note order inside each prompt: task generator with
  `SEED_TASKS`. Run order: runs are sorted by sha256 of `SEED_RUN_ORDER:session:arm`,
  all arms of a session are in the same wave (waves of at most 6 concurrent agents), and
  no run identifier or prompt carries the arm name. The agent is never told which arm it
  is in.
- **Pilot rule.** The pilot checks the harness only. The main study starts if, over the
  pilot runs, at least 95% of answer lines parse, at most 5% of runs need a harness
  re-run, at most 20% of runs in any arm are over budget, and `oracle` stale-target
  accuracy is at least 0.80. The difference between `plain` and `cogni` in the pilot is
  not used for any decision. Pilot rows are published and are not part of the main
  analysis. If the pilot forces a change to the prompt, tools or tasks, the change and
  the reason are committed as a dated addendum before the main study, and the pilot
  repositories stay out of the main study.

## 3. Grading (mechanical, no judge, no model)

The text of the answer line is normalised and compared with the stored salted hash. A
missing answer line, an answer that does not fit the stated answer format, or more than
one answer for a question is **wrong** (`correct = false`). `ANSWER n: UNSURE` is
recorded as `unsure = true` and `correct = false`. The grader writes one row per
(session, question, arm) with the fields `session_id, qid, arm, correct, unsure,
stale_target, family, tool_calls, tokens, over_budget`. `over_budget` is true if the run's reported tool-call count exceeds T (as written by
`grade.py`). A run whose tool count is missing is not excluded and is reported
(`tool_calls = null`). Use of a tool outside Read, Grep and Glob cannot be detected from
the hand-back and is not part of `over_budget`; it is a stated threat (PLAN-v3.md
section 10), audited only by the reported counts and, where the harness keeps them, the
transcripts.

## 4. Hypotheses, outcomes and exact tests

All analyses are paired on (session, question) between two arms. `analyze.py` at the
frozen commit, run as

```
python bench/agents/v3/analyze.py graded.jsonl --seed <SEED_BOOT> --boot 10000 \
    --expected-sessions <N_MAIN_SESSIONS> --tasks tasks.private.json \
    --out REPORT.md --json REPORT.json
```

produces every number below. *Decision p-value* = the larger of (a) the two-sided exact
McNemar test on the discordant questions and (b) the two-sided exact session-level
sign-flip permutation test on the per-session difference in the number of correct
answers. Both are used because the questions of one session share one tool budget and
are correlated; a result counts only if both reject. Intervals are 95% intervals for the
difference in accuracy (cogni minus the other arm): session-clustered percentile
bootstrap (10,000 resamples of whole sessions, seed `SEED_BOOT`), cluster-robust t, and
Newcombe's paired Wilson interval.

| | Hypothesis | Outcome | Test and alpha |
|---|---|---|---|
| **H1 (primary)** | `cogni` has higher accuracy than `plain` | accuracy on stale-target questions | decision p < 0.025 (two-sided) with a positive difference |
| **H2 (harm)** | `cogni` is not worse than `plain` by more than 10 points | accuracy on true-target questions | non-inferiority: the lowest of the three 95% lower limits is above -10 points (one-sided alpha 0.025) |
| **H3 (positive control)** | `oracle` beats `plain` by at least 20 points | accuracy on stale-target questions | difference >= 20 points and decision p < 0.025. If it fails, the study is VOID: no claim about Cogni is made, whatever H1 and H2 show |
| **H4** | `cogni` has higher accuracy than `filehash` | accuracy on true-target questions (false flags make agents discard true notes) | decision p < 0.025 (two-sided) with a positive difference |

H4 caveat, registered now: the share of true-target notes that the `filehash` arm labels
CHANGED is computed from the rendered prompts and reported before any run. If it is
close to 100% the arm is close to a blanket warning, H4 then measures whether a blanket
CHANGED label makes agents discard true notes, and the report says so. H4 is analysed as
registered either way.

Success criterion for "benefit shown": H1 shown, H2 non-inferiority shown and H3 passed.
Anything else is reported as "not shown" (or "void"), without spin. The primary analysis
is intention to treat (every run, over-budget runs included).

**Secondary tests (Holm adjustment over these six, family-wise alpha 0.05, decision
p-values):** S1 cogni vs verify on stale-target; S2 cogni vs verify on true-target; S3
cogni vs filehash on stale-target; S4 plain vs none on stale-target; S5 plain vs none on
true-target; S6 oracle vs cogni on stale-target.

**Descriptive and exploratory (no inference claims):** per-arm accuracy overall, by
target type and by family; UNSURE rate; mean tool calls and tokens with session-bootstrap
intervals; over-budget rate; per-protocol analysis (sessions in which either arm of the
comparison was over budget are dropped); leave-one-repository-out estimates; cogni vs
plain by family.

**Verdict wording** is fixed by `analyze.py`: SHOWN; NOT SHOWN (NO LARGE BENEFIT: upper
limit below 10 points); NOT SHOWN (INCONCLUSIVE: the interval contains both no effect and
a benefit of 10 points or more); OPPOSITE DIRECTION; for H2 NON-INFERIORITY SHOWN,
INFERIOR, or NOT SHOWN (INCONCLUSIVE); for H3 PASSED or FAILED (VOID). A positive point
estimate that does not meet the rule is reported as not shown, never as a trend. If the
per-protocol result disagrees with the intention-to-treat verdict, the report says so in
the verdict section.

## 5. Exclusion rules

1. **Over-budget runs** are kept in the primary analysis (graded as returned) and
   removed in the per-protocol analysis. The over-budget rate per arm is reported. If
   more than 20% of runs in any arm are over budget, the report states that the budget
   was not effectively enforced and that the result is about the instruction, not the
   budget.
2. **Malformed or missing answers** count as wrong; they are never excluded or re-asked.
3. **Tool or harness failure outside the agent's control** (API error other than a rate
   limit, crashed sub-agent, tool exception not caused by the agent's request): the run is
   repeated once with the same prompt and tools; a second failure counts as a run with all
   answers wrong (`correct = false`), kept in intention to treat. If more than 2% of runs
   need a repeat, the study stops, the harness is fixed, and the main study restarts with
   fresh runs; the stopped runs are published.
4. **Dropped questions.** Candidate facts on which the two derivations of the gold answer
   disagree are dropped before any run; the count per repository is reported. After the
   task file is hashed, no task is added, removed or redrawn. A task found ambiguous by
   the 20-task hand audit is removed before any run and listed.
5. No run, session, arm or repository is excluded after outcomes are known. Missing
   sessions or arms (for example when funds run out) are handled by the rule in section 6.

## 6. Stopping rules and monitoring

- **Rate limits and overload (429, 529 and similar):** pause all runs, wait, and resume
  the unfinished runs from scratch with the same prompt. A run restarted for a rate limit
  is not counted as a failure in rule 5.3.
- **No peeking.** Nobody computes, reads or discusses accuracy by arm (or any contrast
  between arms) from main-study runs before all main runs are complete. Allowed during
  the study: counts of completed runs, parse rate, tool-failure rate, over-budget rate,
  and spend. No optional stopping, no early stop for success or futility, no interim test.
- **Funds or time run out:** stop. The analysis is run only on sessions with every arm
  complete and is labelled INCOMPLETE; claims are limited to what that sample supports.
  Because all arms of a session are in the same wave, an early stop does not favour an arm.
- **Fixed code:** `analyze.py` is frozen at the commit above. A bug found later is fixed
  in a new commit; the report gives the results of both versions and says why.

## 7. Reporting commitments

All of the following are published, whatever the result, in the repository and linked from
the report: this file and its commit id; `repo-draw.json`; the generator and analysis code
at the frozen commits; the task file without answers and the hash of the private file;
`graded.jsonl` (all raw graded rows, including pilot and calibration, each labelled);
every run's final answer text (the final `ANSWER` lines and the tool-call count) for all
arms; per-arm tables, discordant-pair tables, per-family tables, intention-to-treat and
per-protocol results; the number of re-runs, over-budget runs, dropped candidates and
repository replacements; a list of every deviation from this file with its reason. A null
result, an inconclusive result, a void result or a harm is stated in the first paragraph
of the report in the words of section 4. The README may say "benefit shown" only if the
success criterion in section 4 is met, and then only for this study's setting.

## 8. Stated expectations (not conditions)

Written before any run, for honesty. We expect `plain` to be right on stale-target
questions between 30% and 70% of the time, `cogni` to lift that by 10 to 40 points where
its labels are correct, a small loss on true-target questions from false alarms (0 to 5
points), and `oracle` near 95%. At 24 sessions the power analysis in PLAN-v3.md puts the
chance of meeting the full success criterion at 46% or less even when the effect is real,
because H2 is under-powered; that is why a larger N is recommended there. These numbers
are assumptions, not results.

## 9. Known limits (not repeated in full here)

Same author for Cogni and the study; tool restrictions are instructed, not enforced;
shared budget across the six questions; one model family; mature open-source Python only;
notes generated from real history by a process, not written by real agents; possible
answer leakage through the model's familiarity with public repositories (for stale targets
the date filter and the closed-book control address it, section 10; true-target answers may
be memorised); sessions from the same repository are not independent (leave-one-
repository-out reported). See PLAN-v3.md section 10.

## 10. v3.1: changes after the first calibration

Written after the first calibration run on the development repositories (arms `none` and
`oracle` only; no `plain`, `verify`, `filehash` or `cogni` run exists). Sections 0, 2 and
9 are updated to match. PLAN-v3.md section 12 has the reasoning.

- **What failed.** The first calibration did not pass the budget rule. The `none` arm
  answered 92% of the questions correctly at T=6 and 90% at T=2 (rule: at most 60%), and
  the agents reported answering from memory: the repositories are famous and the model
  remembers their code. Record: `<<to be filled at registration: location or commit of the calibration record>>`.
  The study did not go on.
- **Post-cutoff stale targets.** Sessions are generated with `--changed-after 2026-07-01`.
  Every stale-target fact must have first taken its value at B in a first-parent commit
  whose committer date is on or after 2026-07-01, found by following the fact back from B to
  its last transition (a fact that changed back and forth is judged by its last change; a
  fact whose file path cannot be followed is dropped and counted). `changed_commit` and
  `changed_date` are recorded for every stale note. Rationale: this date is after the agent
  model's stated knowledge cutoff (`<<to be filled at registration: stated cutoff and its source>>`), so the model
  cannot know the value at B. The new commit B of every repository must be dated after it.
  Census of stale targets that survive, per repository and gap:
  `<<to be filled at registration: census table>>`.
- **True-target facts are not filtered and may be memorised.** They support only the
  non-inferiority hypothesis H2 and H4. A memorised answer raises accuracy in every arm, so
  H2 is easier to show than for facts the model does not know; this is stated with the
  H2 result.
- **Closed-book control.** The arm `none` at budget 0 (no tools; the agent answers from
  memory; rendered by `render_arms.py --budget 0`, reported as the arm `closed`). Void
  rule: if its accuracy on stale-target questions is above 0.35, the stale values are in
  the model's memory and the design is VOID. In calibration, `calibrate.py` then chooses no
  T and exits with status 3; in the main study, `analyze.py` marks the whole analysis VOID
  like a failed H3. The closed-book control is run on the calibration sessions and on
  `<<to be filled at registration: every main session, or a stated subset>>`. The limit 0.35 is a judgement made
  before the data, not derived.
- **Budget grid.** T is chosen from (2, 3, 4, 6, 8), widened from (6, 8, 10, 12) after
  the first calibration because `none` was already at about 90% at T=2. The rule is
  otherwise as in section 2: the smallest T with `none` accuracy in [0.15, 0.60] and
  `oracle` accuracy at least 0.90, and now also the closed-book rule above.
- **Tools.** Read only (no Grep, no Glob, no shell), as the prompt says.
- **Calibration is repeated** on fresh development sessions made with the new options.
  Only click and requests have a new commit after the cutoff date. If they supply too
  few sessions to calibrate, that is reported and no T is chosen from them:
  `<<to be filled at registration: census result>>`.
- **Unchanged:** hypotheses, tests, arms, exclusion and stopping rules. The power analysis
  was written for the earlier design and is an assumption, not a result.
