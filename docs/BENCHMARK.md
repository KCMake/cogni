# StaleBench: method, results and limits

## Question

A memory cites some code. Later the code has changed. Can a program, without an AI
model, tell whether the memory is still true?

## Method

1. Take 8 starting commits spread over the second half of a project's history.
2. At each, generate claims from the library code (tests, docs and examples are
   excluded) and sample up to 25 of each kind.
3. Move forward 25, 100 and 400 first-parent commits.
4. **Ground truth:** parse the later snapshot and test whether the claim still
   holds. If the file is gone, git's rename detection is used, then the same
   module under another root (`pkg/` to `src/pkg/`), then a unique definition of
   the same name. TypeScript claims are graded by `bench/ts_truth.js`, which uses
   Microsoft's TypeScript compiler.
5. **Detectors** receive only the citation recorded at step 2, never the claim.

Neither answer key imports Cogni's parser, so the method being graded does not
also write the answer key.

| Claim kind | Example | Cited |
|---|---|---|
| default | `get` parameter `retries` defaults to `3` | the parameter |
| indirect-default | `timeout` defaults to `30` via `TIMEOUT` | the parameter |
| param | `get` accepts `verify` | the parameter |
| constant | `Client.scheme` is `'https'` | the assignment |
| method | `Client` defines `close` | the `def` line |
| base | `Client` subclasses `Base` | the base name |
| field | `User.role` is `string` (TypeScript types) | the property |
| calls | `send` calls `self.sign` | the statement |
| raises | `send` raises `TimeoutError` | the `raise` |
| raises-when | `send` raises `ValueError` if `not url` | only the `raise` |

## Detectors

| Name | Flags the memory when |
|---|---|
| never-check | never |
| file-deleted | the file is gone |
| file-hash | anything in the file changed |
| line-range | the text at the same line numbers differs |
| line-search | the cited text appears nowhere in the file (ignoring spacing) |
| line-search+moves | as above, but also searches other files if the file is gone |
| symbol-hash | the enclosing function or class changed |
| symbol-ast-hash | its syntax tree changed |
| cogni | a cited fact, what it runs under, or a constant it reads is gone or different |
| cogni-no-* | control: Cogni with one feature switched off |

These are minimal implementations of each idea, written for this comparison. They
are **not** the existing tools that use similar ideas, which may do more.

## Which projects were used for what

A method tuned on the data it is scored on looks better than it is.

| Set | Projects | Role |
|---|---|---|
| Development | click, requests, jinja; hono, zod, tRPC; JavaScript: express, axios; Go: cobra, mux, chi | designing and debugging |
| Version 1 tests | flask, httpx, rich, urllib3, starlette, attrs, marshmallow; werkzeug, tqdm, uvicorn, kombu, loguru, poetry-core; TanStack Query, Vue core, Nest, Redux Toolkit, Vite | since inspected, so no longer unseen |
| **Version 2 test (set 1)** | aiohttp, pydantic, scrapy, celery, black; TypeORM, Drizzle, RxJS, MobX, Socket.IO | named in a commit before being cloned ([plan](../bench/PREREGISTRATION-v2.md); a local commit, so it records the order of work but is not independent proof) |
| **Version 3 test (set 2)** | pytest, Sphinx, FastAPI, Django REST framework, Pillow; vitest, zustand, TanStack Table, Svelte, Nuxt | the same, for the current detector ([plan](../bench/PREREGISTRATION-v3.md)) |
| **Version 4 test (set 3)** | litestar, Prefect, dask, SQLAlchemy, poetry; Apollo Client, React Router, typescript-eslint, MikroORM, React Hook Form | named in a plan commit that was on GitHub before the results commit was pushed ([plan](../bench/PREREGISTRATION-v4-set3.md)); no public record shows when the projects were cloned (see [below](#what-can-be-checked-about-the-pre-registrations)); run once |

## What can be checked about the pre-registrations

Each test set has a plan file in `bench/` that names the projects and freezes the method, and a
later commit with the results. The point is that the plan came first. This is what a reader can
and cannot check (dates are the commits' own; an author can set them freely):

| Set | Plan commit (date, local time) | Results commit (date) |
|---|---|---|
| 1 (detector v2) | `584d5bb` (2026-12-11 12:24 -0500) | `6d0769c` (2026-12-11 12:43) |
| 2 (detector v3) | `2d51ea9` (2026-12-11 13:20 -0500) | `71b4dc7` (2026-12-11 14:01) |
| 3 (detector v4, level 5) | `44e2135` (2026-12-12 20:42 -0500) | `6355d7f` (2026-12-12 21:24) |
| 4 (detector level 6) | `51fd568` (2026-12-13 18:39 -0500; detector and graders frozen at `0f51a6d`) | pending |

- **Sets 1 and 2.** Both were planned and run on 2026-12-11. The GitHub repository was created
  on 2026-12-12 at 01:28 UTC (GitHub's record), so neither plan was public before its results
  existed. For these two sets the plan is a local commit that precedes the results commit, and
  nothing more.
- **Set 3.** The plan commit `44e2135` was on GitHub before the results commit `6355d7f` was
  pushed: GitHub's push log shows that push, at 2026-12-13 02:24:58 UTC, moving `main` from
  `44e2135` to `6355d7f`. The log does not list the push that first put `44e2135` on
  GitHub, and nothing public records when the ten projects were cloned. So "named and pushed
  before any was cloned" is the author's statement, not something the repository can prove; the
  plan file says the same in its limits.
- **Rewritten history.** The local history was rewritten at least once before the first push
  to GitHub: commit `2de4269` (dated before the repository was created) says that commit ids
  were rewritten when files not meant to be public were removed, and the subject of `0ebc07c`
  (2026-12-12) refers to commit ids after a fix to commit authors. The older plan files quote
  commit ids as they are in this repository. GitHub's push log (59 pushes from 2026-12-12 01:29
  UTC; it is incomplete, as the missing push of `44e2135` shows) names no head that is absent
  from the history today, so no pushed commit is known to have been rewritten afterwards. The
  history from before the rewrite is not in this repository, so the two cannot be compared.
- **Set 4.** The plan was committed as `51fd568` and pushed before any set-4 project was
  cloned. GitHub recorded the push that made `51fd568` the head of `main` at 2026-12-13
  23:39:26 UTC, and the runner (`bench/set4/run.sh`) writes a UTC time for
  every clone into its log, so the order can be checked when the run's log is published.
- None of this shows the author had not seen the projects before, or that no other choice was
  made first. See the limits section of each plan.

## Results: version 2 on unseen projects

Run once. The first run of version 1 on the Python projects was killed for lack of
memory while two runs shared the machine; it was repeated alone, unchanged. Tables
and raw rows (gzipped) are in `bench/results/unseen-*`.

### Exact citations

| Detector | Python caught | Python false alarms | TypeScript caught | TypeScript false alarms |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | 0.0% | 0.0% |
| file-deleted | 18.6% | 0.1% | 31.8% | 7.6% |
| file-hash | 100.0% | 59.7% | 100.0% | 57.8% |
| line-range | 99.7% | 44.8% | 99.4% | 43.6% |
| line-search | 78.5% | 4.4% | 86.7% | 12.5% |
| line-search+moves | 77.5% | 4.4% | 83.6% | 6.5% |
| symbol-hash | 100.0% | 22.9% | 100.0% | 29.7% |
| symbol-ast-hash | 100.0% | 17.5% | 100.0% | 24.4% |
| cogni-no-moves | 100.0% | 2.2% | 99.6% | 9.5% |
| cogni-no-deps | 99.2% | 1.7% | 98.8% | 2.9% |
| cogni-no-guards | 92.8% | 1.1% | 94.5% | 2.4% |
| **cogni** | **99.5%** | **1.7%** | **98.8%** | **2.9%** |

Python: 21,868 checks, 608 outdated, precision 62%. TypeScript: 17,684 checks,
1,228 outdated, precision 72%. 95% intervals (resampling by project and starting
commit): Python 98.9 to 100% caught and 1.3 to 2.2% false alarms; TypeScript 96.9
to 99.9% and 1.5 to 5.1%.

### By citation width

| Citation | Python Cogni | Python text search | TypeScript Cogni | TypeScript text search |
|---|---|---|---|---|
| exact | 99.5% / 1.7% | 78.5% / 4.4% | 98.8% / 2.9% | 86.7% / 12.5% |
| three extra lines each side | 99.5% / 6.0% | 94.4% / 12.4% | 99.0% / 7.9% | 96.9% / 20.4% |
| whole function or class | 99.5% / 16.0% | 98.7% / 23.5% | 99.7% / 18.6% | 99.4% / 31.9% |

(caught / false alarms)

### By project, exact citations

| Project | Outdated | Version 2 | Version 1 | Text search |
|---|---|---|---|---|
| aiohttp | 81 | 100% / 1.6% | 100% / 1.5% | 65.4% / 6.4% |
| black | 143 | 100% / 2.1% | 100% / 1.9% | 72.7% / 4.6% |
| celery | 113 | 99.1% / 1.2% | 99.1% / 1.2% | 71.7% / 1.8% |
| pydantic | 60 | 100% / 1.3% | 100% / 1.3% | 90.0% / 1.6% |
| scrapy | 211 | 99.1% / 2.5% | 99.1% / 2.5% | 87.7% / 8.0% |
| Drizzle | 344 | 98.5% / 5.0% | 98.5% / 4.9% | 71.5% / 12.9% |
| MobX | 329 | 99.7% / 6.9% | 99.7% / 7.1% | 92.7% / 23.9% |
| RxJS | 313 | 100% / 1.1% | 100% / 1.1% | 91.7% / 9.6% |
| Socket.IO | 80 | 88.8% / 1.7% | 88.8% / 1.7% | 90.0% / 18.5% |
| TypeORM | 162 | 100% / 1.1% | 100% / 1.3% | 95.7% / 5.3% |

Drizzle has only 585 first-parent commits, so it has fewer checks. Socket.IO
yielded claims from only 5 of its 8 starting commits.

### Where Cogni does worse

- Socket.IO catch rate is slightly below text search.
- On set 1, on Python `raises` and `raises-when` claims it raises more false alarms than
  text search (5.0% and 3.9% against 3.7% and 3.4%), while catching all outdated
  ones where text search catches about half.

### What each feature buys

- **Following moved code** cuts TypeScript false alarms from 9.5% to 2.9%, and
  costs a little catch rate (99.6% to 98.8%).
- **Condition tracking** lifts catches (92.8% to 99.5% Python, 94.5% to 98.8%
  TypeScript) for about half a point more false alarms.
- **Constant tracking** barely shows on these projects: facts that depend on a
  constant defined elsewhere were rare (7 outdated Python cases, 2 TypeScript).

## Results: version 3 on a second set of unseen projects

Version 3 follows constants a little further (base classes, `from m import *`,
`import pkg.mod`, unpacked assignments, TypeScript `export * from`) and treats a
raise inside `contextlib.suppress` as caught. It was frozen, the projects were named,
and then each was run once with version 3 and with the previous version
(`bench/results/unseen2-*`; rows are gzipped).

**Version 3 and version 2 gave the same verdict on all 36,665 checks of set 2** (110,000
rows over three citation widths). The same rerun on set 1 also showed no difference,
but its rows were not kept. So these changes are neither a gain nor a cost on real history. They
matter only in the rare cases where a note depends on such a constant.

Exact citations (caught / false alarms / warnings that were right), with 95%
intervals from resampling projects and starting commits:

| | Python | TypeScript |
|---|---|---|
| checks (outdated) | 21,900 (558) | 14,765 (1,044) |
| **Cogni** | **96.4%** / **1.6%** / 61% | **99.6%** / **1.5%** / 83% |
| interval | 92.0 to 99.8% / 0.9 to 2.6% | 99.1 to 100% / 1.2 to 1.9% |
| search for the cited text | 83.3% / 5.4% / 29% | 89.5% / 4.5% / 60% |
| the same, following moved files | 79.2% / 3.8% / 35% | 84.2% / 3.4% / 65% |

| Citation | Python Cogni | Python text search | TypeScript Cogni | TypeScript text search |
|---|---|---|---|---|
| three extra lines each side | 94.8% / 5.7% | 97.5% / 11.6% | 99.8% / 6.4% | 96.0% / 12.4% |
| whole function or class | 95.0% / 15.2% | 97.5% / 22.7% | 99.7% / 13.3% | 99.2% / 20.5% |

By project (exact): Python caught 100% on Pillow and Django REST framework, 99.5%
on pytest, 91.3% on Sphinx and 90.4% on FastAPI; TypeScript 98.6% on vitest and
99.8 to 100% elsewhere (Svelte rests on only 157 checks, 44 outdated). False alarms were 0.9 to 2.7% (Python) and 1.1 to 4.4%
(TypeScript). Cogni missed 20 Python and 4 TypeScript outdated memories in total,
spread over every kind of claim. Listing them afterwards (no detector change): all
10 on Sphinx are at the 400-commit horizon in one file, `sphinx/domains/cpp.py`
(a large file that was later reorganised), and all 9 on FastAPI are in `docs_src/`,
the tutorial example files, which are near-copies of each other. In both cases the
cause was not established, and either the detector or the answer key could be wrong.
Set 2 is easier for TypeScript and harder for Python than set 1 (99.5% caught),
which is a reminder of how much the choice of projects matters.

## Version 4 on the development projects

Version 4 (see `docs/HOW_IT_WORKS.md`) catches a parameter becoming keyword-only or
positional-only, `async for` / `async with` swapped for the plain form, a def replaced by a
later def of the same name, and TypeScript `const` becoming `let` or `var`. It was
measured only on the development projects (click, requests, jinja; hono, zod, tRPC), against
version 3 (commit 8b26299), with the default settings of `stalebench.py` and
`stalebench_ts.py`, one run at a time. Tables: `bench/results/dev-v3-vs-v4.md`;
details and the frozen description: [`bench/PREREGISTRATION-v4.md`](../bench/PREREGISTRATION-v4.md).

**Version 3 and version 4 gave the same verdict for Cogni on every one of the 36,975
Python and 39,342 TypeScript checks.** Exact citations, caught / false alarms:
Python 100.0% / 3.46% both; TypeScript 99.2% / 2.51% both. So what the benchmark shows is
that the changes cost nothing on these projects. It does not show that they help. None of
the four changes occurred in the Python claims, and a scan of the last 1,400 to 1,500
commits of each Python project found no parameter kind change, no `for` / `async for`
swap and no def newly replaced by a later one outside a test file. The one TypeScript
`const` to `let` change in the replay was in a claim that Cogni already flagged.
The evidence for version 4 is `tests/test_v4.py`: its 16 cases that expect a flag fail on
version 3 and pass on version 4, and its controls (changes that must stay quiet) pass on both.

**Three correctness fixes before the freeze** (a `raise` that a handler may swallow, JSX
comment children, the hash-field check; see `docs/HOW_IT_WORKS.md`) were replayed against
version 4 as first written (commit f8e5b59). Python: 2 of 36,975 Cogni verdicts changed,
both from flagged to not flagged on memories the answer key calls still true, so exact
false alarms went from 3.46% to 3.44% and 1,149 of 1,149 outdated memories are still
caught. TypeScript: no verdict changed in 39,342 rows. The benchmark never edits the
message of a swallowed `raise` or adds a JSX comment, so it shows no benefit; the evidence
is `tests/test_v5.py`. Tables: `bench/results/dev-v4-before-after-fixes.md`.

Following lowercase module variables that are assigned once was also built and replayed,
and removed. Against version 3 it added 2 flagged memories at exact citations (3.46% to
3.48% false alarms), and 23 over the three citation widths (padded 10.96% to 11.05%, whole
symbol 25.73% to 25.83%), all of them memories the answer key calls still true and none
that it calls outdated. Within the 0.3-point limit set beforehand, but with nothing caught
on these projects, so it was dropped.

## Version 4 on a third set of unseen projects (set 3)

Version 4 was frozen at the commit named in [`bench/PREREGISTRATION-v4.md`](../bench/PREREGISTRATION-v4.md),
the ten projects and the hypotheses were written in
[`bench/PREREGISTRATION-v4-set3.md`](../bench/PREREGISTRATION-v4-set3.md) (what can and cannot be
checked about the order of events is in [the section above](#what-can-be-checked-about-the-pre-registrations)).
According to the author, each project was cloned only after that plan was committed and pushed
(full history, head set to the newest
first-parent commit dated on or before 2026-12-12 23:59 UTC) and run once with version 4 and
once with version 3 (commit 2e40551), one project at a time. Nothing was changed after the
results were seen. Full tables, per-kind and per-project results and the list of checks where
the versions differ: `bench/results/set3.md`; per-project output and logs: `bench/results/set3/`;
rows (gzipped): `bench/results/set3-*.rows.jsonl.gz`. Script: `bench/set3_report.py`.

Exact citations, pooled, with 95% intervals (resampling project and starting commit):

| | Checks (outdated) | Caught | False alarms | Precision | Text search: caught / false alarms |
|---|---|---|---|---|---|
| Python, v4 | 21,943 (767) | 99.1% [97.9, 99.9] | 1.2% [0.9, 1.5] | 75% | 82.0% / 2.6% |
| TypeScript, v4 | 20,447 (1,431) | 98.1% [96.4, 99.4] | 2.5% [1.8, 3.4] | 74% | 91.1% / 9.0% |

Version 3 gave the same pooled numbers (Python 99.1% / 1.2%, TypeScript 98.1% / 2.5%).
Padded citations (three extra lines each side): Python 99.2% / 4.6%, TypeScript 98.5% / 7.8%.
Whole-symbol citations: Python 99.1% / 14.7%, TypeScript 99.0% / 18.3%.

**All of H1 to H7 were met** (point estimates): H1 Python caught at least 95%, H2 Python false
alarms at most 3.0%, H3 TypeScript caught at least 96%, H4 TypeScript false alarms at most 4.0%,
H5 more caught and fewer false alarms than searching for the cited text in each language, H6 v4 not worse
than v3, H7 few verdicts move.

**Version 3 and version 4 differ on 2 of 21,943 Python checks and 0 of 20,447 TypeScript
checks at exact width.** Both Python cases are in poetry, kind `default`, memories the
answer key calls still true that version 4 flags and version 3 does not: two new false alarms,
and no catch gained. Over the three widths 5 of 127,170 rows differ in total (listed in
`bench/results/set3.md`; the 3 TypeScript ones are padded or whole-symbol, two flag a
still-true memory that version 3 did not, one the reverse). So on real history version 4 is,
as on the development projects, neither a gain nor a cost worth measuring. Its changes are
there because they are correct, and the tests show it.

Things to read before trusting the numbers:
- Each project is one project. Per project at exact width: caught ranges from 89.3% (Prefect)
  to 100%, false alarms from 0.3% to 3.8%. Prefect has only 28 outdated memories, so its
  catch rate rests on 3 misses. React Router caught 94.8%. No project fell below the
  pre-registered outlier lines (caught under 85%, false alarms over 6%, under 100 checks).
- By kind (exploratory), TypeScript `constant` caught 93.4% and `method` 95.2%; Python `method`
  96.1%. TypeScript `calls` has 7.9% false alarms.
- The three sets of ten give a spread of 3 points in Python caught (96.4%, 99.5%, 99.1%) on
  different projects. Set 3 is not evidence that the earlier numbers were low.
- The answer key and its limits are as described under "How far to trust the answer key".
  Mature, popular libraries only; generated citations; no agent in the loop.

## Rename following on the development projects (not a result)

Cogni now follows a renamed function, class, method or class member, a module constant that moved
to another module and is imported back, and a file that git moved (how: [HOW_IT_WORKS](HOW_IT_WORKS.md#renamed-and-moved-code)).
It was designed and its thresholds were chosen on the development projects (click, requests,
jinja; hono, zod, tRPC) and has not been run on any unseen project. The tables and rows are in
`bench/results/rename-dev.md`; `python bench/rename_report.py ROWS` rebuilds them. Every row was
checked with the detector as it was (`cogni-no-renames`, identical to the unmodified detector on
all 41,400 Python and 39,342 TypeScript rows (the Python run includes the `signature` claims added with the whole-parameter-list check)) and as it is now.

Exact citations, strict key (a claim about `get` is false once `get` has another name):

| | Python caught | Python false alarms | TypeScript caught | TypeScript false alarms |
|---|---|---|---|---|
| before | 100.0% (1302/1302) | 3.44% (430/12,498) | 99.16% (826/833) | 2.51% (308/12,281) |
| after | 97.39% (1268/1302) | 3.41% (426/12,498) | 98.68% (822/833) | 2.13% (262/12,281) |

- **The catch rate fell, by construction.** Under the strict key a followed rename is a missed
  outdated memory: 34 of 1,302 Python and 4 of 833 TypeScript rows at exact width. The two
  rename-aware keys written for this change (an identical syntax tree under another name; a
  definition that reads line by line like the old one, or for TypeScript has the same compiler
  facts) agree on only a few of them. In Python the line-similar key confirms none of the 54 rows followed by
  rename over all citation widths, and the pure-rename key 3 (6 of the 54 are called still true by
  the strict key itself); in TypeScript 23
  of 46. So most followed Python rows are **not independently confirmed as renames**. They are
  mostly click folding `BaseCommand` into `Command` (13) and `MultiCommand` into `Group` (23) (a
  class folded into an existing class is followed when most of its facts are there), plus a few
  method, nested-function and member renames (`input` to `bytes_input`, `slots` to `__slots__`). The key's own check says the claim still holds at the place Cogni
  named in all 54 Python and all 46 TypeScript rows, but that is weak evidence that the place
  is the right one.
- **OUTDATED turned into trusted, over all citation widths:** Python 56 rows (50 `rename`, 4
  `git+rename`, 2 `git` where git's list picked the right file), TypeScript 46 by rename and 82 because git knew a file had moved (those 82 are
  rows the strict key calls still true; they are the TypeScript false-alarm drop above, and
  they come from handing git's own rename list to the detector, as `WorkTree` does from
  `git log -M`, not from following a rename). No row went the other way.
- A followed rename that keeps the memory OUTDATED because the cited fact changed is also
  named in the answer: 52 Python and 16 TypeScript rows over all widths (all of them stale by
  the strict key too, so catching them is unchanged).
- A constant imported back was followed in no row, and nothing was measured for it beyond the
  unit tests.
- An earlier version of the rules followed 130 Python rows and was changed on these results: it
  followed a method into another class (`LoopContext.loop` into `LoopContextBase.loop`, which
  makes "LoopContext defines loop" untrue) and renames to a private name (`OptionParser` to
  `_OptionParser`, `Hono.handleError` to `#handleError`), and it matched a memory that cites
  only a `def` line. Those are now not followed. That is tuning on the development projects.
- **With the whole-parameter-list check.** A renamed function whose parameter list changed is not
  reported MOVED when the citation shows the whole list: the signature check runs on the new
  name and the memory is OUTDATED with `params` named (`tests/test_renames.py`). On the
  `signature` claim kind (exact width, Python) the catch before and after is 143/143 and
  139/143 under the strict key; the four rows are renames where the parameter list is the same,
  which the key calls stale because the old name is gone. False alarms on that kind: 3 of 1,332
  before and after.

## JavaScript on the development projects (not a result)

JavaScript is parsed (`src/cogni/typescript.py` with `js=True`, detector level 6). It has been
replayed only on two libraries that appear in no earlier set and no pre-registration:
expressjs/express and axios/axios (development projects, cloned at 43fca52d28a4 and
26fd9fd43a0c). Everything the detector does for JavaScript was tuned on them, so these are
**development numbers, not results**, and say nothing about unseen JavaScript. A pre-registered
unseen JavaScript set has not been run.

The answer key is `bench/js_truth.js`: the TypeScript compiler API reading each file as
JavaScript (`ScriptKind.JSX`), the same approach as `ts_truth.js` (it is a copy of it with
CommonJS added: `module.exports`, `exports.x`, `Foo.prototype.m = function`, `require`
destructuring as imports, UPPER_CASE `var` as constants). It shares no code and no parser with
Cogni. `bench/stalebench_js.py` replays history exactly like the TypeScript replay (8 start
points in the second half of history, jumps of 25, 100 and 400 first-parent commits, 25 claims
per kind, three citation widths). Tests, examples, benchmarks, `bin`, minified, bundled and
config files are left out. The key is itself tested (`tests/test_js_truth.py`, skipped without
Node and `typescript`).

Exact citations, seed 0, 4,286 checks of which 415 are outdated (the rows are not independent,
because the same claim is checked at several jumps). "Before" is the same replay with the code
before JavaScript was parsed (matched as text with the line before it):

| Method | Outdated caught | True wrongly flagged |
|---|---|---|
| **Cogni, level 6** | 415 of 415 (100%) | 184 of 3,871 (4.8%) |
| Cogni before JavaScript was parsed (text) | 386 of 415 (93.0%) | 277 of 3,871 (7.2%) |
| search for the cited text | 88.7% | 6.8% |
| the file's hash | 100% | 61.7% |

A second seed gave 446 of 446 and 4.7% (before: 93.7% and 7.4%). Three extra lines each side:
100% caught, 11.4% false alarms (before 97.3% and 18.5%). The whole function: 100%, 25.5%
(before 100% and 34.7%). By project, true memories wrongly flagged: axios 74 of 2,871 (2.6%),
express 110 of 1,000 (11.0%). Express's replayed history is its 2010 to 2014 code, which was
rewritten constantly. In the warnings read by hand (not all of them), the cited call or `throw`
had a changed surrounding condition or changed arguments while the answer key's narrower claim (the callee, the
exception class) still holds; compare the same pattern in the TypeScript tables. Per claim
kind (seed 0, exact, both projects): calls 11.1%, raises 7.2%, raises-when 4.3%, param 2.8%,
method 0.7%, constant 0.0%. Rows and scores: `bench/results/js-dev.rows.jsonl.gz`,
`bench/results/js-dev.json`, `bench/results/js-dev.md`.

Read these with their limits. The detector was tuned on these two projects: before the final
form, constants had 2.2% false alarms and `export default {...}` was one expression. The 100% is
partly built in (the claim is about code the citation covers, so a changed citation nearly
always means a changed claim). Two projects is a small sample, and both are old, mature libraries.
TypeScript behaviour is unchanged: replays of hono, zod and tRPC (3 start points, jumps 25 and
100, 15 claims per kind) gave identical rows before and after the change.

A check with no answer key (`bench/js_invariants.py`, which needs Node): all 399 files of the
two projects were re-emitted by the TypeScript printer (new layout, comments and JSDoc dropped),
and 9,574 random one-line citations made on the originals were all still verified. Cogni's own
check is the only judge, so this shows that layout and comments do not matter, not that the
facts are the right ones.

## Go on the development projects (not a result)

Go support (`src/cogni/golang.py`, optional `cogni-memory[go]`) has been replayed only on three Go
libraries that appear in no earlier set and no pre-registration: spf13/cobra, gorilla/mux and
go-chi/chi (development projects). Everything the detector does for Go was tuned on them, so
these numbers are **development numbers, not results**, and say nothing about unseen Go code.
A pre-registered unseen Go set has not been run.

The answer key is written in Go (`bench/go_truth/main.go`: go/parser, go/ast, go/scanner and
nothing else) and shares no code and no parser with Cogni, which reads Go with tree-sitter.
`bench/stalebench_go.py` replays git history exactly like the Python and TypeScript replays
(8 start points in the second half of history, jumps of 25, 100 and 400 first-parent commits,
25 claims per kind, three citation widths, seed 0). Test files, `vendor`, `testdata`, examples
and generated files are left out. The claim kinds are listed at the top of
`bench/stalebench_go.py`: constants and `var`s with literal values (iota groups and typed
constants), struct fields (name, type, tag), interface methods, receivers, parameters
(variadic too), results, `if cond { exit }` guards, the same guard when the condition reads a
named constant (same package or an imported package of the same repository), `panic`,
`os.Exit` and `log.Fatal` calls, `return` statements, `case` clauses and the first call of a
statement.

Exact citations, 9,102 checks of which 530 are outdated (5,364 distinct claims; the rows are
not independent, because the same claim is checked at several jumps):

| Method | Outdated caught | True wrongly flagged |
|---|---|---|
| **Cogni** | 530 of 530 (100%) | 121 of 8,572 (1.4%) |
| search for the cited text | 85.8% | 1.3% |
| the same, following moved files | 85.5% | 1.0% |

By project, true memories wrongly flagged: mux 47 of 1,734 (2.7%), chi 42 of 3,510 (1.2%),
cobra 32 of 3,328 (1.0%). Three extra lines each side of the cited code: 100% caught, 6.0%
false alarms. The whole function or type: 100% caught, 13.3% false alarms. Per claim kind
(full tables in `bench/results/go-dev.md`): `calls` 5.8% false alarms (the claim is only the
callee, the citation is the whole statement), `guard-const` 12.3% (13 outdated of 94; the
claim holds the nearest condition, Cogni also watches the enclosing ones), every other kind
at most 3.0%. The raw rows are `bench/results/go-dev.rows.jsonl.gz`.

Read these with their limits. The detector was changed after the first replay on these same
projects; the first run caught 98.5% and wrongly flagged 1.5%. Two of the changes came from
it, and both concern what Go lets one write in two ways: a `var` that becomes a `const` with
the same value is not a change (the reverse is), and `interface{}` and `any` are one type. A
third, an embedded `*Base` that was read as `Base`, was a bug found by a test. The 100% is
partly built in (limit 2 below): a claim is about code the citation covers, so a changed
citation nearly always means a changed claim. Only 395 of the 5,364 distinct claims ever
become outdated. Three libraries is a small and similar sample (all are mature and use the
standard library heavily).

Two further checks use no answer key (`python bench/go_invariants.py reformat|mutate DIR...`,
output in `bench/results/go-invariants.txt`). Every file is written again three ways
(go/printer raw format; every token on one line; a new line after every token Go allows one
after; comments dropped): 2,124 random citations in 80 files of the development projects and
9,616 in 346 files of the Go standard library (`net` and `go`, not a development project) were
all still verified. One token of a cited line is changed (a number, `==`, `<`, `&&`, a string,
`nil`, a type): 1,739 of 1,739 citations in the development projects were no longer verified.
Cogni's own check of the same file is the only judge in both, so they show that layout does
not matter and that a one-token change is seen, not that the facts are the right ones.

## Version 1 and version 2

An adversarial review of version 1 wrote small programs where it said VERIFIED for
a claim that had become false: a new `if` around the cited statement, a removed
lock, a changed limit in the condition above a `raise`, constants read as
`self.X`, swapped parameters, a removed TypeScript decorator, and more. It also
found formatter changes that raised false alarms. Version 2 fixes most of them,
with tests in `tests/test_adversarial.py`; the rest are listed under limits.

**StaleBench does not see the difference.** Versions 1 and 2 score almost the same
above. Those situations are rare among sampled
claims in real history. The evidence for version 2 is the test cases, and the
benchmark's contribution is showing the fixes did not add noise.

### Cautions

An adversarial review found that removing an `if not admin: raise` above a cited
statement left the memory VERIFIED. Flagging it would raise false alarms for claims
that are still true, so it became a caution instead: the memory stays verified and
the answer names the early check that changed. Replaying history, the caution
appeared on this share of verified memories (`bench/results/caution-*.txt`):

| Projects | Exact citations | Whole function or class |
|---|---|---|
| Python, development | 1.0% | 0.6% |
| TypeScript, development | 0.9% | 0.7% |
| Python, unseen | 0.5% | 0.7% |
| TypeScript, unseen | 0.3% | 0.2% |

Five further kinds of caution (unconditional exit above the statement, a `try` that
swallows errors, reordered decorators or base classes, changed class options or
`implements`) were added later and measured on the development projects only, with
`bench/caution_rate.py`, never on an unseen project. Exact citations: Python (click,
requests, jinja) 0.95% before and 1.07% after; TypeScript (hono, zod, trpc) 0.88%
before and after. Replaying the same history with the old and the new detector gave
identical statuses on every one of about 76,000 replayed memories.

For claims about a statement (calls, raises) it was 0.5 to 2% on unseen projects and up to 3.6% on development ones. The unseen projects were
run once, after the feature was written. The number of memories flagged outdated
is identical to the frozen run, so the table above still applies. Whether a
caution is *useful* to an agent has not been measured.

### Earlier results (version 1, on its own test sets)

An earlier run on seven Python projects (`bench/results/second.*`) caught 99.8%
with 3.5% false alarms (text search 88.6% and 13.9%). The two later sets:

| Set | First run | After answer-key fixes | After also removing leftover test code |
|---|---|---|---|
| Python, 6 projects | 97.0% / 2.5% | 97.2% / 2.5% | 97.0% / 2.6% (text search 96.4% / 9.4%) |
| TypeScript, 5 projects | 98.1% / 1.1% | 98.3% / 1.1% | 99.0% / 1.1% (text search 69.9% / 1.9%) |

Answer-key bugs found along the way: `u''` and `''` counted as different values; a
call in a `with` header was missed; code moved into `src/` was given up as lost;
methods named `constructor` or `toString` collided with JavaScript built-ins;
`x as T` and `10_000` counted as changes. Some project test folders
(`testsuite/`, `t/`, `integration/`, `sample/`) were being treated as library code.

## How far to trust the answer key

The readers below were AI agents that were not told what the key or Cogni had said.
Their verdict files are not included in the repository.

- One read 41 claims from the version 1 TypeScript test set. In all 26 sampled
  false alarms (Cogni flagged, the key said still true) it agreed with the key. In
  7 "misses" (the key said outdated, Cogni did not flag) it judged 6 still true,
  some because of answer-key bugs. The other 8 were controls where Cogni and the
  key agreed: it confirmed all 4 "still true", but only 1 of 4 "outdated" (2 it
  called true, 1 unsure).
- A second judged 56 claims for the agent experiment. It confirmed all
  28 the key called true. Of those the key called outdated, it agreed on 10 of 14
  Python claims (4 unsure) and 6 of 14 TypeScript claims (3 still true, 5 unsure).
- So "outdated" is the soft label, especially in TypeScript: after a rename or
  refactor, whether a note is still true is often a judgement call. Catch rates
  are measured against a key that is strict about names.
- Disagreements on the version 2 projects have not been checked by anyone.
- The same author (with an AI assistant) wrote the detector and both keys, so they
  share one idea of what a fact is. The keys use different parsers from the
  detector for TypeScript, and separate code for Python.

## Limits

1. **Structural claims only.** "This function is thread-safe" cannot be checked
   this way and is not measured.
2. **High catch rates are partly built in.** If the cited statement is unchanged, a
   fact read from it is usually still true.
3. **Mature open-source library code only.**
4. **Citations are generated, not written by an agent.** Real agents will cite less
   precisely, which is why the width table exists.
5. **No benefit to agents shown.** See the [pilot](../bench/agents/RESULTS.md): no measurable
   difference, and one agent given the label "the cited code is gone" after a rename took it at
   its word and answered wrongly, so a label can mislead. The larger pre-registered study is
   being redesigned after its calibration failed (the model remembered famous libraries;
   `bench/agents/v3/PLAN-v3.md`, section 12); nothing in `bench/agents/v3/` has been run on agents.
6. **The numbers above are not for the shipped detector.** Sets 1, 2 and 3 were run with
   detector versions 2, 3 and 4 (level 5). The shipped detector is level 6 and has not been run
   on an unseen set; set 4 is pre-registered and pending.

## Known wrong answers in the detector

Says VERIFIED although the claim may be false:

- a check above the cited line changed, removed or added (`if not admin: raise`).
  This is reported as a caution, not as outdated
- statements reordered; a value reassigned or overridden, including by a local
  with the same name as a constant
- a statement added inside cited code, or a parameter added beside cited ones when the
  citation does not show the whole parameter list (Python; since the whole-list check, which
  the numbers in this file predate)
- TypeScript `export`, `private` or `static` changed
- a decorator added when only a parameter was cited
- a type annotation changed outside a TypeScript interface or type alias
- a helper function's behaviour changed
- a constant that is not followed: reached through a TypeScript path alias, an
  enum member, a base class in another package, or shadowed by a local variable
  added above the cited line; a lowercase Python module variable (tried in version 4 and
  removed, see above)
- a later `def` that replaces the cited one when the first one is decorated, or the
  second builds on it; base classes reordered (a caution only); TypeScript `let` and
  `var` told apart, or `let` becoming `const`
- an import redirected to a module outside the repository
- a `raise` swallowed in a way other than `try/except` or `contextlib.suppress`
- deleted code with an identical copy elsewhere, reported as moved (not changed by rename
  following: the old copy cannot be told from the new one without history)
- a rename or a fold into an existing class that is followed although the note was about the
  old name (a note that says "`MultiCommand` is a class" is shown as VERIFIED (the code was
  renamed) with `MultiCommand -> Group` named; the label says the note may use the old name)
- a class folded into an existing class, reported as a rename

Says OUTDATED although still true:

- a renamed function that otherwise does the same, when it is not followed (see below). Followed
  now: a rename inside the same file, or the file git moved, where one candidate has the same
  shape. Not followed: a rename together with a move to another class or another file that git
  did not move; a rename to a private name; a rename whose body also changed a lot; two equal
  candidates; a memory that cites only the `def` line; a renamed parameter, module-level
  constant or lowercase variable. Go uses the same rules but they were not tested there
- unrelated additions to a cited object literal, store or import list
- a constant moved to another module and imported back, when the constant itself
  was cited: followed when every cited fact is a module constant that the file now imports,
  unmeasured on real history
- a dataclass field without a default whose type changed (with a default, a type
  change stays VERIFIED)

## Reproduce

Each result file records the exact commit of every project under `config.heads`.
The unseen-project tables can be recomputed from the included rows:

```bash
python bench/report.py bench/results/unseen-py-v2.rows.jsonl.gz
```

```bash
git clone https://github.com/aio-libs/aiohttp.git   # and the others, at those commits
python bench/stalebench.py aiohttp pydantic scrapy celery black --out results.json
python bench/report.py results.rows.jsonl      # add --chart to redraw the figure
```

For JavaScript (needs Node and `npm install --no-save typescript@5`; development replay, not an unseen set):

```bash
git clone https://github.com/expressjs/express && git clone https://github.com/axios/axios
NODE_PATH=node_modules python bench/stalebench_js.py express axios --out results-js.json
NODE_PATH=node_modules python bench/js_invariants.py express axios
```

For Go (needs the Go toolchain on PATH and `pip install 'cogni-memory[go]'`; this is the
development replay, not an unseen set):

```bash
git clone https://github.com/spf13/cobra && git clone https://github.com/gorilla/mux \
    && git clone https://github.com/go-chi/chi
python bench/stalebench_go.py mux chi cobra --out results-go.json
```

For TypeScript (needs Node and `npm install --no-save typescript@5`):

```bash
git clone https://github.com/typeorm/typeorm.git    # and the others
NODE_PATH=node_modules python bench/stalebench_ts.py typeorm drizzle-orm rxjs mobx socket.io \
    --out results-ts.json
```

Sampling is seeded.
