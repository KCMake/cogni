# Changelog

All notable changes are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project aims to follow
[Semantic Versioning](https://semver.org/) once it has a stable release.

The version in `pyproject.toml` has been 0.1.0 for the whole history and nothing has been
published. The entries below are grouped by milestone, not by date.
"Detector v1, v2, v3" are the benchmark's names for successive versions of the checking
method; they are not package versions.

## [Unreleased] - 0.1.0, not yet published

### Fixed (after an independent review, 2026-12-14)

- **A pathological source file no longer breaks checking.** A parser stack overflow
  (`MemoryError`) is now a clean "too deeply nested" refusal, and one bad anchor no longer hides
  the other memories in `check`, the hooks, `recall` or the MCP server.
- **`cogni hook` really always exits 0**, including when an import fails (the store and
  tree-sitter are imported lazily).
- **Stored memories are written as UTF-8 bytes with no newline translation** (the same file on
  every OS; the size cap measures what is stored). The folder-creation check retries briefly to
  avoid a spurious "points outside" error seen on Windows CI (reasoned and simulated, not
  reproduced on Windows).
- **The secret scanner** also refuses unquoted `password: x` / `password = x` / `export X=...`
  lines (outside source code), tokens in URL query strings, and `Authorization` / `Bearer`
  values. A plain-word password is still not found; see SECURITY.md.
- **`cogni check` with no memories** prints a notice and exits 1 under `--strict`.
- **`cogni init`** keeps the umask for new files, keeps numeric spelling and key order, refuses
  NaN/Infinity, writes `cogni mcp` rather than an absolute interpreter path (new
  `--this-python`), plans before writing, and survives a closed pipe. It now also writes the
  files each agent's documentation says it reads (VS Code `.mcp.json` and `AGENTS.md`; a
  `@AGENTS.md` import in a new `CLAUDE.md`), with a per-agent "checked against" table in
  docs/INTEGRATIONS.md; Cursor and Windsurf remain unverified.
- **Hooks matcher** includes `NotebookEdit`.
- **CI:** macOS no longer fails on GNU-only tools in the set-4 runner; Windows remains
  experimental; a job tests the minimum supported `mcp` (1.21.1) and tree-sitter (0.25.0);
  dependency bounds are `mcp>=1.21.1,<3` and `tree-sitter>=0.25,<0.28`; the trove classifiers
  name macOS and Linux instead of "OS Independent".
- **Known and not changed:** a deleted function whose identical twin already exists can be
  reported as "renamed" (the anchor does not record its sibling functions). Fixing it changes
  verdicts, so it waits until after the set-4 measurement.

### Documentation

- **README and docs corrected after an independent review (2026-12-14).** The README now says
  near the top that its tables were measured with detector versions 2, 3 and 4 and not with
  the shipped level 6 (not yet run on an unseen set; set 4 is pre-registered and pending), that
  rename following lowers the strict-key catch rate on the development projects, that the
  hooks and plugin have not run in a live Claude Code session, and that no benefit to agents
  is shown (including one agent misled by a "gone" label in the pilot). It also has a
  repository map. `docs/BENCHMARK.md` lists exactly what can and cannot be verified about the
  pre-registrations (commit ids, dates, and that the local history was rewritten before the
  first public push); the claim that the set-3 plan was pushed "before any project was cloned"
  is no longer made as fact, because no public record shows when the projects were cloned. The
  audit of the answer key is described as one AI reader with unpublished verdicts. SECURITY.md
  and the skill describe hostile note text in the SessionStart context and its mitigation
  (quoting, a 220-character cut, a context cap). Stale statements were fixed (RELATED_WORK's
  project count, "files are not on GitHub yet"), and internal-process wording was removed from
  the unrun agent-study files and the set-4 plan (wording only; no number, rule or hypothesis
  changed).

### Added

- **`cogni init` formats re-checked against vendor documentation (2026-12-14).** Five agents
  (Claude Code, VS Code, Codex, Gemini CLI, Zed) were compared with their official pages; Cursor
  and Windsurf stay unverified because their documentation could not be read. Changes: `init
  vscode` also writes the root `.mcp.json` the Copilot harness reads (the `.vscode/mcp.json`
  Local format is deprecated) and an `AGENTS.md` block; a new `CLAUDE.md` next to an `AGENTS.md`
  starts with an `@AGENTS.md` import, because Claude Code ignores `AGENTS.md` once a `CLAUDE.md`
  exists; an entry that differs only by `"type": "stdio"` counts as already configured; `init zed`
  warns when an earlier rules file hides `AGENTS.md`; `--list` shows what each agent's hooks
  look like. See `docs/INTEGRATIONS.md`.
- **Renamed and moved code is followed** (`src/cogni/renames.py`, `tests/test_renames.py`). A cited
  function, class or method that was renamed, with its facts otherwise the same, is now MOVED
  with the new name (`Verdict.renames`, `cogni check --json` fields `renamed` and `found_by`,
  `renamed: A -> B` in the text output) instead of OUTDATED; if a cited fact changed it stays
  OUTDATED and names the new place. Also followed: a class member or object property renamed
  with the same value, a cited module constant that moved to another module and is imported
  back, and a file that git moved (`WorkTree.renamed_files`, from `git log -M` and `git diff -M`).
  Not followed: moves into another class, renames to a private name, memories citing only a
  `def` line, parameter renames, ambiguous or already existing names. Anchors gain an optional
  `sshape` field; `DETECTOR_LEVEL` is not raised by it and older anchors keep working (exact renames only,
  or top-level fuzzy). `cogni-no-renames` is the benchmark control. On the development projects
  the catch rate under the strict StaleBench key falls from 100.0% to 97.4% (Python, exact width)
  and from 99.2% to 98.7% (TypeScript) because followed renames now count as misses, and false
  alarms fall from 2.51% to 2.13% in TypeScript (git-moved files); see `docs/BENCHMARK.md`. Not
  measured on any unseen set.

- **JavaScript is parsed** (`.js`, `.jsx`, `.mjs`, `.cjs`; detector level 6). It used to be matched
  as text. It is read with the TSX grammar already installed for TypeScript (no new dependency;
  the reasons are in docs/HOW_IT_WORKS.md#javascript), with the same fact families: constants,
  parameters and defaults (destructured ones, and the default of the whole object, too), guard
  conditions, `throw`, imports and exports, class members. CommonJS: `module.exports = {...}`,
  `exports.x = ...`, `Foo.prototype.m = function () {}` and `app.use = function () {}` become
  scopes that can be cited by name; `require()` (also destructured) is followed to constants in
  other files; `export default {...}` is a scope; an UPPER_CASE `var` is a constant. JSDoc,
  comments, semicolons, quotes and layout do not change a verdict. JavaScript memories saved
  before this stay text-only until they are saved again (`cogni confirm`/`update`); a file that
  does not parse (Flow) is still saved as text, with a warning. TypeScript facts are unchanged
  (identical replay rows on hono, zod and tRPC). Independent answer key `bench/js_truth.js`
  (the TypeScript compiler, `allowJs`), replay `bench/stalebench_js.py`, invariance check
  `bench/js_invariants.py`. **Development numbers only** (express, axios; seed 0, exact
  citations): 100% of outdated memories caught and 4.8% of true ones wrongly flagged, against
  93.0% and 7.2% for the text check it replaces. Not measured on unseen JavaScript. See
  docs/BENCHMARK.md.

- **Claude Code integration.** `cogni hook SessionStart|PostToolUse|UserPromptSubmit` (new
  `cogni.hooks`) reads a hook's JSON from standard input and prints one `additionalContext`
  object: a count of VERIFIED, OUTDATED and MISSING notes at session start, and after an
  Edit, Write or MultiEdit the OUTDATED notes that cite the edited file (only those are
  re-checked). Facts only, capped below 10,000 characters, always exit code 0, no network,
  nothing written; `COGNI_HOOK_DISABLE=1` silences it. The plugin `integrations/claude-code/`
  (`plugin.json`, `hooks/hooks.json`, a `cogni` skill, a `/cogni:cogni-check` command, `.mcp.json`
  running `cogni mcp`) and `.claude-plugin/marketplace.json` (marketplace `kcmake-cogni`) pass
  `claude plugin validate` (2.1.346). Tested against the documented hook protocol with
  simulated standard input (`tests/test_hooks.py`); **not run inside a Claude Code session with
  a model**, and the `MultiEdit` input and GitHub marketplace install are unverified. Whether
  it helps an agent is not measured. See docs/INTEGRATIONS.md, section "Claude Code".

- **`cogni init <agent>`** (`src/cogni/init_cmd.py`): adds the MCP server and a short
  instruction block (recall before relying on a note; remember with a citation; OUTDATED
  means re-read the code, not that the note is false; forget when wrong) for `claude-code`,
  `cursor`, `vscode`, `codex`, `gemini`, `windsurf` and `zed`. Dry run by default, `--write`
  applies, idempotent, merges into existing JSON/TOML/Markdown without touching other
  content (a file with comments or a syntax error is refused and the snippet printed),
  `--remove` undoes it, `--all`, `--list`; files outside the project are printed unless
  `--global`. Tested with `tests/test_init.py` (104 tests). Formats were checked against
  documentation where it could be reached; Cursor and Windsurf are unverified and nothing was
  run inside the products. See docs/INTEGRATIONS.md.
- **Go (`.go`) as a checked language, with an optional grammar.** `pip install
  'cogni-memory[go]'` adds `tree-sitter-go`; `src/cogni/golang.py` records `const` and `var`
  values (iota groups, typed constants), function and method signatures (receiver, type
  parameters, parameters with types, variadic, results), struct fields with tags, interface
  methods and embedded types, the conditions each statement runs under (`if err != nil`,
  `switch`, `select`, `for`) and the early exits before it (`return`, `break`, `continue`,
  `goto`, `panic`, `os.Exit`, `log.Fatal`), and the package-level constants it reads, followed
  in the same package and through imports of the same repository (`go.mod`). Reformatting,
  comments, `interface{}` against `any` and the spelling of literals do not matter. Without the
  grammar a Go file is checked as text and says "checked as text only"; a memory made with the
  grammar and checked without it is UNCHECKED with the install command; a file the grammar
  cannot read is UNCHECKED, never OUTDATED. No detector level change: Go facts are new, and
  their keys are frozen at level 5. The answer key is a Go program on go/ast
  (`bench/go_truth/`, `bench/stalebench_go.py`) that shares no code with Cogni. Replayed on
  three development libraries only (cobra, mux, chi): 530 of 530 outdated caught, 121 of 8,572
  true memories wrongly flagged at exact width. These are development numbers, tuned on
  those projects, not results; no unseen Go set has been run. What Go facts are not covered is
  listed in the README (no type information, no method sets, no build tags, simple `var`s
  only). Tests: `tests/test_go.py` (skipped without the grammar) and
  `tests/test_go_without_grammar.py`. `bench/go_invariants.py` re-lays out and mutates real Go
  code; `bench/fuzz_invariants.py` now covers `.go` files too.
- **Third unseen test set.** Ten more projects (five Python, five TypeScript), named in
  `bench/PREREGISTRATION-v4-set3.md` and pushed before any was cloned, run once with version 4
  and version 3. Results in `docs/BENCHMARK.md` and `bench/results/set3.md`: all seven
  pre-registered hypotheses met; Python 99.1% caught / 1.2% false alarms, TypeScript 98.1% /
  2.5%; versions 3 and 4 differ on 2 of 42,390 checks at exact width.
- **CI and verifier integrations.** `cogni check --format text|json|github` (`--json` still
  works); `github` prints workflow annotations on the cited file and line, with the text
  escaped so a memory cannot inject another annotation. A pre-commit hook
  (`.pre-commit-hooks.yaml`), a composite GitHub Action (`action.yml`) and
  `cogni import FILE.md [--check]`, which stores `- fact [cite: path:lines]` bullets of an
  AGENTS.md or CLAUDE.md as memories (idempotent; secrets and paths outside the repository
  are refused). See docs/INTEGRATIONS.md. The action and hook have not been run on GitHub
  or by pre-commit's own CI yet.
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
  Anchors record the detector level that wrote them (`detector`, currently 5: level 4 is
  this change, level 5 the three fixes below). Memories written at an earlier level (no
  field, or 4) are read with the keys of that level, so they load and check as before
  (tested with memories written by the version 3 code and by level 4); `confirm` and
  `update` renew them to the current level. A memory written by a newer level than the
  installed Cogni knows is reported UNCHECKED ("written by a newer Cogni (detector level
  N); upgrade to check it") instead of OUTDATED, and `confirm` and `update` refuse it.
- **Detector v4, three correctness fixes** (`tests/test_v5.py`; detector level 5).
  A Python `raise` that a surrounding `try ... except` or `with suppress(...)` may swallow
  was recorded only as `caught by X`, so changing `raise ValueError('a')` to
  `raise ValueError('b')` there stayed VERIFIED; the fact now includes the raise itself, and
  a raise that moves between swallowed and not swallowed is still a change, as before. An
  empty JSX expression between children (`{/* a comment */}`, `{}`) is no longer content,
  so adding a comment to JSX no longer makes a memory about the element OUTDATED (JSX text
  is also compared word by word, so a comment between two words changes nothing). The
  hash fields of a memory file are type-checked under their real names, `symbol_text_hash`
  and `symbol_ast_hash` (the names `symbol_hash` and `ast_hash` are still accepted and
  ignored). Memories written before the fix, by version 3 or by version 4 at level 4, are
  compared the way they were written: they load and check as before and do not get these
  three checks until saved again (`tests/data/v3_project` and `tests/data/v4_project`).
  Replayed on the development projects, 2 of 36,975 Python Cogni verdicts changed, both
  from flagged to not flagged on memories the answer key calls still true (a citation of one
  `raise Abort()` had been recorded once per sibling raise); no TypeScript verdict changed
  (39,342 rows); 100.0% of outdated Python memories still caught, exact false alarms
  3.46% to 3.44% (`bench/results/dev-v4-before-after-fixes.md`). The benchmark has no case
  of a changed message or a JSX comment, so it cannot show a benefit.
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
  same kinds of facts. Other files are checked as text (see Changed).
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

### Changed

- **Honest checks for files that are not Python or TypeScript** (new `textfacts.py`).
  Before, any identical line anywhere in the file verified: a YAML `debug: false` moved
  from under `prod:` to under `dev:` still said VERIFIED, and so did a copy of a cited
  line elsewhere in a `.js` file. Now:
  - YAML, JSON, TOML and INI-style files (`.yml`, `.yaml`, `.json`, `.toml`, `.ini`,
    `.cfg`, `.properties`, `.editorconfig`, `.gitconfig`) are checked by key path and
    value. A changed value, a key under another parent, or a removed key is OUTDATED, and
    the output says what the key is now. Comments, blank lines, indentation width, quote
    style and key order are ignored. Small scanners in the standard library only; the
    YAML one reads plain block YAML and falls back to text on anchors, tags, several
    documents and similar. List items that shifted position, and keys that now appear
    twice, are VERIFIED WITH A CAUTION.
  - Every other text file keeps leading indentation, and needs the same line before the
    cited block. A block found only after a different line is VERIFIED WITH A CAUTION
    ("found elsewhere in the file, context differs").
  - `.js` and `.jsx` are explicitly text only: `cogni add` says so, and checks print
    "(checked as text only)".
  - Memories made by earlier versions (no new fields in the anchor) are checked as before
    and are not rewritten. `confirm` and `update` store the new form.
  - Verdicts for `.py`, `.pyi` and TypeScript files do not change.
  - The line before a cited block is stored as a hash, never as text.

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

- Python before 3.11 crashes (a segmentation fault) in `ast.parse` on a file that is one
  very long chain of operators, attributes or calls (about 150,000 terms on CPython 3.10).
  On those versions a source over 200,000 characters is not parsed: it is reported
  UNCHECKED, with a note to use Python 3.11 or newer, and `cogni add` cites it as text.
- `confirm` and `update` without new citations failed ("the code cited ... has changed")
  on old memories whose code still verified (keyword-only parameters, `async with`, a
  `raise` inside `try`/`except`): the stored facts were compared with the current wording.
- `cogni check --format github` writes `file=` relative to `$GITHUB_WORKSPACE` (the
  repository root), not the current folder, so annotations land on the right file when the
  Action's `working-directory` is a subfolder.
- A UTF-8 byte order mark at the start of a YAML, JSON, TOML or INI file became part of
  the first key; it is ignored (memories recorded with that key still verify).
- `cogni import` silently skipped a bullet whose `[cite: ...]` did not parse (for example
  one followed by words). It now warns on stderr, counts it as malformed, and `--check`
  exits 1; one final `.` or `;` after the bracket is accepted.
- The Action reads its `strict` input case-insensitively (`true`, `1`, `yes`).
- Review follow-ups: moving between `with_metaclass(Y)`, `@six.add_metaclass(Y)` and
  `metaclass=Y` no longer raises a class-options caution, and a first class option is
  reported as "added". The swallowed-error caution no longer says the failure is silent. A
  Python file that grows past 1 MB is UNCHECKED, not gone. The "cite line numbers" advice
  appears only when the cited file is the unparseable one, and a deeply nested file is
  described as such. The README links work on PyPI. Memory files keep non-ASCII code
  readable; invisible and unencodable characters are still written as `\u` escapes.
- `confirm` could move a memory onto an identical line elsewhere, and a nested checkout
  could use the outer repository's memory. `confirm` now runs the same secret check as
  `add`.
- Duplicate detection could return stale memories.
- Several cases that were reported VERIFIED although the cited code had meaningfully
  changed were closed after adversarial review, and a case that falls through into
  another is now part of its condition.
- Documentation claims found to be too broad by independent checks were corrected, and
  the cases the detector still misses are listed in the README under "What it misses".
