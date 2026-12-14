# Detector v4: test plan for a third set of unseen projects, written before the test repositories were downloaded

(Commit ids are the ids in this repository.)

This file pre-registers the test of detector version 4 on ten projects that no earlier
test, tuning or inspection has used. What changed in v4 and why is written in
`bench/PREREGISTRATION-v4.md`; this file does not repeat it.

**Detector under test: v4.** Frozen at commit `0ebc07c`.
**Comparison: v3**, the detector at 2e40551 (the commit before `PREREGISTRATION-v3.md`), the version that was run on set 2. Later commits changed only cautions and UNPARSED handling, which do not change verdicts (`tests/data/verdicts_before_new_cautions.json`).

## How the projects were chosen

The criteria were written down first, then the list, then the public metadata of each
project was looked up. The code of the candidates was not cloned, read or run. Only
public repository fields (size, licence, language, stars, last push, commit counts)
were used.

Hard filters:
1. Not used before: not in development (click, requests, jinja; hono, zod, tRPC), not in
   version 1 tests (flask, httpx, rich, urllib3, starlette, attrs, marshmallow,
   werkzeug, tqdm, uvicorn, kombu, loguru, poetry-core; TanStack Query, Vue core, Nest,
   Redux Toolkit, Vite), not in set 1 (aiohttp, pydantic, scrapy, celery, black;
   TypeORM, Drizzle, RxJS, MobX, Socket.IO), not in set 2 (pytest, Sphinx, FastAPI,
   Django REST framework, Pillow; vitest, zustand, TanStack Table, Svelte, Nuxt).
2. Permissive licence (MIT, BSD, Apache-2.0, ISC or similar).
3. Well known: about 5,000 or more stars.
4. At least 1,500 commits in total, and several hundred (target 300 or more) on the
   default branch in the last 3 years.
5. A commit within the last 60 days.
6. GitHub-reported size under about 400 MB.
7. GitHub's primary language is Python (Python set) or TypeScript (TypeScript set).
8. Not dominated by generated code, vendored trees or near-copy example trees.

Coverage wanted from the ten together: heavy decorators, dataclasses or async in
Python; heavy generics or overloads in TypeScript; at least one monorepo; a mix of
libraries, web frameworks, command-line tools and data tools.

Each slot had a named first choice and an ordered list of backups, written before the
metadata was looked up. A first choice was replaced only when it failed a hard filter.
Replacements that happened:
- Textual (496,942 KB) and LangChain (614,256 KB) failed the size filter; replaced by
  litestar and Prefect.
- pnpm failed the language filter (GitHub reports Rust); yarn berry failed the size
  filter (about 2.9 GB); replaced by typescript-eslint.
- Chart.js, rollup and immer failed the language filter (GitHub reports JavaScript;
  rollup's licence is also not detected by GitHub) and ajv the activity filter (last
  push 2026-09-06). Those were all the listed backups, so react-hook-form, a backup
  of another slot, was added and passed.
The candidate numbers and the rejected repositories are in the selection notes, which
are not part of this file.

**Unseen repositories** (none used in any earlier test or development)
- Python: litestar-org/litestar, PrefectHQ/prefect, dask/dask, sqlalchemy/sqlalchemy,
  python-poetry/poetry
- TypeScript: apollographql/apollo-client, remix-run/react-router,
  typescript-eslint/typescript-eslint, mikro-orm/mikro-orm,
  react-hook-form/react-hook-form

All ten are MIT, BSD-3-Clause or Apache-2.0. poetry is the application; poetry-core,
which was in the version 1 tests, is a different repository.

**Run** once, with the default settings of `stalebench.py` and `stalebench_ts.py`
(same as set 2): 8 starting commits spread over the second half of the first-parent
history, moves of 25, 100 and 400 first-parent commits, up to 25 claims per kind at
each start, seed 0, three citation widths (exact, three extra lines each side, whole
function or class). Both for v4 and for v3 (2e40551) with the same graders. One
repository at a time, to stay inside memory.

Each repository is cloned in full (no shallow clone), then its HEAD is set to the
newest first-parent commit of the default branch dated on or before 2026-12-12 23:59
UTC, so the history that is measured is fixed whenever the clone happens. The commit id
of every repository is recorded in the result file (`config.heads`).

**Report** whatever comes out: exact, padded and whole-symbol citations; caught, false
alarms and precision; each project; v3 beside v4; the text-search baselines
(line-search and line-search+moves); the number of checks on which v3 and v4 give
different verdicts, with every such case listed by claim kind. The raw rows are kept
(gzipped) as for set 2. Intervals are the ones `bench/report.py` computes: 95%,
2,000 resamples of repository and starting-commit groups, seed 0.

## Hypotheses

Stated before any result. Unit: checks of exact citations, pooled per language, as
in the tables of `docs/BENCHMARK.md`. The numbers come from the two earlier unseen
sets (set 1: Python 99.5% caught / 1.7% false alarms, TypeScript 98.8% / 2.9%;
set 2: Python 96.4% / 1.6%, TypeScript 99.6% / 1.5%), not from the new projects.

- **H1** Python, v4: caught at least 95% (point estimate).
- **H2** Python, v4: false alarms at most 3.0%.
- **H3** TypeScript, v4: caught at least 96%.
- **H4** TypeScript, v4: false alarms at most 4.0%.
- **H5** At exact width, in each language, v4 catches more outdated memories than the
  search for the cited text (line-search), and has fewer false alarms.
- **H6** v4 is not worse than v3: in each language, v4 caught is not more than 1.0
  point below v3, and v4 false alarms are not more than 0.5 points above v3.
- **H7** The v4 changes are expected to move few verdicts. On the development projects 2 of 36,975 Python and 0 of 39,342 TypeScript verdicts changed. On set 3, at exact width, v3 and v4 are expected to give different verdicts on at most 1.0% of checks in each language, and the pooled caught and false-alarm rates of v4 are expected to be within 0.3 points of v3. No improvement is claimed: the changes exist because they are correct (parameter kinds, replaced definitions, TypeScript const, async for/with, swallowed raises, JSX comments), and the benchmark history rarely contains them. Every differing check is listed by change.

The 95% intervals are reported next to every point estimate. A hypothesis is judged
on the point estimate; the interval says how much to trust it. Sets 1 and 2 differ by
3 points in Python caught, so a miss of H1 by one or two points is within what the
choice of projects alone has produced, and is still reported as a miss.

Everything else in the report (padded and whole-symbol widths, per-kind results,
precision, cautions, per-project tables) is exploratory and is labelled so.

## What counts as failure

- Any of H1 to H6 not met is reported as "not supported" in the first paragraph of the
  results, not in a footnote.
- If v4 false alarms are more than 0.5 points above v3 in either language, or v4 caught
  is more than 1.0 point below v3, say so and say whether v3 is the better default.
- If, at exact width, text search has a higher catch rate or lower false-alarm rate
  than v4 in a language, the claim that v4 beats text search is withdrawn for that
  language.
- Any single repository with caught below 85% or false alarms above 6%, or with fewer
  than 100 checks, is named as an outlier or as thin evidence. This does not change
  the pooled judgement.
- If fewer than 8 of the 10 repositories run to completion, the set is reported as
  incomplete and no pooled claim is made for a language with fewer than 3 repositories.
- Any outdated memory that v4 misses is listed afterwards by repository, file and
  claim kind. Causes that were not established are said to be unestablished.

## Rules

- No detector change after seeing these results. Anything learned goes in the limits.
- A repository that cannot be run (too little history, a crash, or no result after 6
  hours on one machine) is reported as such and not replaced.
- No repository is dropped or swapped because of what its code or results look like.
- If the answer key is wrong, both the first and the corrected numbers are reported.
- The graders (`stalebench.py`, `stalebench_ts.py`, `ts_truth.js`) are those at the
  freeze commit; changes to them after the first run are reported as corrections
  with both sets of numbers.
- If false alarms rise noticeably, say so, and say whether v3 is the better default.

## Limits of this pre-registration

- This is a git commit, and it was on GitHub before the results commit was pushed (GitHub's
  push log shows the results push on 2026-12-13 at 02:24:58 UTC, moving `main` from this
  plan's commit to the results commit). It records the order of work, but it is not independent
  proof. The author states that the repositories were named before they were cloned; no public
  record shows when they were cloned, and GitHub's log does not list the push that first
  carried this commit. The local history was also rewritten at least once before the first
  push (see `docs/BENCHMARK.md`, "What can be checked about the pre-registrations"). The author
  could have looked at the projects before. A reader can only check that the commit date
  precedes the result files and that this commit was on GitHub before the results commit.
- These projects are well known, and the author and the AI assistant that helped write
  the detector know them in general. The code of these ten projects was not read for
  this selection, but this cannot rule out indirect familiarity.
- The same author, with an AI assistant, wrote the detector and both answer keys.
- Metadata was read from cached copies of GitHub pages and may be slightly out of date;
  commit counts are commits on the default branch, not first-parent counts.
- Repositories were chosen by a written rule, but the rule (for example GitHub's
  primary-language label) excluded some well-known TypeScript libraries (Chart.js,
  rollup, immer, pnpm), so the TypeScript set leans towards frameworks and ORMs.
- Set 3 can show the detector generalises to ten more mature open-source projects. It
  cannot show it helps an agent, and it does not test claims about behaviour that
  cannot be checked from structure.
