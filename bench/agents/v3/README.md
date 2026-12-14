# Briefing study (v3): tooling

Tooling for the agent study described in the campaign plan ("Study v3 spec"): does an agent
that is handed notes from an earlier session do better when Cogni has checked the notes?
**No model is run by anything in this folder.** Everything here is deterministic. The study
itself (pre-registration, calibration, pilot, main runs, analysis) is not part of it.

| Script | Does |
|---|---|
| `make_sessions.py` | builds sessions (16 notes at the old commit, 6 questions at the new one) from real history; also `census` (yield) and `check` (re-verify from git) |
| `render_arms.py` | writes the prompt of every arm for every session; the `cogni` arm is real Cogni output |
| `make_run_dirs.py` | one workspace per (session, arm): repo tree at the new commit without `.git`, the prompt, a private run map |
| `grade.py` | parses `ANSWER n:` lines, normalises, compares with the salted hash, writes `graded.jsonl` |
| `calibrate.py` | applies the rule that picks the tool-call budget T |
| `study_common.py`, `facts_v3.py` | normalisation rules and the two fact derivations |

Tests: `tests/test_agents_v3.py` (synthetic repository plus some standard-library files).

## End to end

```
V3=bench/agents/v3
# 1. sessions. G is the gap in first-parent commits; PATH@SHA pins the new commit.
python $V3/make_sessions.py generate --repo PATH@SHA [--repo ...] --seed 1 --gap 150 \
       --sessions-per-repo 3 --out OUT/G150 [--changed-after 2026-07-01]
python $V3/make_sessions.py check OUT/G150/tasks.private.json --repo PATH [--repo ...]
# (how many sessions each repository could give, before choosing: census)
python $V3/make_sessions.py census --repo PATH@SHA [...] --gap 150 400 800 [--changed-after 2026-07-01]

# 2. prompts, for one budget T (tool calls in total); repeat for other T
python $V3/render_arms.py --tasks OUT/G150/tasks.private.json \
       --oracle OUT/G150/oracle.private.json --out OUT/G150/prompts_T08 --budget 8
# the closed-book control (v3.1): arm none, no tools, budget 0
python $V3/render_arms.py --tasks OUT/G150/tasks.private.json \
       --oracle OUT/G150/oracle.private.json --out OUT/G150/prompts_T00 --budget 0

# 3. run folders (default root study; use another root for a dry run)
python $V3/make_run_dirs.py --tasks OUT/G150/tasks.private.json --prompts OUT/G150/prompts_T08 \
       --study-root study [--arms none oracle] [--sessions S001 S002] [--append]

# 4. (run agents: not done here) each run writes STUDY/results/<run_id>.json
# 5. grade, then calibrate
python $V3/grade.py --tasks OUT/G150/tasks.private.json \
       --map STUDY/private/run_map.json --results STUDY/results --out graded.jsonl
python $V3/calibrate.py graded.jsonl --out chosen_T.json     # exit 3 if no T qualifies
```

Development repositories (`click`, `requests`, `jinja`) must be run with `--dev-only`, and
`--dev-only` refuses any other repository: they can never be study repositories.
The dry run in this folder's report used `--study-root study/dev`.

## What a session is

One repository R at a pinned new commit B; the old commit A is B minus G first-parent
commits. Sixteen notes are written at A. Six questions are about B: 3 whose note is stale
(its answer changed from A to B) and 3 whose note is still true. The other 10 notes are
distractors (up to 4 stale, the rest true; fewer stale ones if the history has no more).
At most one note per function or constant, at most 3 notes and at most 2 targets per
file, targets disjoint across the sessions of one repository. Of the 3 true targets, 2 cite
a file that differs between A and B (so a file-hash tool gives a false alarm on them) and 1
does not, when the history allows; otherwise any true fact is taken.

**Facts come from real history. Nothing is invented.** The stale value in a note is a value
the code really had at A. Candidates are chosen with the answer key (value at A against
value at B), never with Cogni's verdict. The one thing asked of Cogni before selection is
whether it can store the note at A at all (secrets, size limits); a candidate it refuses is
skipped and counted (`meta.stats`), and that test cannot depend on B.

Families (all have one short canonical answer):

* `default`: the default value of one parameter of a function or method, a plain scalar
  literal (None, bool, int, float, or a short printable ASCII string).
* `constant`: the value of a module-level constant assigned exactly once, on one line, a
  plain scalar literal. Dunder names (`__version__`) are excluded.
* `params`: the set of parameter names of a function or method (`self`/`cls` left out,
  `*args`/`**kwargs` as `args`/`kwargs`), 1 to 10 names.

Functions are module-level functions or methods of module-level classes whose qualified
name is defined once in the file. A fact that has no canonical answer at B (the function
was renamed, removed, or its default is no longer a plain literal) is dropped and counted
(`lost_at_new`): that under-represents "the cited code is gone". Files that moved are
followed (git renames, or `src/` added or removed).

**Two derivations.** `facts_v3.derive_tree` walks syntax trees. `facts_v3.derive_text`
re-reads the file text from git with a small quote- and bracket-aware scanner and regular
expressions (it takes only the starting line of a `def` from the tree). A fact enters the pool
only if both give the same canonical answer at A and at B; disagreements are dropped and
counted (`tree and text derivations disagree`). `make_sessions.py check` re-derives every
note's old value, stale flag and gold hash from git with the text reader alone.

## Files and formats

`tasks.private.json` is exactly the format of the plan (`version`, `seed`, `sessions` with
`notes` and `questions`), plus extra keys (all additions): top-level `meta` (gap, shape,
repos with paths and shas, per-repository drop counts, `dev_only`, `relaxed`); per session
`target_family_counts`; per note `file_changed`, `role`, `value_old`, `subject`; per question
`salt`. The gold answer is stored **only** as `sha256(salt + ":" + normalised answer)`; the
salt is `sha256("cogni-v3-salt:<seed>:<qid>")[:16]`.

`oracle.private.json`: `{"version":3,"now":{session: {note_id: current value}}}` for the
stale notes only. Only the oracle arm reads it; keep it away from the run agents.

`render_arms.py` also writes `cogni_status.private.json` (Cogni's status for every note,
for the "Cogni labelled the target OUTDATED" split) and `render.json` (the budget).

`graded.jsonl` rows: the plan's fields (`session_id, qid, arm, correct, unsure,
stale_target, family, tool_calls, tokens, over_budget`) plus `run_id`, `verdict`
(`correct`/`wrong`/`unsure`/`no_answer`), `budget`.

## The arms (fixed text, in `render_arms.py`)

Same sessions, same questions. The prompt is the same text for every session and arm; only
the notes block differs, and the budget number. A prompt names no arm, and a run id is 12
random hex digits. The notes use one layout in every arm: `[N07] <label>`, the note
indented, `  evidence: file:lines` (lines as of A).

| Arm | Notes block |
|---|---|
| `none` | no notes section |
| `plain` | the 16 notes, no label |
| `verify` | `plain`, plus the sentence "Verify a note against the code before you rely on it." |
| `filehash` | label `CHANGED` if the cited file's content differs between A and B (same path; a file that is gone counts as changed), else `UNCHANGED`; what a file-hash tool can say |
| `cogni` | the real Cogni output (below) |
| `oracle` | Cogni's labels, perfect, from the answer key; a stale note also gets "the correct value in this snapshot is: ..." |

The `cogni` arm: the notes are stored at A with the real `cogni add` command (run
in-process, with the working directory at the checkout of A and the same citation the other
arms show), checked at B, and each note is shown as `cogni recall` shows it
(`render.checked`, which includes the code then and now for outdated notes). Cogni's random
ids are replaced by the fixed note ids; nothing else is edited. The real `cogni check` is
also run and must report the same number of outdated notes. Note this is the per-note
rendering of every note, not the `cogni check` text (which prints only the outdated ones).

One placeholder is left in each prompt file, `<<REPO_ROOT>>`; `make_run_dirs.py` replaces it
with the absolute path of that run's repo folder. So the files under `arms/` are complete
except for that path.

`render_arms.py` audits every prompt before writing it: no arm names, hashes, salts or
"stale" in the fixed text; no oracle value outside the oracle arm; labels only in the arms
that have them; every note present in every notes arm; `plain` and `verify` differ by one
sentence. The `cogni` notes block is real code and is not scanned for words.

## How answers are read and normalised (`study_common.py`, unit-tested)

Only `ANSWER n: ...` lines are read (upper-case, at the start of a line; `>`, `*`, `-`
before it allowed; the last line for a number wins). `UNSURE` is not correct. No line, or
text that is not a valid answer: `no_answer`. Scalars: whitespace, backticks and one
trailing full stop dropped; read as a Python literal when it is one, so quotes do not
matter (`'utf-8'`, `"utf-8"`, `utf-8`); `none`/`true`/`false` in any case; numbers by
value (`1_000`, `0x3E8`, `1e3`, `1000.0` all `1000`); `True` is not `1`; a quoted number
equals the number; tuples, lists, `timeout=30` and sentences are invalid. Names: a set,
so order and repeats do not matter; brackets, quotes, backticks and leading stars dropped;
`self`, `cls`, `*`, `/` ignored; any token that is not an identifier (`a: int`, `b=5`) makes
the answer invalid. Facts whose answer would depend on quoting (an empty string, a string `'1.0'`, `'true'`,
`'null'`, anything with a quote or backslash) are not used.

## Calibration rule (`calibrate.py`)

T is the smallest of 2, 3, 4, 6, 8 (widened after the first calibration, see PLAN-v3.md
section 12) with `none` accuracy in [0.15, 0.60] and `oracle` accuracy at least 0.90, all
questions pooled, and only if the closed-book control (arm `none` at budget 0) answers at most
0.35 of the stale-target questions correctly: above that the stale values are in the model's
memory and the design is void. `plain` and `cogni` rows are ignored. Exit status 3 and
`T: null` if none qualifies or the control fails or is missing: then fix the tasks or tools and
recalibrate on fresh sessions.

## Post-cutoff stale targets (v3.1)

`--changed-after DATE` makes every stale target a fact whose current value first took effect,
on the first-parent history between A and B, in a commit with committer date on or after DATE
(`transitions.py` follows the fact back to its last transition; facts whose file path cannot
be followed are dropped and counted). `changed_commit` and `changed_date` are recorded for
every stale note. `census` with the option reports how many stale candidates survive and how
many full sessions can be formed per repository and gap.

## Disk

`make_run_dirs.py` exports the tree of a repository at B once (`STUDY/exports/<repo>-<sha12>`,
files read-only) and each run folder holds hard links to it. A run then costs only its
directory entries (about 100 KB for click, which has a few dozen directories); the tree
itself is stored once per repository, not once per run. Measured on the dry run: 72 runs
of click and jinja used 10.9 MiB of disk in total, 2.7 MiB of it the exports. Estimate for
the real study: exports = sum of the repository tree sizes (a few hundred MiB for the largest
projects) plus about (directories x 4 KB) per run. `--copy` makes real copies instead
(sessions x arms x tree size). Hard links share files between runs; the agents have only
read tools, so one run cannot change another's files, but nothing stops an agent that
ignores its instructions from listing `STUDY/runs`, where the other prompts are (one of
the threats to list).

## What this does not do

* No agent is run; T and the sizes in the plan are not chosen here.
* The notes are templated, not written by an agent; their citations are line ranges
  (default: the parameter's lines; constant: the assignment; params: the `def` header).
  Real agents cite differently (`file.py::func(param)` is an option Cogni offers).
* Only three families, and almost all stale facts are `params`: defaults and constants
  rarely change (see the dry run numbers in the report). `bases` and `methods` are not
  implemented.
* Facts whose subject was renamed, moved out of its class or deleted are not asked.
* The text reader cannot read PEP 695 generics (`def f[T](...)`); such facts are dropped.
* Pool statistics are per repository; one repository's sessions share distractors.
* The `cogni` arm shows every note in `cogni recall` form, which is longer than the plain
  notes; there is no length-matched control.
