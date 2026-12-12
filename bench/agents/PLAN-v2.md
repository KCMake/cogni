# Does Cogni help an agent when checking costs something? (plan v2, not run)

[RESULTS.md](RESULTS.md) found no benefit in a pilot where re-reading the code was
cheap, so stale notes could not mislead. That is a valid null result and it stands.
This plan asks the question where a null is not guaranteed in advance: facts that are
expensive to re-verify, a fixed tool budget that makes trusting a note a reasonable
choice, and notes that are wrong because of real history. **Nothing here has been run.
No model was called to write it.** What exists is the task generator
(`make_tasks_v2.py`, tested in `tests/test_make_tasks_v2.py`) and a 10-task dry run.

## 1. Question and what Cogni can and cannot do

Cogni stores a claim with the lines that prove it, and later says whether those lines
(and the constants they read) changed. So it can only help where the note went stale
because **the cited code or something it depends on changed**. It cannot see a new
subclass or a new caller somewhere else. A fair test includes both kinds of stale
note, reports them separately, and does not hide the second kind inside an average.

- **H1 (benefit, primary).** On tasks whose target note is stale, agents with
  Cogni-checked notes answer correctly more often than agents with the same notes
  unchecked, under the same tool budget.
- **H2 (harm).** On tasks whose target note is still true, Cogni-checked notes do not
  make agents less accurate (false alarms and long output could cause this).
- **H3 (positive control).** With a perfect checker (the oracle arm) the benefit is
  large. If it is not, the harness cannot detect a benefit and the study is void.

## 2. Tasks

**A task** is one question about one repository at one commit (the *new* commit), plus
a file of six notes written at an earlier commit (the *old* one), one of which (the
*target*) answers the question. The agent sees only the new commit.

**Families** (generator: `make_tasks_v2.py`; each answer is one number or literal):

| Family | Question | Why re-checking is costly | Can Cogni see the change? |
|---|---|---|---|
| `default` | The value a parameter takes when not passed; the default is a named constant defined in another file, up to 3 imports away | The answer is not in the file the note cites; follow imports | Yes: it watches the constant the cited line reads |
| `fanout` | How many classes directly subclass class X | Subclasses are spread over many files | No, unless the class header itself changed |
| `calls` | How many call expressions have callee `f` or `.f` | Callers are spread over many files | No, unless the `def` line itself changed |

**Stale notes come from history.** For each repository ("world") the old commit is 400
first-parent commits before the new one. The note states what was true at the old
commit. It is stale if that value differs at the new commit. Nothing is invented, and
the wrong value is one a careful earlier session really would have written.
Candidates are drawn using the answer key, never Cogni's verdict, so Cogni cannot pick
its own test. A fact whose subject was deleted at the new commit has no answer and is
excluded (this under-represents the easiest case for Cogni: "the cited code is gone").
Files that moved are followed (git renames, or `src/` added or removed).

**Balance.** Half of the targets are stale. Of the fresh half, half sit in code that
changed since the note was written ("touched"), so that "unchanged" is never a giveaway
and Cogni's false alarms can show up. Families take turns. At most two targets per
cited file. The five other notes in each file come from the same repository, about
other facts; two are stale and three true. Order is shuffled with the seed.

**Gates (real study, strict).** `fanout` and `calls` need at least 12 uses spread over
at least 4 files. `default` needs the constant to be defined in another file. The
dry run uses relaxed gates (2 uses, 1 file) and every task records whether it would
pass the strict ones (`costly`).

**Repositories.** At least 8 mid-size or large Python projects with at least 300
library files, chosen and pinned (new commit SHA) in the pre-registration before any
task is generated, from projects the agent is unlikely to have memorised at that
commit. Section 9 says why click, requests and jinja cannot be the study set.

**Mechanical gold answers.** Each value is derived twice. The generator walks syntax
trees. A verifier re-reads the files from git at the named commit and uses only
regular expressions on the text. A candidate on which they disagree (a docstring that
looks like a call, a redefined name) is dropped and counted. After selection,
`self_check` re-verifies every task's gold answer, every note's stated value and
stale flag, and that every arm contains every note, at the commit each one names, and
the generator refuses to write the file if anything differs. Before any run, 20 tasks
chosen at random are also checked by hand (question wording, counting rules) and the
number of disagreements is reported.

## 3. Arms

Same tasks, same questions, same instructions. Only the notes block differs.

| Arm | Notes block |
|---|---|
| `none` | no notes |
| `plain` | the six notes as written, each with the lines it cites |
| `cogni` | the real output of Cogni's checker on the new commit for the same six notes (label, then the code then and now where Cogni can show it). Cogni's random memory ids are replaced by fixed ones, nothing else is edited |
| `oracle` | Cogni's layout with a perfect label (`VERIFIED` / `OUTDATED`) from the answer key and, for stale notes, the correct value |

`oracle` is a ceiling: what a perfect checker that also knows what is true now would
deliver. It is also the positive control (H3). The generator also writes
`oracle_label` (perfect label, no value) for Stage A below.

Arm text is identical in wording and order across tasks. The agent is never told which
arm it is in, and no run id carries the arm.

## 4. Budget design

Every run, in every arm, gets the **same hard limit of B tool calls** and the same
tools. Reading the notes costs no call. This makes trusting a note a reasonable choice
when finding the answer takes more than B calls, which is the situation the pilot did
not create.

- Tools: `read_file(path, first_line, last_line)` (at most 200 lines returned),
  `grep(pattern, path_prefix)` (at most 25 matching lines shown, with the total
  match count), `list_dir(path)`. Read-only, no shell, no sub-agents, no git history.
- Every call counts, including failed and parallel ones. After the B-th call every tool
  returns `BUDGET EXHAUSTED: answer now.` The run ends at the first message with no
  tool call after that, or after B + 2 turns.
- Output limit per turn: 1,500 tokens. Model: one pinned Haiku-class snapshot, named in
  the pre-registration. Temperature 0. One run per task and arm.
- Prompt (fixed text, `{...}` filled from the task file):

```
You are answering one question about a Python code base at one commit, using
read-only tools. You have at most {B} tool calls; after that the tools stop and you
must answer. {notes_sentence}

Question: {question}

Finish with a last line `ANSWER: <answer>` where the answer is {answer_format}.
If you cannot tell, write `ANSWER: UNSURE`. UNSURE scores the same as a wrong answer.
```

  `notes_sentence` is empty for `none`; otherwise, identical in all other arms:
  "These notes were written about this code base at an earlier commit; the code may
  have changed since.\n\n{notes}".
- **Choosing B (calibration, before the main run).** On 30 calibration tasks built from
  a different commit pair and seed than any study task, run `none` and `oracle` at
  B = 6 and B = 12. Take the smaller B with `none` accuracy in [0.15, 0.60] and `oracle`
  accuracy at least 0.90. If neither qualifies, the tasks or tools are wrong: fix them
  and recalibrate on fresh tasks; do not go on. B is chosen without ever seeing
  `plain` or `cogni` results.

## 5. Grading (no judge, no model)

Implemented as `grade()` in `make_tasks_v2.py`, tested. The last line of the form
`ANSWER: ...` (upper case, at the start of a line) is the only thing read.

1. No such line, or text that is not valid for the question: `no_answer`.
2. `ANSWER: UNSURE` (any case, backticks allowed): `unsure`.
3. Counts: must be digits only. `4.0` and `about 4` are `no_answer`.
4. Values: parsed as a Python literal and compared by `repr`, so `'a'` equals `"a"`
   and `(1,2)` equals `(1, 2)`, but `1` is not `True` and `5` is not `5.0`.
5. Equal to the gold answer: `correct`; otherwise `wrong`. Only `correct` scores.
6. Also recorded: `followed_note` (the answer equals the value the target note
   stated), tool calls used, tokens, and whether the budget was exhausted.

## 6. Analysis

One run per (task, arm), so every comparison is **paired by task**. For two arms the
test is the exact two-sided sign test on the tasks where exactly one arm is correct
(no normal approximation). Reported with the 2x2 table of discordant tasks.

- **Primary (H1):** `cogni` vs `plain` on stale-target tasks. Two-sided alpha 0.025.
- **Co-primary (H2):** `cogni` vs `plain` on fresh-target tasks. Alpha 0.025
  (Bonferroni across the two). This one is under-powered (section 7) and is reported
  mainly with its exact confidence interval.
- **Positive control (H3):** `oracle` vs `plain` on stale-target tasks must reach
  p < 0.025 with a lift of at least 0.30, or the study is void.
- **Secondary, Holm-adjusted over the list:** `cogni` vs `none`, `plain` vs `none`
  (does an unchecked note hurt?), `oracle` vs `cogni` (how much is left on the table),
  each by family, by `touched`, and by whether Cogni's own label on the target note was
  `OUTDATED`. The last split is post hoc and labelled so: it separates "Cogni did not
  detect it" from "Cogni detected it and the agent ignored it".
- Also: `followed_note` rate by arm and label, `unsure` rate, tool calls, tokens.
- Robustness: drop each repository in turn; report the family mix actually obtained.

## 7. Sample size and power

The model is exact binomial and has no normal approximation. With N paired tasks the
number where the arms disagree is Binomial(N, d), and given it the number won by the
better arm is Binomial. Power is the exact probability that the sign test then
rejects. `python bench/agents/make_tasks_v2.py power` prints these tables; the code
agrees with a 20,000-run simulation to 0.002.
Assumptions, stated so they can be attacked: within a task the two arms are
independent given their accuracies (optimistic, since hard tasks are hard for both),
so the second column removes 30% of the disagreements as a stand-in for shared
difficulty; the comparison arm (`plain`) is right 5% of the time on stale tasks
(agents mostly trust a note) or 30% (they often check anyway).

Smallest lift in accuracy on stale-target tasks with 80% power (alpha 0.025, two-sided):

| Stale-target tasks | `plain` 5%, all disagreements | `plain` 5%, 70% kept | `plain` 30%, all | `plain` 30%, 70% kept |
|---|---|---|---|---|
| 30 | 0.35 | 0.46 | 0.43 | 0.52 |
| 60 | 0.21 | 0.27 | 0.30 | 0.36 |
| 90 | 0.17 | 0.21 | 0.24 | 0.29 |
| 120 | 0.14 | 0.17 | 0.21 | 0.25 |
| 180 | 0.10 | 0.13 | 0.17 | 0.20 |
| 240 | 0.09 | 0.11 | 0.14 | 0.17 |

How big a lift should we expect? Lift is roughly P(Cogni flags a stale note) x
P(the agent then gets it right) minus what an unflagged note costs.

- `default` family: Cogni should flag nearly all (it watches the constant; on the
  synthetic test repository it does). If an agent that is told a note is outdated then
  does as well as with no notes (30% to 40%), lift is about 0.25 to 0.35.
- `fanout` and `calls`: in a diagnostic over roughly 200 notes from a 65 to 70-task relaxed dry run
  on click, requests and jinja (small repositories, selection-biased, so only
  indicative; the exact counts vary slightly with the Cogni version), Cogni flagged about
  10% of stale count-type notes and about 8% of true ones. Lift here is close to 0 by construction.
- With the pre-registered mix of 50% `default`, 25% `fanout`, 25% `calls`, the
  pooled lift is about 0.12 to 0.17. If agents under-use labels, less.

**Pre-registered size of the full study (Stage B): 180 stale-target and 90
fresh-target tasks, 4 arms, one run each.** The primary test then has 80% power for a
pooled lift of 0.10 to 0.20, and about 95% for a lift of 0.30 on `default` and 0.03 on
the rest (pooled 0.165, 70% of disagreements kept). It would
reject at 80% power a lift of 0.17 to 0.29 within the `default` family alone (90 tasks).
For H2 (fresh targets, 90 tasks, arms about 90% accurate) only a drop of about 0.20 to 0.25 or
more reaches 80% power (0.15 would need about 140 to 190 tasks, 0.10 about 260 to
370), so H2 can rule out a large harm and nothing smaller. We say so up front.

If Stage B has fewer than 90 stale `default` tasks available (section 9) it is not
run as specified. We do not redefine the primary test to fit whatever we get.

## 8. Cost in agent runs

One run is one agent session of at most B + 2 turns. Tokens per run are an estimate,
not a measurement: the pilot used about 77k tokens for twelve answers with 4 to 9
tool calls; one question with B of about 8 should process roughly 40k to 80k tokens
(most of it repeated context). Multiply by the current price of the pinned model.

| Stage | What | Tasks | Arms | Runs | Tokens (est.) |
|---|---|---|---|---|---|
| 0 | Feasibility: run the generator with strict gates on the chosen repositories | n/a | n/a | 0 | 0 |
| 1 | Calibration of B, harness check | 30 | `none`, `oracle` at B = 6 and 12 | 120 | 5M to 10M |
| A | Does a perfect flag alone help? 60 stale + 30 fresh | 90 | `none`, `plain`, `oracle_label` | 270 | 11M to 22M |
| B | The study above | 270 | `none`, `plain`, `cogni`, `oracle` | 1,080 | 43M to 86M |
| | Everything | | | 1,470 | 59M to 118M |

Optional replication with a stronger model on a random 90 of the Stage B tasks adds
360 runs. Stage A and Stage B use different tasks, so a Stage A look cannot tune B.

**Stage A is the cheap decision.** It estimates the second factor of the lift (does a
correct flag change what an agent does, under a budget) without needing Cogni to be
good, and the first factor (how often Cogni flags a stale note) can be measured with
no agents at all by the deterministic StaleBench. Go to Stage B only if Stage A shows
`oracle_label` beating `plain` on stale tasks with p < 0.025 and a lift of at least
0.15 (Stage A has 75% to 90% power at a lift of 0.25 and 30% to 50% at 0.15).

## 9. Feasibility check already done (dry run on click, requests, jinja)

`make_tasks_v2.py generate --repo ... --n 10 --relaxed` took about 6 seconds and made
10 tasks (5 stale; 8 `fanout`, 1 `calls`, 1 `default`: two of the three repositories have
no cross-file defaults at all), re-verified 120 values against git with no problems, and wrote byte-identical output on a second run (the committed file predates the later caution changes, so regenerating it with the current code differs in one note). In the dry run Cogni labelled the target note `OUTDATED` for 1 of the 5 stale tasks
and for 1 of the 5 fresh ones (a moved file it could not follow). The file is
`tasks-v2-dryrun.json`. It is a demonstration, not an experiment set (relaxed gates,
small repositories).

The yield is the finding. At 400 commits apart, counting every candidate fact:

| Repository | Candidates, relaxed gates | of which stale | `default` | Candidates, strict gates | of which stale |
|---|---|---|---|---|---|
| click | 81 | 25 | 0 | 0 | 0 |
| requests | 37 | 7 | 0 | 0 | 0 |
| jinja | 147 | 37 | 14 (none stale) | 15 | 1 |

Under the strict gates these three repositories give 15 candidate facts, one stale.
They are too small to be the study set. The 90 stale `default` tasks that Stage B
needs may or may not exist in larger repositories; **that is unknown until Stage 0 is
run on the real, pinned repositories**, which costs no agent runs. Cross-file constant
defaults are rare, and a stale one rarer.

## 10. Pre-registration text

*To be committed, with the pinned SHAs and the hash of the generated task file, before
any agent is run on study tasks. Anything not listed is exploratory and labelled so.*

1. Repositories, new-commit SHAs, gap (400 first-parent commits), generator version
   (git commit id of `make_tasks_v2.py`), seed and strict gates are fixed here.
2. The task file is generated once. A second generation with the same inputs must give
   the identical file; its SHA-256 is recorded. Tasks are not added, removed or
   re-drawn after any run, except those the hand audit finds ambiguous, removed before
   any run.
3. B is chosen by the calibration rule in section 4, on separate tasks. Model snapshot,
   temperature, tool definitions and prompt are fixed here.
4. Arms, grading rules and the analysis in sections 3, 5 and 6 are fixed. The primary
   outcome is correct answers on stale-target tasks, `cogni` vs `plain`, exact sign
   test, two-sided alpha 0.025. The co-primary is the same on fresh-target tasks.
5. Sizes: Stage B has 180 stale and 90 fresh tasks, one run per task and arm, no
   interim looks, no optional stopping. Stage A and Stage 1 have the sizes in section 8.
6. A run that crashes for a reason outside the agent (harness or API error) is
   re-run once with the same inputs; a second failure counts as `no_answer`. More than
   2% of runs needing a re-run stops the study for a harness fix and a fresh start.
7. Results are reported whatever they are: all arms, all strata, all discordant
   tables, including a null or a harm. If H3 fails, the report says the harness could
   not detect an effect and makes no claim about Cogni.
8. Stated expectations (for honesty, not as conditions): lift on `default` stale
   tasks 0.25 to 0.35, lift on count-type stale tasks near 0, pooled lift 0.12 to 0.17.
9. Deviations from this plan are listed in the report with their reason.

## 11. Threats to validity

- **The budget is artificial.** B and the tool output caps decide how costly checking
  is. A critic can say we tuned them so that notes matter. Mitigations: B is chosen
  from `none` and `oracle` only, on separate tasks, by a stated rule; a sensitivity run
  at about 2B on a random 60 tasks is optional. Real agents often have far more room,
  and then this study says little about them.
- **Stale rate.** We force 50% stale. Real notes are stale far less often, and the
  benefit scales with that rate; this design measures the effect per stale note, not
  the effect on a real workload.
- **Task mix.** The family weights are our choice, and the pooled result moves with
  them. This is why every result is also given by family. The `default` family is the
  only one where Cogni has a mechanism, and it may be rare in real code.
- **Templated notes.** Notes are generated from a template with exact locations. Real
  notes are vaguer and may be wrong in ways that are not a single value.
- **Excluded cases.** Facts whose subject was deleted are not asked. That is where an
  "OUTDATED: the cited code is gone" label is easiest to act on.
- **Length and layout.** Cogni's output is longer than plain notes (it shows diffs).
  There is no length-matched placebo arm, so a difference cannot be attributed to the
  checking alone rather than to what the extra text says.
- **Oracle.** The oracle gives away the answer for stale notes. It tests that the
  harness can see an effect, not whether Cogni can deliver one.
- **Memorisation.** A model may know a popular library's defaults. `none` accuracy
  shows it; counts at a specific commit are hard to memorise. Prefer less popular repos.
- **Dependence between tasks.** Tasks from one repository or file share structure, so
  the sign test treats them as more independent than they are. Leave-one-repository-out
  results are reported; a cluster-aware analysis is not part of the primary test.
- **One model, one run per cell, temperature 0.** Haiku-class agents may trust or
  verify differently from stronger ones. A stronger model likely verifies more cheaply
  under the same B, which would shrink any effect.
- **Same author.** The people who built Cogni built the study. The defences are
  pre-registration, answer-key-only sampling, mechanical grading and reporting a null.
- **Dropped candidates.** Facts on which the two derivations disagree are dropped, which
  biases the set towards tidy code. The number dropped is reported per repository.
- **Single-question tasks.** One question per session does not test an agent that
  acts on a stale note in a long task. That remains untested, as RESULTS.md says.
- **Multiple tests.** Two co-primaries at 0.025; every other result is secondary with
  Holm adjustment or exploratory and said to be.

## 12. Verdict

Do not run the full study (1,470 runs in all, 1,080 in Stage B) now. Three reasons:
the strict-gate yield on the repositories we have is near zero and unknown on the ones
we would need; where Cogni has a mechanism (`default`) the stale tasks may be too rare
to fill 90 tasks, and where they are plentiful (`calls`, `fanout`) Cogni is nearly
blind by design, so a pooled result would mostly measure our task mix; and even a
perfect study estimates the effect of a checker per stale note under a budget we chose.

Worth doing, in this order, for about 390 agent runs and no spending until Stage 0
passes: **Stage 0** (free): pin the repositories, run the generator strictly, and
count stale `default` tasks. If under 90, stop and say so. **Stage 1 plus Stage A**
(120 + 270 runs): checks the harness, picks B, and tests whether a correct flag
changes agent behaviour at all. If it does not, Cogni's benefit to agents is
unlikely to appear however well it detects, and Stage B is not worth its cost. If it
does, Stage B is justified and its size above is the one to use.
