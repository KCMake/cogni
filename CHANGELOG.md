# Changelog

All notable changes are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project aims to follow
[Semantic Versioning](https://semver.org/) once it has a stable release.

The version in `pyproject.toml` has been 0.1.0 for the whole history and nothing has been
published. The git history records a single day (2026-12-11) for every commit, so the
entries below are grouped by milestone, in the order the commits were made, not by date.
"Detector v1, v2, v3" are the benchmark's names for successive versions of the checking
method; they are not package versions.

## [Unreleased] - 0.1.0, not yet published

### Added

- **Detector v4: four more changes to cited code are caught** (`tests/test_v4.py`, with
  controls that must stay quiet). A parameter that becomes keyword-only (`*`) or
  positional-only (`/`); `for` or `with` turned into `async for` or `async with`, or back;
  a plain `def` replaced by a later `def` of the same name in the same block; TypeScript
  `const` turned into `let` or `var`. Replayed on the development projects (click,
  requests, jinja; hono, zod, tRPC) the verdicts did not change on any of 36,975 Python or
  39,342 TypeScript checks, so the catch and false-alarm rates are as before. The
  benchmark cannot show a benefit: in the sampled history none of the Python changes
  occurred, and the one TypeScript `const` to `let` case was already flagged for another
  reason.
  Anchors now record `detector: 4`. Memories written by earlier versions have no such
  field and are read with the old keys, so they load and check as before (tested with
  memories written by the version 3 code). A memory written by this version needs this
  version to check it.
- **Tried and not kept:** following lowercase module variables that are assigned once
  (Python follows only `UPPER_CASE`). On the development projects it caught nothing more
  and flagged 23 memories that are still true. Base-class order stays a caution.
- **Memories with proof.** `cogni add` stores a note together with the code lines that
  prove it. `recall`, `check`, `confirm`, `update` and `forget` complete the command line.
  `cogni check` exits with code 1 when a memory is outdated, so it can run in CI.
- **MCP server** (`cogni mcp`) giving agents four tools: `recall`, `remember`,
  `update_memory` and `forget`. It tells the agent why a call failed, including on MCP 2.x.
- **Meaning-based checking for Python.** Cogni reads the syntax tree and keeps small
  facts (assignments, parameters and defaults, base classes, calls, raises) together
  with the condition they run under and the constants they read. Comments, formatting,
  type hints and moved lines do not make a memory outdated; a changed value, condition
  or referenced constant does. When a function moves to another file, Cogni follows it
  if exactly one candidate matches and resembles the original.
- **TypeScript support** (`.ts`, `.tsx`, `.mts`, `.cts`) through tree-sitter, with the
  same kinds of facts. Other files are checked by searching for the cited text.
- **Constants followed further:** through base classes, `from m import *`,
  `import pkg.mod` with `pkg.mod.NAME`, tuple unpacking and TypeScript `export * from`.
  A `raise` inside `contextlib.suppress` counts as caught.
- **Cautions.** When the cited code is unchanged but an early check before it was
  removed, changed or added (an `if` that returns, raises, breaks or continues, or a
  Python `assert`), the answer is "VERIFIED WITH A CAUTION" and names the check. It never
  changes which memories are flagged as outdated.
- **More cautions** (they never change which memories are flagged as outdated): an
  unconditional `return`, `raise`, `break` or `continue` added above the cited statement;
  the statement newly wrapped in a `try` that swallows errors; decorators reordered or
  their arguments changed; base classes reordered; class options (`metaclass=`,
  `frozen=True`) or TypeScript `implements` changed.
- **UNCHECKED for files this Python cannot parse.** A syntax error, or syntax newer than
  the running Python, now reports UNCHECKED instead of OUTDATED. `cogni check` exits 0 for
  it unless `--strict` is given. Anchors record the Python version they were made with.
- **`--root DIR`** (and `COGNI_ROOT`) to choose the project. Cogni refuses to create
  `.cogni/` in a home folder, `/` or a folder with no project files unless told to, and
  reports a mistyped `--root` instead of creating it.
- **Faster `check`** when many memories point at moved or deleted files (a 3000-file test
  repository went from 9.7 s to 0.3 s with identical verdicts). File reads and parsed
  trees are cached within a run, and the parse cache is bounded by size.
- **Locking and hostile files.** All writes take the lock and wait up to 30 s. Damaged or
  hostile memory files are reported rather than crashing.
- **Clearer output.** Outdated memories show the value that is there now and every
  reason they are outdated. Duplicate memories are skipped. Plural words find singular
  notes. Common citation styles are accepted, and error messages say what to fix.
- **`recall` also searches the cited code,** and a citation can name a single parameter
  (`app.py::fetch(timeout)`).
- **A browser playground** (`docs/playground.html`) that runs the real detector.
- **StaleBench,** a benchmark that takes facts from old commits of open-source projects
  and compares Cogni with simpler methods, for Python and TypeScript. The method was
  fixed and the unseen test projects were named before they were downloaded. Results,
  limits and the small agent pilot (which found no benefit) are in `docs/BENCHMARK.md`
  and `bench/`.
- Ruff and mypy checks, and a CI workflow.

### Safety

- Memories are plain JSON files in `.cogni/`. Cogni refuses to cite files outside the
  repository, files that usually hold secrets, and the internal `.git` and `.cogni`
  folders (including nested ones).
- Cogni refuses to store lines that contain well-known key and token formats, and
  secrets assigned to names such as `SECRET_KEY`. This is a safety net, not a guarantee.
- `.cogni/` is treated as untrusted input, because it can arrive with a cloned
  repository: stored fields are validated, crafted ids cannot reach other files, stored
  text cannot forge a VERIFIED line, symlinked stores are refused, and malformed,
  conflicted, very large or non-UTF-8 files are reported instead of crashing.
- Line length and file size are capped, and a new memory never overwrites an existing id.

### Fixed

- `confirm` could move a memory onto an identical line elsewhere, and a nested checkout
  could use the outer repository's memory. `confirm` now runs the same secret check as
  `add`.
- Duplicate detection could return stale memories.
- Several cases that were reported VERIFIED although the cited code had meaningfully
  changed were closed after adversarial review, and a case that falls through into
  another is now part of its condition.
- Documentation claims found to be too broad by independent checks were corrected, and
  the cases the detector still misses are listed in the README under "What it misses".
