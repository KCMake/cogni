# Test coverage

This file says how much of `src/cogni` the tests exercise, what each group of test files is
for, and what is still not covered. The numbers were measured on 2026-12-12 with Python 3.13,
coverage 7.18 and the TypeScript grammar pinned in `pyproject.toml`: 1,445 tests, all passing.

## How to measure

```
pip install -e '.[dev]' coverage
coverage run --branch --source=src/cogni -m pytest
coverage report -m
```

(With the `pytest-cov` plugin installed, `pytest --cov=cogni --cov-branch` does the same.)
Coverage counts only code that runs inside the pytest process. A few older tests start
`cogni mcp` or the command as a separate process; those are not counted, and neither is the
test of two Cogni processes writing at once. `test_coverage_server.py` calls the MCP tools
in-process for that reason.

## Coverage by module

| module | lines | branches |
|---|---|---|
| `__init__.py`, `__main__.py` | 100% | n/a |
| `cache.py` | 100% | 88% |
| `ci.py` | 94% | 91% |
| `claims.py` | 98% | 97% |
| `cli.py` | 99% | 92% |
| `demo.py` | 100% | 100% |
| `detectors.py` | 99% | 98% |
| `evidence.py` | 99% | 99% |
| `render.py` | 98% | 96% |
| `server.py` | 100% | 100% |
| `store.py` | 98% | 99% |
| `textfacts.py` | 92% | 85% |
| `typescript.py` | 99% | 94% |
| `worktree.py` | 98% | 100% |
| **total** | **97.4%** (3,532 of 3,625 statements) | **94.2%** (1,440 of 1,528 branches) |

Coverage says the code ran, not that a wrong answer would be caught. `textfacts.py`, the
reader for YAML, JSON, TOML and INI, is the least covered module: most of the lines that
are missed are the rarer syntax forms it deliberately gives up on (it then falls back to
text).

## What the test files cover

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
| `test_coverage_mutants.py` | tests added to pin behaviour that a mutation experiment (below) showed was untested |
| `test_textfacts.py` | `textfacts.py`: key paths for YAML, JSON, TOML and INI (values, moved keys, removed keys, lists, duplicate keys, quoting), plain-text anchors with indentation and context, a leading byte order mark, files the readers give up on |
| `test_ci_output.py` | `ci.py` and `check --format github`: one-line annotations, escaping, hostile memory text and paths, file names relative to the repository root (`$GITHUB_WORKSPACE`) or the current folder |
| `test_claims.py` | `claims.py` and `cogni import`: bullet parsing, code blocks, wrapped bullets, idempotence, refusals, `--check`, malformed `[cite:` bullets |
| `test_integrations.py` | `action.yml`, `.pre-commit-hooks.yaml` and the YAML samples in `docs/INTEGRATIONS.md` parse and agree with the docs; the Action's `strict` input |
| `test_v4.py`, `test_v5.py` | detector levels 4 and 5, with controls that must stay quiet, and memories written by earlier levels (`tests/data/v3_project`, `tests/data/v4_project`) |
| `test_old_memories_renew.py` | `confirm` and `update` on every memory in those two folders, a changed anchor still refused, and a memory from a newer detector level reported UNCHECKED and refused |
| `test_low_severity_fixes.py`, `test_review_fixes.py`, `test_review_round2.py` | regressions from earlier reviews, including the guard that stops Python before 3.11 from parsing very large sources |
| the other files | the detector, cautions, constants followed across files, the store and its locking, hostile and malformed memory files, the benchmark scripts, the task generator, the playground build |

`coverage_support.py` holds the small in-memory tree and helpers these files share.

## Mutation check (an earlier ad hoc run, not reproducible from this repository)

During the test-writing pass, a one-off script that is not in the repository made copies of
`detectors.py` and `evidence.py` with one change each (a comparison flipped or moved by one, a
condition negated, `and` swapped with `or`, a constant changed, a statement removed, a return
value replaced by `None`) and ran the tests against 150 randomly chosen changes (75 per file,
fixed seed). A change that makes a test fail counts as killed. The result was 107 of 150 killed
before the `test_coverage_*` files existed, 133 with them, and 148 once
`test_coverage_mutants.py` was added. These numbers come from that run on an earlier version
of the code. They cannot be regenerated from this repository, were not repeated for the
current tree, and cover only those two modules. Read them as the reason
`test_coverage_mutants.py` exists, not as a measurement of the current suite.

## Bugs the coverage pass found

Three tests were first written as expected failures, each documenting a real bug. All three
were fixed (detector level 5) and the tests now sit with false-positive controls.

1. A `raise` inside a handled `try` or `with suppress` was not watched by what it raises
   (`_Collector.add` replaced its fact key with `caught by ValueError`). Tests:
   `test_changing_what_a_caught_raise_says_is_noticed`, and `tests/test_v5.py`.
2. A comment between JSX children made a memory OUTDATED (`{/* note */}` is an empty
   expression node). Test: `test_jsx_comment_between_children_is_harmless`, and `tests/test_v5.py`.
3. `_check_types` tested `symbol_hash` and `ast_hash`, but the fields are `symbol_text_hash`
   and `symbol_ast_hash`. Test: `test_symbol_hash_fields_are_type_checked`.

## Known gaps

Not covered by tests (from `coverage report -m`):

- `store.py` 366-370 and 381-383: the Windows file-locking branch cannot run on Linux.
  Line 620 is a file that vanishes between two reads inside `confirm`, and line 644 is
  re-anchoring that finds the cited text but not all of its facts.
- `typescript.py`: eight lines (61, 91, 222, 354, 501, 602, 735 and 880), early returns for a
  syntax-tree child that the pinned grammar always supplies. No input that reaches them
  has been found.
- `evidence.py` 98-99: the `RecursionError` and `ValueError` branches of `syntax_problem`;
  Python 3.13 reports those cases as `SyntaxError`, other versions may not. (The guard that
  keeps Python before 3.11 from parsing very large sources is tested by making the code
  believe it runs on an older Python.) `Parsed.keys` (line 192) is never called and may be
  dead code.
- `ci.py` 82-83 (a workspace path that cannot be resolved), `cli.py` 286 (the
  `if __name__ == "__main__"` call, which only runs as a script) and the rarer parser
  branches of `textfacts.py`.

Behaviour the tests pin but which is a limit of the design (also in the README):

- Removing a decorator, adding a base class, or removing a swallowing `try` gives no caution.
- Code deleted from a file when an identical copy exists elsewhere is reported as MOVED
  (`test_deleting_the_cited_code_when_an_identical_copy_exists_elsewhere_reads_as_a_move`).
- Return types and parameter types are ignored (`over(a: number): number` to `: string`
  stays VERIFIED); they are facts only inside interfaces and type aliases.
- Only `owner.NAME` is followed, not `a.b.NAME`, and a parameter added before a cited one
  only matters when the citation covers both, or shows the whole parameter list
  (`tests/test_signatures.py`).

Not tested at all:

- MCP SDK 1.x for real (only a stand-in that mimics its constructor and names).
- Windows paths and consoles. The numbers above are from Python 3.13; the CI matrix runs
  3.10, 3.12, 3.13 and 3.14, and the suite was also run by hand on CPython 3.10.20.
- Real repositories: the benchmark in `bench/` is the only check against history, and it is
  deliberately not run by the tests.
