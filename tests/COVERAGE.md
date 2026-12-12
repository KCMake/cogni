# Test coverage and mutation check

This file says how much of `src/cogni` the tests exercise, how well they notice a broken
program, and what is still not covered. The numbers were measured on 2026-12-12 with
Python 3.13, coverage 7.18 and the TypeScript grammar pinned in `pyproject.toml`.

## How to measure

```
pip install -e '.[dev]' coverage
coverage run --branch --source=src/cogni -m pytest
coverage report -m
```

Coverage counts only code that runs inside the pytest process. A few older tests start
`cogni mcp` or the command as a separate process; those are not counted, which is why
`server.py` showed 73% before: the code ran, but in a child. `test_coverage_server.py` now
calls the same tools in-process.

## Coverage by module

Line and branch coverage before and after the `test_coverage_*.py` files were added
(642 tests before, about 1030 after, plus 5 expected failures described below).

| module | lines before | lines after | branches before | branches after |
|---|---|---|---|---|
| `__main__.py` | 0% | 100% | n/a | n/a |
| `cache.py` | 100% | 100% | 88% | 88% |
| `cli.py` | 84% | 99% | 64% | 90% |
| `demo.py` | 0% | 100% | 0% | 100% |
| `detectors.py` | 86% | 100% | 83% | 98% |
| `evidence.py` | 94% | 99% | 89% | 99% |
| `render.py` | 95% | 99% | 85% | 96% |
| `server.py` | 73% | 100% | 50% | 100% |
| `store.py` | 97% | 98% | 96% | 99% |
| `typescript.py` | 87% | 99% | 79% | 94% |
| `worktree.py` | 99% | 99% | 94% | 100% |
| total | 90% | 99% | 85% | 97% |

Coverage says the code ran, not that a wrong answer would be caught. That is what the
mutation check below is for.

## What the new test files cover

| file | what it checks |
|---|---|
| `test_coverage_typescript.py` | enums, const enums, namespaces (declared and dotted), overloads, abstract classes, static fields, getters and setters, decorators, JSX in `.tsx`, re-exports (`export {}`, `as`, `export *`), namespace imports, default exports, `try`/`catch`/`switch`/loops, cautions |
| `test_coverage_typescript_more.py` | which rewrites count as the same code, object and class members, literal constants, static class constants, type-only declarations |
| `test_coverage_python.py` | `match`, `async`, walrus, nested functions, lambdas, `global`/`nonlocal`, class bodies, star imports, constants through imports and base classes, conditions around a statement, every caution kind, unreadable files |
| `test_coverage_moves.py` | moved code: one candidate is followed; two candidates are not guessed between; the same file name breaks a tie; look-alikes; TypeScript; constants |
| `test_coverage_cli.py` | `recall`, `check` and `check --json` for VERIFIED, MOVED, OUTDATED (changed and gone), UNCHECKED (no citation, unparsable file) and CAUTION; `--strict`; exit codes; every error path; `demo`; `mcp`; `python -m cogni`; relative paths; the render helpers |
| `test_coverage_server.py` | the four MCP tools in-process, every error reaching the agent with its reason, argument clamping, old-SDK fallback |
| `test_coverage_detectors.py` | the benchmark baselines, `find_lines`, constants whose file vanished, hand-edited anchor data, `capture` limits |
| `test_coverage_more.py` | inherited constants across files, long diffs, the file walker, snapshots |
| `test_coverage_mutants.py` | tests added to kill mutants (next section) |

`coverage_support.py` holds the small in-memory tree and helpers these files share.

## Mutation check

Method: a small script (not part of the repo) made copies of `detectors.py` and
`evidence.py` with one change each: a comparison flipped or moved by one, a condition
negated, `and` swapped with `or`, a constant changed, a statement removed, a return value
replaced by `None`. It found 1264 possible changes (466 and 798). 150 were sampled at
random (75 per file, fixed seed) and each was run against the tests. A change that makes
any test fail counts as killed. I did not use mutmut: it wants a config block in
`pyproject.toml`, and I was not to change that file.

One test, `test_playground.py::test_playground_is_rebuilt_after_detector_changes`, compares
the playground page with the exact text of these two files, so it fails for any edit at all.
It was left out of the mutation runs because it says nothing about behaviour.

| tests | killed | survived |
|---|---|---|
| tests before this work | 107 of 150 (71%) | 43 |
| plus the first `test_coverage_*` files | 133 of 150 (89%) | 17 |
| plus `test_coverage_mutants.py` | 148 of 150 (99%) | 2 |

Per file after everything: `evidence.py` 75 of 75, `detectors.py` 73 of 75.

The 17 changes that survived the first round showed real gaps, now closed:

- `find_lines` picks the copy of a block nearest the old place by its first line; a change
  to measure from the last line was not noticed (needs a block of three or more lines).
- Constants for memories saved before `reads` existed were never tested.
- `a.b.c.d.NAME` and `call().NAME` were not tested (a change made the second crash).
- Statements inside `for`/`while`/`try` `else:` blocks and `match` cases were not shown
  to be facts; neither was the text of a guarded `case`.
- Parameter order is only watched when a citation covers both parameters; untested.
- `Class.NAME` for a class in the same file, `capture` without a tree, the second of two
  star imports, and the 20-name limit in the "no function named" message were untested.
- A star import of a module outside the repository was only exercised with a fake tree.

The 2 that still survive do not change behaviour: `i.split("\t", 1)` against
`i.split("\t", 2)` when only the first part is used, and the `continue` that skips the
cited file itself while looking for a move (the file fails the same check without it).

This is a sample, not every possible change, and says nothing about the other modules.

## Bugs the new tests found

None of these were fixed (not part of this task). Each has a test marked
`xfail(strict=True)`, which fails the suite as soon as the bug is fixed, so the marker must
then be removed.

1. **A `raise` inside a handled `try` or `with suppress` is not watched by what it raises.**
   In `evidence.py`, `_Collector.add` overwrites the fact key of a `raise` with
   `caught by ValueError` when a surrounding `except` could catch it. Changing
   `raise ValueError('a')` to `raise ValueError('b')` there is reported VERIFIED. The
   TypeScript `throw` is handled correctly. Tests:
   `test_changing_what_a_caught_raise_says_is_noticed` (two cases).
2. **A comment between JSX children makes a memory OUTDATED.** `{/* note */}` parses as an
   empty expression, not a comment, so a memory on the surrounding element is reported
   changed although nothing renders differently. The README says comments never matter.
   Test: `test_jsx_comment_between_children_is_harmless`.
3. **Two fields are not type-checked when a memory file is read.** `_check_types` tests
   `symbol_hash` and `ast_hash`, but the fields are `symbol_text_hash` and `symbol_ast_hash`.
   A number there is accepted. Only the benchmark baselines read those fields, so this is
   low risk. Test: `test_symbol_hash_fields_are_type_checked`.

## Known gaps

Not covered by tests:

- `store.py` lines 316-320 and 331-333: the Windows file-locking branch cannot run on Linux.
- `store.py` line 570 (a file that vanishes between two reads inside `confirm`) and line 582
  (re-anchoring finds the cited text but not all of its facts).
- `typescript.py`: eight lines, all early returns for a syntax-tree child that the pinned
  grammar always supplies (lines 59, 89, 205, 337, 484, 585, 710 and 855). I could not
  build input that reaches them.
- `evidence.py` lines 65-68: the `RecursionError` and `ValueError` branches of
  `syntax_problem`; Python 3.13 reports both cases as `SyntaxError`, other versions may not.
  `Parsed.keys` (line 147) is never called anywhere and may be dead code.
- `cli.py` line 249 is the `if __name__ == "__main__"` call, which only runs as a script
  (`python -m cogni` is tested through `__main__.py`).

Behaviour the tests pin but which is a limit of the design (also in the README):

- Removing a decorator, adding a base class, or removing a swallowing `try` gives no caution.
- Code deleted from a file when an identical copy exists elsewhere is reported as MOVED
  (`test_deleting_the_cited_code_when_an_identical_copy_exists_elsewhere_reads_as_a_move`).
- Return types and parameter types are ignored (`over(a: number): number` to `: string`
  stays VERIFIED); they are facts only inside interfaces and type aliases.
- Only `owner.NAME` is followed, not `a.b.NAME`, and a parameter added before a cited one
  only matters when the citation covers both.

Not tested at all:

- MCP SDK 1.x for real (only a stand-in that mimics its constructor and names).
- Windows paths and consoles; Python 3.10 to 3.12 (these tests ran on 3.13 only).
- Two Cogni processes writing at once is covered by an older test, and still not measured by
  coverage because it runs in child processes.
- Bytes that are not valid UTF-8 in cited files, beyond what `test_hostile.py` already does.
- Real repositories: the benchmark in `bench/` is the only check against history, and it is
  deliberately not run by the tests.
