# Census C: stale-after-cutoff facts in candidate Python repositories (agent study v3.1)

Measured on 2026-12-14 with `bench/agents/v3/make_sessions.py census --repo PATH@B --changed-after 2026-07-01`
(generator at commit 17a1ae3). One repository at a time, clone deleted after each. No GitHub API, no model run,
no prompts, no salts. The census calls the generator with the default shape (3 stale + 3 true targets, 16 notes, at most
2 targets per file, targets disjoint by subject inside a repository), seed default, `--max-sessions` 50, and without the
Cogni "can this note be stored" probe (so session counts are upper bounds for `generate`).

B = latest first-parent commit dated on or before 2026-12-12 23:59:59 UTC. A = B minus gap first-parent commits.
"Stale post-cutoff" = stale targets whose value at B first took effect in a first-parent commit dated on or after 2026-07-01.
d/c/p = default / constant / params facts. "Pre-cutoff dropped" = stale facts whose last change is before 2026-07-01.

## 1. Repositories measured (14)

| repo | licence (from LICENSE file in the clone) | B (12) | B date | first-parent commits total | first-parent since 2026-07-01 | in excluded table? |
|---|---|---|---|---|---|---|
| huggingface/transformers | Apache-2.0 | 3924b12e5eb5 | 2026-12-12 | 23281 | 2085 | no |
| mlflow/mlflow | Apache-2.0 | 9d628809201f | 2026-12-12 | 14990 | 2408 | no; set 4 candidate (reserve 9) |
| pandas-dev/pandas | BSD-3-Clause | 586a39b1e82e | 2026-12-12 | 35230 | 1851 | no |
| numpy/numpy | BSD-3-Clause | 011664b7f101 | 2026-12-12 | 20672 | 1017 | no |
| scipy/scipy | BSD-3-Clause | 9958b55c3e4d | 2026-12-12 | 19118 | 801 | no |
| getsentry/sentry-python | MIT | 5f9ef552fbc3 | 2026-12-11 | 4203 | 636 | no (getsentry/sentry is excluded, a different repo) |
| openai/openai-python | Apache-2.0 | 249599d8c6a4 | 2026-12-12 | 1950 | 586 | no (openai-agents-python is excluded, a different repo) |
| scikit-learn/scikit-learn | BSD-3-Clause (COPYING) | d42ef1273969 | 2026-12-11 | 19751 | 477 | no |
| django/django | BSD-3-Clause | 56b3b1bf0209 | 2026-12-12 | 34233 | 457 | no; set 4 candidate (reserve 12) |
| python/mypy | MIT | f959c661e78f | 2026-12-11 | 10555 | 402 | no; set 4 candidate (reserve 8) |
| pylint-dev/pylint | **GPL-2.0 (not permissive)** | 5152cda3daf7 | 2026-12-11 | 8678 | 401 | no |
| matplotlib/matplotlib | PSF-style (LICENSE is a directory; not opened) | 5a61a78b8cdb | 2026-12-11 | 19432 | 294 | no |
| yt-dlp/yt-dlp | Unlicense (public domain) | 86991dfea6bc | 2026-12-12 | 20583 | 239 | no |
| pypa/pip | MIT | 4e925389b1d2 | 2026-12-12 | 5420 | 150 | no; set 4 candidate (reserve 13) |

Not measured: langchain-ai/langchain (in the excluded table: "named as rejected backups in the set 3 pre-registration").
Excluded-table repos in the unseen pool (sqlalchemy, poetry, prefect, dask, starlette) were not touched.
Set 4 (a separate benchmark) drew accelerate, ipython, spaCy, vision and sympy; mypy, mlflow, django and pip are only
reserves 8, 9, 12 and 13 of its draw. Stage 0 pinned a different new commit than B for numpy, pandas, openai-python,
transformers, scipy, yt-dlp, mlflow, pip (the repositories moved on); for the other six B equals the Stage 0 pin. The
study must pin B explicitly.

## 2. Census table (stale targets after 2026-07-01, full sessions possible)

| repo | gap | A date | stale post-cutoff d/c/p | total (subjects) | pre-cutoff dropped | not traceable | full sessions |
|---|---|---|---|---|---|---|---|
| transformers | 150 | ~Nov 30 (est.) | 0/1/303 | 304 (304) | 0 | 0 | 50 (cap) |
| transformers | 400 | ~Nov 10 (est.) | 4/3/444 | 451 (451) | 0 | 0 | 50 (cap) |
| transformers | 800 | - | OOM-killed twice | | | | |
| transformers | 1500 | - | OOM-killed (stopped by me) | | | | |
| mlflow | 150 | 2026-12-05 | 0/1/13 | 14 (14) | 0 | 0 | 4 |
| mlflow | 400 | 2026-11-19 | 0/1/45 | 46 (46) | 0 | 0 | 15 |
| mlflow | 800 | 2026-10-29 | 0/1/64 | 65 (65) | 0 | 0 | 21 |
| mlflow | 1500 | 2026-09-23 | 2/2/134 | 138 (138) | 0 | 0 | 45 |
| pandas | 150 | 2026-11-29 | 2/2/23 | 27 (27) | 0 | 0 | 9 |
| pandas | 400 | 2026-11-02 | 3/2/43 | 48 (48) | 0 | 0 | 15 |
| pandas | 800 | 2026-10-06 | 7/2/52 | 61 (61) | 0 | 0 | 20 |
| pandas | 1500 | 2026-08-10 | 7/5/87 | 99 (99) | 0 | 0 | 32 |
| numpy | 150 | 2026-11-12 | 0/0/3 | 3 (3) | 0 | 0 | 1 |
| numpy | 400 | 2026-10-05 | 0/1/5 | 6 (6) | 0 | 0 | 2 |
| numpy | 800 | 2026-08-07 | 0/1/5 | 6 (6) | 0 | 0 | 2 |
| numpy | 1500 | 2026-01-21 | 0/0/8 | 8 (8) | 18 | 0 | 2 |
| scipy | 150 | 2026-11-29 | 1/0/34 | 35 (35) | 0 | 0 | 11 |
| scipy | 400 | 2026-09-26 | 2/0/51 | 53 (53) | 0 | 0 | 17 |
| scipy | 800 | 2026-07-01 | 4/0/82 | 86 (86) | 0 | 0 | 28 |
| scipy | 1500 | 2026-01-08 | 3/0/71 | 74 (74) | 99 | 0 | 24 |
| sentry-python | 150 | 2026-10-07 | 1/1/3 | 5 (5) | 0 | 0 | 1 |
| sentry-python | 400 | 2026-08-31 | 2/1/29 | 32 (32) | 0 | 0 | 10 |
| sentry-python | 800 | 2026-05-27 | 2/1/31 | 34 (34) | 4 | 0 | 10 |
| sentry-python | 1500 | 2025-10-01 | 1/1/26 | 28 (28) | 23 | 2 | 8 |
| openai-python | 150 | 2026-10-29 | 0/0/43 | 43 (43) | 0 | 0 | 14 |
| openai-python | 400 | 2026-09-17 | 0/0/47 | 47 (47) | 0 | 0 | 15 |
| openai-python | 800 | 2025-11-03 | 0/0/15 | 15 (15) | 23 | 0 | 5 |
| openai-python | 1500 | 2024-04-29 | 0/0/1 | 1 (1) | 44 | 0 | 0 |
| scikit-learn | 150 | 2026-11-05 | 2/2/23 | 27 (27) | 0 | 0 | 8 |
| scikit-learn | 400 | 2026-07-27 | 24/3/44 | 71 (60) | 0 | 0 | 19 |
| scikit-learn | 800 | 2026-03-18 | 26/3/51 | 80 (69) | 46 | 0 | 20 |
| scikit-learn | 1500 | 2025-08-29 | 24/3/51 | 78 (68) | 141 | 0 | 20 |
| django | 150 | 2026-10-23 | 0/0/5 | 5 (5) | 0 | 0 | 1 |
| django | 400 | 2026-07-22 | 0/0/13 | 13 (13) | 0 | 0 | 4 |
| django | 800 | 2026-03-19 | 0/0/14 | 14 (14) | 24 | 0 | 4 |
| django | 1500 | 2025-07-23 | 0/0/15 | 15 (15) | 43 | 0 | 5 |
| mypy | 150 | 2026-10-20 | 0/0/28 | 28 (28) | 0 | 0 | 9 |
| mypy | 400 | 2026-07-01 | 0/1/67 | 68 (68) | 0 | 0 | 22 |
| mypy | 800 | 2026-02-13 | 0/1/64 | 65 (65) | 91 | 0 | 21 |
| mypy | 1500 | - | OOM-killed twice | | | | |
| pylint (GPL) | 150 | 2026-10-15 | 0/0/10 | 10 (10) | 0 | 0 | 3 |
| pylint (GPL) | 400 | 2026-07-04 | 0/0/12 | 12 (12) | 0 | 0 | 4 |
| pylint (GPL) | 800 | 2025-05-26 | 0/0/11 | 11 (11) | 15 | 0 | 3 |
| pylint (GPL) | 1500 | 2023-07-15 | 0/0/11 | 11 (11) | 26 | 0 | 3 |
| matplotlib | 150 | 2026-09-28 | 0/0/3 | 3 (3) | 0 | 0 | 1 |
| matplotlib | 400 | 2026-05-13 | 0/0/7 | 7 (7) | 2 | 0 | 2 |
| matplotlib | 800 | 2025-09-07 | 0/0/7 | 7 (7) | 38 | 0 | 2 |
| matplotlib | 1500 | 2024-08-22 | 0/0/7 | 7 (7) | 128 | 0 | 2 |
| yt-dlp | 150 | 2026-08-30 | 0/3/7 | 10 (10) | 0 | 0 | 3 |
| yt-dlp | 400 | 2026-02-18 | 0/3/12 | 15 (15) | 14 | 0 | 5 |
| yt-dlp | 800 | 2025-07-22 | 0/2/11 | 13 (13) | 33 | 0 | 4 |
| yt-dlp | 1500 | 2024-07-23 | 0/2/5 | 7 (7) | 55 | 0 | 2 |
| pip | 150 | 2026-06-30 | 0/1/68 | 69 (69) | 0 | 0 | 22 |
| pip | 400 | 2025-07-12 | 0/1/59 | 60 (60) | 51 | 0 | 20 |
| pip | 800 | 2023-10-01 | 0/1/57 | 58 (58) | 93 | 0 | 19 |
| pip | 1500 | 2021-05-21 | 0/1/26 | 27 (27) | 119 | 0 | 9 |

## 3. Smallest gap giving at least 3 full sessions

| repo | gap | sessions | note |
|---|---|---|---|
| transformers | 150 | 50+ (census cap) | A and every change after the cutoff |
| pip | 150 | 22 | A is one day before the cutoff |
| openai-python | 150 | 14 (15 at 400) | |
| scipy | 150 | 11 (17 at 400) | |
| mypy | 150 | 9 (22 at 400) | |
| pandas | 150 | 9 (15 at 400) | |
| scikit-learn | 150 | 8 (19 at 400; 24 default-family stale at 400) | |
| sentry-python | 400 | 10 (only 1 at 150) | |
| mlflow | 150 | 4 (15 at 400) | A only 1 week before B |
| django | 400 | 4 (1 at 150) | |
| yt-dlp | 150 | 3 (5 at 400, but A is before the cutoff and 14 stale facts are dropped) | |
| pylint | 150 | 3 | GPL-2.0, not permissive |
| matplotlib | never | max 2 | |
| numpy | never | max 2 | |

Does a larger gap only add pre-cutoff changes? Yes once A is before the cutoff (pip 400+, mypy 800, matplotlib, yt-dlp,
sentry 800+, sklearn 800+, django 800+): sessions plateau or fall while the dropped pre-cutoff count grows. No while A is
still after the cutoff (pandas, mlflow, scipy 800, sklearn 400, sentry 400): a larger gap puts more post-cutoff history in
the window and the count grows. So the smallest gap that gives enough sessions is right, with the extra rule "A on or
after the cutoff where possible". The count can also fall as the gap grows (openai-python 800: a Stainless-regenerated API
whose facts mostly did not exist at the older A).

## 4. Problems with the census itself

1. Params dominate. Over the 14 repositories at the gaps listed in section 3, 606 of 625 stale post-cutoff targets
   (97%) are `params` facts (the question "what are the names of all the parameters of X"), 12 are `constant`, 7 `default`.
   Defaults appear in numbers only in scikit-learn at gap 400+ (24) and pandas at gap 800+ (7). Per-family analysis of
   default/constant stale questions has no power; the stale-target result is in practice a result on parameter-list questions
   (set equality of names), which is a different task from a scalar answer. If a family balance is wanted, `Shape` has to
   change, or scikit-learn gap 400 is oversampled.
2. Not traceable is about zero (2 facts in total, sentry-python gap 1500). The date filter does not lose facts
   to untraceable history; the filter works by the pre-cutoff drop.
3. Memory: the census was OOM-killed (shared 8 GB limit, process above about 1.1 GB and growing) on mypy gap 1500 (twice) and
   transformers gaps 800 (twice) and 1500 (I stopped it). Gaps up to 400 run on every repository, and no
   study gap above 400 is usable on transformers on this machine. `generate` adds the Cogni probe and will need more memory
   than the census, so generate transformers one gap at a time and nothing else heavy at the same moment.
4. `--max-sessions` defaults to 50, so transformers shows 50 for a true capacity that is higher (304 stale subjects at
   gap 150, about 100 sessions).
5. The census does not run the Cogni storability probe (`lambda t, c: True`), so session counts are upper bounds. Not measured how many
   candidates the probe would refuse.
6. Not checked (the clones were deleted and I did not read the facts): whether stale `params` facts are guessable (for
   example the same optional parameter added to many endpoints of the generated openai-python and in transformers). Only the
   closed-book control on real sessions can say.
7. The A date of transformers was not recorded (clone deleted after the OOM stop); the "~" dates are estimated from
   2085 first-parent commits in 165 days (about 12.6 a day).
8. A changed-date caveat from the plan: first-parent committer date. Merge-commit repositories (matplotlib: 294 first-parent
   vs 851 all commits since the cutoff; pylint, sentry-python, numpy, scipy, pip similar) count a change by its merge
   date, which is the intended rule, but they have fewer facts per first-parent step.
9. Sessions in one repository share B and (for one gap) A, so they are correlated; targets are disjoint by subject inside one
   generate call, but two calls with different gaps (150 and 400, as in the original per-session gap balancing) can pick the
   same subject twice. Generate once per repository, or de-duplicate subjects across calls.

## 5. Recommendation

(i) Calibration repositories (disjoint from the main pool; all three are set 4 reserves that set 4 will almost surely not
reach, flagged; calibration uses only `none`, `oracle` and the closed-book arm, no detector):
- pip, gap 150 (22 sessions available), mypy, gap 150 (9; 22 at 400), mlflow, gap 150 (4; 15 at 400).
- About 4 sessions each gives 12 sessions; more is available. If no set-4 candidate may be used for calibration, take the
  calibration from the main pool instead (scipy 11 at 150, openai-python 14) and shrink the main pool accordingly
  (pylint is out for licence, yt-dlp gives only 3).
- All three are famous and will stress the closed-book rule (a conservative choice); params share is 100%, 100%, 93%.

(ii) Main-study pool (unseen, permissive, not in any excluded table), ranked by sessions at the best gap:

| rank | repo | best gap | sessions | d/c/p at that gap | caution |
|---|---|---|---|---|---|
| 1 | huggingface/transformers | 150 | 50+ | 0/1/303 | giant; cap at 6 to 8 sessions so it does not dominate; memory |
| 2 | scikit-learn | 150 (400) | 8 (19) | 2/2/23 (24/3/44) | only repo with real default-family stale facts at 400 |
| 3 | scipy | 150 | 11 (17) | 1/0/34 | |
| 4 | openai-python | 150 | 14 (15) | 0/0/43 | generated code; guessability untested |
| 5 | pandas | 150 | 9 (15) | 2/2/23 | |
| 6 | sentry-python | 400 | 10 | 2/1/29 | 1 session at 150 |
| 7 | yt-dlp | 150 | 3 (5 at 400) | 0/3/7 | most constants (3), few sessions |
| 8 | matplotlib | 400 | 2 | 0/0/7 | top-up only (never 3) |
| 9 | numpy | 400 | 2 | 0/1/5 | top-up only (never 3) |

Capacity at gap <= 400 summed over ranks 1 to 9: 50+19+17+15+15+10+5+2+2 = 135 sessions, so 24, 36 and 48 sessions are all
feasible. Suggested allocation: 24 sessions = 4 each from ranks 2 to 6 plus 4 from transformers; 36 = 6 each from ranks 1 to
6; 48 = 8 each from ranks 1 to 6 (scikit-learn at 150 supplies exactly 8, pandas 9; use gap 400 for sentry-python). With
fewer than 6 repositories per 24 sessions heterogeneity grows, so prefer more repositories with fewer sessions
(3 each from ranks 1 to 9 gives 24 sessions from 9 repositories, but matplotlib and numpy can only give 2 each, so 3 each
works for ranks 1 to 7 plus the two top-ups, 25 sessions). Backups, flagged (set 4 candidates): django (4 at 400),
and whichever of pip, mypy, mlflow calibration does not use. Not usable: pylint (GPL-2.0), langchain (excluded table).

(iii) The census problems are listed in section 4. The one that changes the design: 97% of the stale targets are parameter
lists, and the memory limit rules out gaps above 400 for transformers.

Raw per-gap output is kept outside the repository (it holds no salts and no model prompts).
