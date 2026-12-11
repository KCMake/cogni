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
   the same name.
5. **Detectors** receive only the citation recorded at step 2, never the claim.

The ground-truth code in `bench/stalebench.py` does not import Cogni's parser, so
the method being graded does not also write the answer key.

| Claim kind | Example | Cited |
|---|---|---|
| default | `get` parameter `retries` defaults to `3` | the parameter |
| indirect-default | `timeout` defaults to `30` via `TIMEOUT` | the parameter |
| param | `get` accepts `verify` | the parameter |
| constant | `Client.scheme` is `'https'` | the assignment |
| method | `Client` defines `close` | the `def` line |
| base | `Client` subclasses `Base` | the base name |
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
| cogni | a cited fact, its condition, or a constant it reads is gone |
| cogni-no-* | control: Cogni with one feature switched off |

These are minimal implementations of each idea, written for this comparison. They
are **not** the existing tools that use similar ideas, which may do more.

## Which projects were used for what

This matters because a method tuned on the same data it is scored on looks better
than it is.

| Set | Projects | Role |
|---|---|---|
| Development | click, requests, jinja | designing and debugging the method |
| Second | flask, httpx, rich, urllib3, starlette, attrs, marshmallow | first held-out test; a later design change (condition tracking) means it is no longer unseen |
| Final | werkzeug, tqdm, uvicorn, kombu, loguru, poetry-core | not run until the method was frozen |

The method was frozen at commit `0114369` and then run once on the final set,
scoring 97.0% caught and 2.5% false alarms (`bench/results/final-frozen.md`).

### Bugs found in the answer key

Reading disagreements on the **development** projects later showed three cases
where the benchmark itself was wrong:

1. `u''` and `''` counted as different values, so dropping Python 2 prefixes
   "falsified" true facts.
2. A call in a `with` header (`with open(p) as f:`) was not seen as a call.
3. Code moved into `src/` and heavily edited, with a namesake elsewhere, was
   given up as lost.

All three are fixed and tested (`tests/test_stalebench.py`). The detector was not
changed for this. The frozen detector, regraded with the corrected key, scores
**97.2% caught, 2.5% false alarms** (`bench/results/final-frozen-regraded.md`).
The current detector, which has two later fixes (a false "moved" match found
while reading final-set misses, and version-independent comparison), scores the
same (`bench/results/final-after-fix.md`).

The audit read a sample of disagreements, not all of them, so other errors in the
key may remain.

## Results, final set, current version

Exact citations, 20,241 checks, 1,799 outdated:

| Detector | Caught | False alarms | Precision |
|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a |
| file-deleted | 53.5% | 2.8% | 65.2% |
| file-hash | 100.0% | 72.6% | 11.8% |
| line-range | 99.6% | 56.2% | 14.7% |
| line-search | 96.5% | 9.4% | 50.1% |
| line-search+moves | 94.0% | 7.7% | 54.5% |
| symbol-hash | 99.8% | 33.3% | 22.6% |
| symbol-ast-hash | 99.7% | 27.0% | 26.5% |
| cogni-no-moves | 100.0% | 6.7% | 59.2% |
| cogni-no-deps | 96.4% | 2.5% | 78.9% |
| cogni-no-guards | 95.9% | 1.7% | 84.7% |
| **cogni** | **97.2%** | **2.5%** | **78.8%** |

By citation width (Cogni): exact 2.5%, padded by three lines 9.4%, whole function
or class 25.6% false alarms.

By project:

| Project | Outdated | Caught | False alarms | Text search false alarms |
|---|---|---|---|---|
| kombu | 164 | 91.5% | 1.1% | 3.8% |
| loguru | 69 | 100.0% | 3.1% | 2.9% |
| poetry-core | 640 | 100.0% | 1.5% | 2.7% |
| tqdm | 377 | 90.5% | 6.2% | 29.9% |
| uvicorn | 131 | 100.0% | 3.0% | 10.5% |
| werkzeug | 418 | 100.0% | 2.4% | 15.5% |

## The trade-offs, stated plainly

- **Following moved code costs catches.** Without it, Cogni caught 100% but raised
  6.7% false alarms instead of 2.5%.
- **Condition tracking costs a little noise** (1.7% to 2.5%) and lifts the catch
  rate on `raises-when` claims from 90% to 100%.
- **Plain text search is a respectable baseline:** 96.5% caught. Cogni's advantage
  is mainly far fewer false alarms, and it is not uniform (on loguru the two are
  about equal).

## Limits

1. **Structural claims only.** "This function is thread-safe" or "retries use
   backoff" cannot be checked this way and are not measured.
2. **High catch rates are partly built in.** If the cited statement is unchanged,
   a fact read from that statement is usually still true. The benchmark mostly
   separates methods by false alarms; the `indirect-default` and `raises-when`
   kinds exist to test facts that depend on something outside the cited lines.
3. **Python libraries only**, all mature and well maintained.
4. **Citations are generated, not written by an agent.** Real agents will cite
   less precisely, which is why the padded and whole-symbol rows exist.
5. **Not measured:** whether an agent using Cogni finishes tasks better. That is
   the most valuable next experiment.

## Known misses in the detector itself

- An early `return` added above the cited line (the line stays, but is no longer
  reached).
- A decorator added to a function when only a parameter was cited.
- A value changed through an attribute or at runtime, not by editing the
  assignment.
- Dependencies other than `UPPER_CASE` constants, for example a helper function.

## Reproduce

```bash
git clone https://github.com/pallets/werkzeug.git   # and the others
python bench/stalebench.py werkzeug tqdm uvicorn kombu loguru poetry-core \
    --out results.json
python bench/report.py results.rows.jsonl
```

Sampling is seeded. Exact numbers depend on each project's latest commit, which is
recorded under `config.heads` in the JSON results.
