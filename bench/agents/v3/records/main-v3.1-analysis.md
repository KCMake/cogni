# Agent study v3: analysis report

Rows: 1512; sessions: 36 of 36 pre-registered; arms present: none, plain, verify, filehash, cogni, oracle, closed; bootstrap seed 14, 10000 resamples (whole sessions).

**Closed-book control:** PASSED: closed-book accuracy on stale-target questions was 2/108 (2%); the limit is 35%.

## Verdicts (intention to treat)

**Overall:** BENEFIT SHOWN (H1 and H2 hold and the positive control H3 passed), in this study's setting only: a fixed small tool budget, notes written by a template-like process, one model family, mature open-source Python.

### H1 (primary): benefit. cogni vs plain, stale-target accuracy

- cogni: 108/108 correct (100.0%); plain: 39/108 (36.1%); 36 sessions.
- Difference (cogni minus plain): +63.9 points. 95% CI, session-clustered bootstrap [+56.5, +71.3]; cluster-robust t [+55.6, +72.1]; Newcombe paired [+53.9, +72.3].
- Discordant questions: only cogni right = 69, only plain right = 0 (both right 39, both wrong 0).
- Exact McNemar p < 0.0001; session-level exact sign-flip p < 0.0001; decision p (the larger) < 0.0001.
- **Verdict:** SHOWN: cogni had higher accuracy than plain (difference +63.9 points, decision p < 0.0001; alpha 0.025).
- Per protocol (sessions with an over-budget run dropped: 0; 36 sessions left): difference +63.9 points, decision p < 0.0001; agrees with the ITT verdict (SHOWN).

### H2 (harm): non-inferiority. cogni vs plain, true-target accuracy, margin 10 points

- cogni: 108/108 correct (100.0%); plain: 107/108 (99.1%); 36 sessions.
- Difference (cogni minus plain): +0.9 points. 95% CI, session-clustered bootstrap [+0.0, +2.8]; cluster-robust t [-1.0, +2.8]; Newcombe paired [-2.6, +5.1].
- Discordant questions: only cogni right = 1, only plain right = 0 (both right 107, both wrong 0).
- Exact McNemar p = 1.0000; session-level exact sign-flip p = 1.0000; decision p (the larger) = 1.0000.
- **Verdict:** NON-INFERIORITY SHOWN: difference +0.9 points, lowest 95% lower limit -2.6 (margin -10.0). Cogni-checked notes were not worse than plain notes by more than 10 points on true-target questions.
- Per protocol (sessions with an over-budget run dropped: 0; 36 sessions left): difference +0.9 points, decision p = 1.0000; agrees with the ITT verdict (SHOWN).

### H3 (positive control): oracle vs plain, stale-target accuracy, at least 20 points

- oracle: 107/108 correct (99.1%); plain: 39/108 (36.1%); 36 sessions.
- Difference (oracle minus plain): +63.0 points. 95% CI, session-clustered bootstrap [+54.6, +71.3]; cluster-robust t [+54.5, +71.4]; Newcombe paired [+52.7, +71.4].
- Discordant questions: only oracle right = 68, only plain right = 0 (both right 39, both wrong 1).
- Exact McNemar p < 0.0001; session-level exact sign-flip p < 0.0001; decision p (the larger) < 0.0001.
- **Verdict:** PASSED: oracle beat plain by +63.0 points on stale-target questions (decision p < 0.0001); the harness can detect a large effect.

### H4: cogni vs filehash, true-target accuracy (do false flags cost accuracy?)

- cogni: 108/108 correct (100.0%); filehash: 108/108 (100.0%); 36 sessions.
- Difference (cogni minus filehash): +0.0 points. 95% CI, session-clustered bootstrap [+0.0, +0.0]; cluster-robust t [+0.0, +0.0]; Newcombe paired [-3.4, +3.4].
- Discordant questions: only cogni right = 0, only filehash right = 0 (both right 108, both wrong 0).
- Exact McNemar p = 1.0000; session-level exact sign-flip p = 1.0000; decision p (the larger) = 1.0000.
- **Verdict:** NOT SHOWN: decision p = 1.0000 (needs < 0.025); the estimated difference was +0.0 points (95% CI [+0.0, +0.0]). The upper limit is below 10 points, so a benefit of that size is excluded in this setting.
- Per protocol (sessions with an over-budget run dropped: 0; 36 sessions left): difference +0.0 points, decision p = 1.0000; agrees with the ITT verdict (NOT SHOWN (NO LARGE BENEFIT)).

## Per arm (intention to treat)

| Arm | Runs | Overall | Stale-target | True-target | UNSURE | Tool calls (mean) | Tokens (mean) | Over budget (runs, of all runs) |
|---|---|---|---|---|---|---|---|---|
| none | 36 | 133/216 (61.6%) | 42/108 (38.9%) | 91/108 (84.3%) | 4.2% | 1.7 (n=36) | 98738 (n=36) | 0 (0.0%) |
| plain | 36 | 146/216 (67.6%) | 39/108 (36.1%) | 107/108 (99.1%) | 0.0% | 1.8 (n=36) | 87048 (n=36) | 0 (0.0%) |
| verify | 36 | 145/216 (67.1%) | 37/108 (34.3%) | 108/108 (100.0%) | 0.0% | 1.7 (n=36) | 85827 (n=36) | 0 (0.0%) |
| filehash | 36 | 152/216 (70.4%) | 44/108 (40.7%) | 108/108 (100.0%) | 0.0% | 1.8 (n=36) | 88576 (n=36) | 0 (0.0%) |
| cogni | 36 | 216/216 (100.0%) | 108/108 (100.0%) | 108/108 (100.0%) | 0.0% | 0.9 (n=36) | 88079 (n=36) | 0 (0.0%) |
| oracle | 36 | 215/216 (99.5%) | 107/108 (99.1%) | 108/108 (100.0%) | 0.0% | 1.3 (n=36) | 84890 (n=36) | 0 (0.0%) |
| closed | 36 | 85/216 (39.4%) | 2/108 (1.9%) | 83/108 (76.9%) | 10.6% | 0.0 (n=36) | 75214 (n=36) | 0 (0.0%) |

## Per arm (per protocol: over-budget runs excluded)

| Arm | Runs | Overall | Stale-target | True-target | UNSURE | Tool calls (mean) | Tokens (mean) | Over budget (runs, of all runs) |
|---|---|---|---|---|---|---|---|---|
| none | 36 | 133/216 (61.6%) | 42/108 (38.9%) | 91/108 (84.3%) | 4.2% | 1.7 (n=36) | 98738 (n=36) | 0 (0.0%) |
| plain | 36 | 146/216 (67.6%) | 39/108 (36.1%) | 107/108 (99.1%) | 0.0% | 1.8 (n=36) | 87048 (n=36) | 0 (0.0%) |
| verify | 36 | 145/216 (67.1%) | 37/108 (34.3%) | 108/108 (100.0%) | 0.0% | 1.7 (n=36) | 85827 (n=36) | 0 (0.0%) |
| filehash | 36 | 152/216 (70.4%) | 44/108 (40.7%) | 108/108 (100.0%) | 0.0% | 1.8 (n=36) | 88576 (n=36) | 0 (0.0%) |
| cogni | 36 | 216/216 (100.0%) | 108/108 (100.0%) | 108/108 (100.0%) | 0.0% | 0.9 (n=36) | 88079 (n=36) | 0 (0.0%) |
| oracle | 36 | 215/216 (99.5%) | 107/108 (99.1%) | 108/108 (100.0%) | 0.0% | 1.3 (n=36) | 84890 (n=36) | 0 (0.0%) |
| closed | 36 | 85/216 (39.4%) | 2/108 (1.9%) | 83/108 (76.9%) | 10.6% | 0.0 (n=36) | 75214 (n=36) | 0 (0.0%) |

## Secondary tests (Holm adjusted over these six, alpha 0.05)

| Test | A | B | Difference (pts) | Discordant (A only / B only) | Decision p | Holm p | Significant |
|---|---|---|---|---|---|---|---|
| S1 cogni vs verify, stale-target | 100.0% | 34.3% | +65.7 | 71 / 0 | <0.0001 | <0.0001 | yes |
| S2 cogni vs verify, true-target | 100.0% | 100.0% | +0.0 | 0 / 0 | 1.0000 | 1.0000 | no |
| S3 cogni vs filehash, stale-target | 100.0% | 40.7% | +59.3 | 64 / 0 | <0.0001 | <0.0001 | yes |
| S4 plain vs none, stale-target (does an unchecked note hurt?) | 36.1% | 38.9% | -2.8 | 17 / 20 | 0.7428 | 1.0000 | no |
| S5 plain vs none, true-target | 99.1% | 84.3% | +14.8 | 17 / 1 | 0.0015 | 0.0059 | yes |
| S6 oracle vs cogni, stale-target (left on the table) | 99.1% | 100.0% | -0.9 | 0 / 1 | 1.0000 | 1.0000 | no |

## Effort: paired per-session differences (cogni minus other arm)

| Comparison | Metric | Sessions | Mean difference | 95% CI (session bootstrap) |
|---|---|---|---|---|
| cogni vs plain | tool_calls | 36 | -0.9 | [-1.1, -0.6] |
| cogni vs plain | tokens | 36 | +1030.2 | [-1038.8, +2705.6] |
| cogni vs verify | tool_calls | 36 | -0.8 | [-1.1, -0.5] |
| cogni vs verify | tokens | 36 | +2252.0 | [+1033.6, +3275.5] |
| cogni vs filehash | tool_calls | 36 | -0.8 | [-1.1, -0.5] |
| cogni vs filehash | tokens | 36 | -497.2 | [-2867.4, +1465.8] |

## Leave one repository out (robustness; descriptive)

| Repository dropped | Sessions left | H1 difference (pts) | H1 decision p | H2 difference (pts) | H2 lowest lower limit (pts) |
|---|---|---|---|---|---|
| openai-python | 30 | +66.7 | <0.0001 | +0.0 | -4.1 |
| pandas | 30 | +63.3 | <0.0001 | +1.1 | -3.1 |
| scikit-learn | 30 | +62.2 | <0.0001 | +1.1 | -3.1 |
| scipy | 30 | +66.7 | <0.0001 | +1.1 | -3.1 |
| sentry-python | 30 | +61.1 | <0.0001 | +1.1 | -3.1 |
| transformers | 30 | +63.3 | <0.0001 | +1.1 | -3.1 |

## Per family (exploratory; no adjustment, small cells)

Accuracy by arm: correct / questions.

| Family | Targets | none | plain | verify | filehash | cogni | oracle | closed |
|---|---|---|---|---|---|---|---|---|
| constant | stale | 3/4 (75.0%) | 3/4 (75.0%) | 3/4 (75.0%) | 2/4 (50.0%) | 4/4 (100.0%) | 4/4 (100.0%) | 0/4 (0.0%) |
| constant | true | 30/36 (83.3%) | 36/36 (100.0%) | 36/36 (100.0%) | 36/36 (100.0%) | 36/36 (100.0%) | 36/36 (100.0%) | 28/36 (77.8%) |
| default | stale | 0/7 (0.0%) | 1/7 (14.3%) | 0/7 (0.0%) | 3/7 (42.9%) | 7/7 (100.0%) | 7/7 (100.0%) | 0/7 (0.0%) |
| default | true | 34/36 (94.4%) | 36/36 (100.0%) | 36/36 (100.0%) | 36/36 (100.0%) | 36/36 (100.0%) | 36/36 (100.0%) | 31/36 (86.1%) |
| params | stale | 39/97 (40.2%) | 35/97 (36.1%) | 34/97 (35.1%) | 39/97 (40.2%) | 97/97 (100.0%) | 96/97 (99.0%) | 2/97 (2.1%) |
| params | true | 27/36 (75.0%) | 35/36 (97.2%) | 36/36 (100.0%) | 36/36 (100.0%) | 36/36 (100.0%) | 36/36 (100.0%) | 24/36 (66.7%) |

cogni vs plain by family (exploratory, raw decision p, not adjusted):

| Family | Targets | Questions | Difference (pts) | Cogni only / plain only | p |
|---|---|---|---|---|---|
| constant | stale | 4 | +25.0 | 1 / 0 | 1.0000 |
| constant | true | 36 | +0.0 | 0 / 0 | 1.0000 |
| default | stale | 7 | +85.7 | 6 / 0 | 0.0625 |
| default | true | 36 | +0.0 | 0 / 0 | 1.0000 |
| params | stale | 97 | +63.9 | 62 / 0 | <0.0001 |
| params | true | 36 | +2.8 | 1 / 0 | 1.0000 |

## Reading this report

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
  if the task generator included them; the per-family table shows where any effect sits.

