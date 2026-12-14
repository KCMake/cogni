# Calibration record for the agent study v3 / v3.1

Measured on 2026-12-14. Arms `none` (no notes) and `oracle` (the notes carry the correct
current values) only. No `plain`, `verify`, `filehash` or `cogni` run exists. Agent model
`claude-haiku-5-5`, provider default sampling, one agent per run, tools restricted by
instruction to Read. Graded rows (no answers, no salts) are in `records/`.

## First calibration (v3.0 design, failed)

Development sessions on click, requests and jinja (8 sessions, 6 questions each; stale
targets not filtered by date).

| Budget T | `none` correct | `oracle` correct |
|---|---|---|
| 6 | 44 of 48 (91.7%) | 48 of 48 |
| 2 | 43 of 48 (89.6%) | 48 of 48 |

The rule needs `none` at 0.60 or less. The agents said they answered from memory. The study
did not go on; section 10 of the pre-registration has the design changes. Rows:
`records/calibration-v3.0-T06.jsonl`, `records/calibration-v3.0-T02.jsonl`.

## Second calibration (v3.1 design)

12 sessions (seed 11, `--changed-after 2026-07-01`): pip at gap 150, mypy at gap 150,
mlflow at gap 400, 4 sessions each; pinned new commits pip `4e925389b1d2`, mypy
`f959c661e78f`, mlflow `9d628809201f`. 72 questions, 36 of them stale-target. Tasks file
sha256 `5ed544ebfd9589f02070ccfb122a365d5016a62c6c55da5ceda680ec6dfa53a6`, oracle file
sha256 `589baf262ce279f65a4efe493ca11cac82b997d1c05d2c6267c00aa790ff3eed`.
Rows: `records/calibration-v3.1-cal3.jsonl`.

| Arm | Budget T | all questions | stale-target | true-target |
|---|---|---|---|---|
| `none` (closed book) | 0 | 27 of 72 (37.5%) | 1 of 36 (2.8%) | 26 of 36 (72.2%) |
| `none` | 2 | 41 of 72 (56.9%) | 13 of 36 (36.1%) | 28 of 36 (77.8%) |
| `oracle` | 2 | 72 of 72 (100%) | 36 of 36 | 36 of 36 |

Result under the registered rule (`calibrate.py`): the closed-book control passes
(stale-target accuracy 0.028, limit 0.35), and T=2 is the smallest budget in the grid with
`none` accuracy in [0.15, 0.60] and `oracle` accuracy at least 0.90. T=2 is chosen. T=3 and
T=4 were not run: the rule takes the smallest qualifying T.

What to keep in mind when reading the main study:

- `none` at T=2 is at 0.569, close to the upper edge 0.60 of the rule. The stale-target part
  of it is 0.361; the rest comes from true-target questions the model partly knows (closed
  book: 72%). The room for any arm to improve on `none` is on the stale-target questions.
- The model answers true-target questions about these libraries from memory 72% of the
  time. True-target accuracy is therefore a weak measure of anything the notes add.
- Oracle agents mostly answered from the notes without reading code, as designed.
- One closed-book-protocol event: run `1c88e79088e2` (arm `none`, T=2) made one shell call
  that only ran `echo`, against the instruction to use Read only. It touched no files and
  gave no information; its tool count was taken from its Read calls.
- Repositories with a `CLAUDE.md` (mlflow) load it into the agent's context. It holds code
  style rules and has no bearing on the questions. Agents reported ignoring it.
- 35 of 36 closed-book stale-target answers were wrong. The single correct one was a
  parameter list in an mlflow session (`C-S010-Q3`), a name list short enough to guess. The
  date filter does what it was built for on these sessions.

## Pilot of the arms under test (T = 2, 12 sessions, 48 runs)

Run before the main study to check the plumbing, not to estimate effects. All six arms ran on
the 12 calibration sessions (`none` and `oracle` came from the calibration, `plain`, `verify`,
`filehash` and `cogni` are the pilot). Graded rows, with no answers or salts, are in
`records/calibration-v3.1-cal3-all-with-pilot.jsonl`.

Pilot rule (registered): at least 95% of answer lines parse, at most 5% of runs need a rerun,
at most 20% of runs per arm go over budget, oracle stale-target accuracy at least 0.80.

| arm | questions | accuracy | stale-target | over-budget runs |
|---|---|---|---|---|
| closed book (none, T=0) | 72 | 0.375 | 1/36 | 1 of 12 |
| none | 72 | 0.569 | 13/36 | 0 of 12 |
| plain | 72 | 0.639 | 10/36 | 0 of 12 |
| verify | 72 | 0.569 | 5/36 | 0 of 12 |
| filehash | 72 | 0.639 | 10/36 | 1 of 12 |
| cogni | 72 | 1.000 | 36/36 | 0 of 12 |
| oracle | 72 | 1.000 | 36/36 | 0 of 12 |

All 504 answer lines parsed (4 were UNSURE, none missing); no run was rerun; the oracle
stale-target accuracy is 1.0. The pilot rule is met.

Notes for reading the main study:

- The `cogni` arm reaches the oracle on the pilot because its briefing states the current
  parameter list for the stale notes, so the agent needs no reads to answer. This is what the
  tool is built to do, and the main study measures it on 36 sessions with held-out repos. The
  pilot differences between arms are not used for any decision.
- Pilot agents often spent their two Reads on a file range that had shifted since the notes
  were written, so `plain` and `verify` rarely located the changed definition. That is the
  situation the study is meant to measure.
- Protocol events in the pilot (agents have all tools, the instruction says Read only):
  run `cae6f70ab8b8` created and then deleted a scheduled reminder (verified: no scheduled
  task remained), and run `8bd7217320e2` made one `get_device_info` call. Neither touched the
  repositories; their tool counts were taken from Read calls. Two runs are over budget:
  `1df968da9cb2` (filehash, 3 Reads against a budget of 2) and the closed-book run
  `b08357d9b092` (1 reported call against 0). Both are kept in the tables above; the main
  analysis decides over-budget handling as registered.
