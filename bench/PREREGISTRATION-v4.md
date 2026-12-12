# Detector v4: what changed, and what it did on the development projects

Everything below was measured on the development projects only (Python: click, requests,
jinja; TypeScript: hono, zod, trpc). No other project was run, read or used to choose
what to keep. The list of unseen projects, the run plan and the comparison commit for a
test on them are added to this file in a separate commit, before any of them is cloned.

## Detector v4 (frozen)

The detector is frozen at commit 3b6e056 (the commit before this file). The comparison is
version 3, commit 8b26299. Version 4 changes only how facts are named
and which are recorded; it adds no new kind of verdict, and the cautions are unchanged.

### What was changed, and kept

| | Change | Where |
|---|---|---|
| a | A parameter is `param` (either way), `posonly` (before `/`) or `kwonly` (after `*`). `def f(a, b=1)` becoming `def f(a, *, b=1)` is a change to `b`, in either direction. | `evidence._params`, key `kwonly b=...` |
| c | A plain `def m` followed in the same block by another `def m` has its facts set aside (`Parsed.shadowed`), so they no longer count as present. Excluded: a first def with a decorator other than `staticmethod`, `classmethod`, `property`, `abstractmethod`, `cached_property`; a second def whose decorators mention the name (`@m.setter`, `@m.register`); a name read between the two; names made only of underscores; defs in different branches or blocks. | `evidence._replaced` |
| e | TypeScript `const x = value` also records `const x` (first line only). Going from `const` to `let` or `var` loses it; the other way loses nothing. Not for values that are functions or classes. The fact lives in the object's own scope when the value is an object literal, and is left out of `shape_of` and `symbol_ast_form`. | `typescript.declarator`, `evidence.DECLARED` |
| f | `async for` and `async with` have their own keys, and count as the same soft guards that `for` and `with` were. | `evidence._Collector.statement`, `detectors._still_runs` |

### Backward compatibility

Anchors carry `detector` (4 for anchors written by this version). An anchor without it
(version 3 and earlier, read as 0) is compared against the current tree as version 3
described it (`evidence.as_written_before_v4`: all parameters `param`, `async for` as
`for`, replaced defs counted). `tests/data/v3_project` holds eleven memories written by the
version 3 code; `tests/test_v4.py` loads and checks them: all verified, no cautions, still
catching a changed default, and unaffected by comment and spacing edits. The version 3
memories do not get the new checks until they are saved again. A version 4 memory read by
version 3 is not supported.

### Looked at and left alone

- **(b) Base-class order** stays a caution. In the replay no verified check carried a
  reordering caution, and a scan of the last 1,394 / 1,500 / 1,500 first-parent commits of
  click / requests / jinja found 0 reorderings of the same set of bases (182 other base-class
  changes, which are already facts). With no real case, nothing argues for promoting it.
- **(d) Lowercase module variables** (Python follows only `UPPER_CASE`; TypeScript follows
  any). Built: names assigned exactly once by a top-level `name = value`, not rebound
  anywhere (import, `def`, `for`, `with`, `except`, `+=`, a branch of `if` or `try`,
  `global`), and not shadowed by a parameter, a local or a comprehension variable where the
  cited code reads them. Dropped, because:

  | Python dev, Cogni | v3 | with (d) | change |
  |---|---|---|---|
  | exact, caught / false alarms | 100.0% / 3.463% | 100.0% / 3.481% | +0.018 points |
  | padded | 100.0% / 10.961% | 100.0% / 11.051% | +0.089 |
  | whole-symbol | 100.0% / 25.734% | 100.0% / 25.832% | +0.098 |

  Within the 0.3-point limit, but it flagged 23 more memories (2 + 10 + 11 over the three
  citation widths), every one still true by the answer key, and caught no more outdated ones
  (all 1,149 were already caught). The 23 came from five variables: `_codes` in requests,
  `bc_version` and `bc_magic`, `pattern`, `missing` in jinja, `visible_prompt_func` in click.
  Reading them, the variable did change, but the cited claim (a call, a `raise`, a base class)
  did not. Nothing caught, so nothing to set against the cost, and the code and its tests
  were removed. The row-level run is not kept; this table is its record.

### Dev numbers, version 3 against version 4

Cogni, default settings (8 starting commits, horizons 25, 100, 400, 25 claims per kind,
seed 0). Full tables: `bench/results/dev-v3-vs-v4.md`; scores: `bench/results/dev-v{3,4}-{py,ts}.json`.

| | checks (outdated) | exact | padded | whole-symbol |
|---|---|---|---|---|
| Python v3, caught / false alarms | 12,325 (1,149) | 100.0% / 3.46% | 100.0% / 10.96% | 100.0% / 25.73% |
| Python v4 | the same | 100.0% / 3.46% | 100.0% / 10.96% | 100.0% / 25.73% |
| TypeScript v3 | 13,114 (833) | 99.16% / 2.51% | 99.16% / 6.41% | 99.16% / 14.67% |
| TypeScript v4 | the same | 99.16% / 2.51% | 99.16% / 6.41% | 99.16% / 14.67% |

Memories flagged outdated at exact citations, per claim kind (identical in v3 and v4):

| Python | base | calls | constant | default | indirect-default | method | param | raises | raises-when | all |
|---|---|---|---|---|---|---|---|---|---|---|
| flagged | 156 | 216 | 248 | 100 | 9 | 93 | 132 | 312 | 270 | 1,536 |

| TypeScript | base | calls | constant | default | field | indirect-default | method | param | raises | raises-when | all |
|---|---|---|---|---|---|---|---|---|---|---|---|
| flagged | 119 | 189 | 121 | 55 | 129 | 3 | 100 | 68 | 154 | 196 | 1,134 |

No Cogni verdict changed on any of the 36,975 Python or 39,342 TypeScript rows. In the
text-search and hash baselines no row changed either. The four TypeScript rows where the
`cogni-no-guards` control differs are a `const` that became `let`, in a claim the full
detector already flagged for another reason.

**What this does and does not show.** It shows that the four changes cost nothing on these
projects. It does not show they help: none of the Python changes occurred in the sampled
claims. A scan of the same projects' recent history (last 1,394 / 1,500 / 1,500 first-parent
commits; 4,098 changed Python files compared before and after) found no parameter kind change,
no `for` to `async for` or `with` to `async with` change, and one def newly replaced by a
later one (a duplicated test name in jinja's own test suite). For TypeScript the replay had
one `const` to `let` in a claim already flagged. The evidence that the changes work is
`tests/test_v4.py` (58 cases, of which the 16 that expect a flag fail on version 3 and pass
on version 4, and all controls pass on both), not the benchmark.

**A mistake found and fixed on the way.** The first version of (e) put the `const` fact at
module level for object literals, and in the move fingerprint. On TypeScript it turned 4
rows (a moved object literal, and a function whose fingerprint fell under the 0.4 resemblance
threshold) into false alarms. Both are fixed and have tests; the TypeScript numbers above are
from the fixed detector. The bug was found on these projects, so the zero-change result on
them is not independent of the fix.

### Rules for any later run

- No detector change after seeing results from projects that were not used here.
- A project that cannot be run is reported as such, not replaced.
- Version 3 and version 4 are run with the same settings and the same answer keys, one run
  at a time, and both results are reported whatever they are.
