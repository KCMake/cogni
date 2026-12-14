# Cogni

[![tests](https://github.com/KCMake/cogni/actions/workflows/ci.yml/badge.svg)](https://github.com/KCMake/cogni/actions/workflows/ci.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)

**Notes about your code that check themselves before an AI agent trusts them.**

Cogni stores a note together with the lines of code that support it, and re-checks the
meaning of those lines before the agent relies on the note. Comments, formatting and moved
lines do not raise alarms; a changed default, parameter, condition or constant does. It is a
command line tool and an MCP server for Python, TypeScript and JavaScript (and Go, with an
optional grammar), and it calls no AI model.

<p align="center"><img src="docs/demo.svg" alt="Output of cogni demo: a note stays verified after a harmless edit, and a second note is flagged outdated because a constant it reads changed" width="720"></p>

Two notes, one edit: the file is reformatted and a constant changes. Cogni keeps the true
note and flags the false one, with the old and new code, and no AI call. That is
`cogni demo`; the picture is made from its real output.

```bash
git clone https://github.com/KCMake/cogni && cd cogni
pipx install .       # or: uv tool install .
cogni demo           # the tour above, in a temporary folder; touches nothing of yours
claude mcp add --scope user cogni -- cogni mcp     # give Claude Code the memory tools
```

Not on PyPI yet. [Full setup](#try-it), [CI and pre-commit](#in-ci-pre-commit-and-agentsmd),
[how it works](docs/HOW_IT_WORKS.md), [related work](docs/RELATED_WORK.md),
[where things are in this repository](#repository-map).

**The problem.** Agents that keep notes about a codebase have a quiet failure: the code
changes and the note does not, and the agent may act on the old note with confidence.

**The idea.** Store the code that proves a note, and re-check its meaning, not its
bytes. Cogni records small facts from the syntax tree (a default value, a parameter, a
condition, a constant that is read) and later asks whether those facts still hold, so
comments, formatting and moved lines do not raise alarms.

**Measured.** On 30 open-source projects (three sets of ten, Python and TypeScript), with
citations of exactly the lines that prove each fact, Cogni flagged 96.4% to 99.6% of the
memories that the answer key marks outdated and wrongly flagged 1.2% to 2.9% of the ones still
true. Of its warnings, 61% to 83% were for notes that really were outdated, so roughly 2 to 4
in 10 are for notes that are still true. The projects were named before the method was run on
them; that is a record of the order of work, not independent proof, and
[what can be checked](docs/BENCHMARK.md#what-can-be-checked-about-the-pre-registrations) is
spelled out. [Method, tables and limits](docs/BENCHMARK.md).

**The key limit.** VERIFIED means the cited facts still exist, not that the sentence is
true.

## What is and is not established

Read this before relying on the numbers above.

- **The numbers are not for the code you install.** The tables below were measured with
  detector versions 2, 3 and 4 (set 3 is detector level 5). The shipped detector is level 6:
  it adds rename following, the whole-parameter-list check, JavaScript and Go. Level 6 has
  not been run on any unseen project. A fourth set of 20 projects (Python, TypeScript,
  JavaScript, Go) is pre-registered in
  [bench/PREREGISTRATION-v6-set4.md](bench/PREREGISTRATION-v6-set4.md), pushed before any of
  its projects was downloaded (detector frozen at `0f51a6d`, plan pushed as `51fd568`); its
  results are pending.
- **Rename following lowers the catch rate on the development projects.** Under the strict
  answer key, Python fell from 100.00% to 97.39% (1302 to 1268 of 1302 outdated memories) and
  TypeScript from 99.16% to 98.68% (826 to 822 of 833), because a followed rename counts as a
  miss under that key. Independent keys confirm only 3 of 54 followed Python rows and 23 of
  46 TypeScript rows as real renames. False alarms barely moved in Python (3.44% to 3.41%);
  in TypeScript they fell (2.51% to 2.13%), mostly because git's own list of moved files is
  now used, not because of rename following. See
  [BENCHMARK.md](docs/BENCHMARK.md#rename-following-on-the-development-projects-not-a-result).
- **The Claude Code hooks and plugin have not run in a live Claude Code session.** They were
  tested against the documented protocol with simulated input. The formats `cogni init`
  writes for Cursor and Windsurf are unverified (written from memory); the others were
  compared with the vendors' documentation, and none was run inside its product
  ([INTEGRATIONS.md](docs/INTEGRATIONS.md#what-was-checked-and-what-was-not)).
- **A benefit to agents is not demonstrated.** A [pilot](bench/agents/RESULTS.md) of 12
  small-model agents found no benefit, and one agent that was given the label "the cited code
  is gone" after a rename took it at its word and answered wrongly, so a label can mislead.
  A larger pre-registered study is being redesigned: its calibration failed because the
  model remembered famous libraries (v3.1 in
  [bench/agents/v3/PLAN-v3.md](bench/agents/v3/PLAN-v3.md)).
- **Only structural facts in popular open-source libraries were measured**, with citations
  generated by a script, not written by an agent. JavaScript and Go have been replayed only
  on development libraries (express and axios; cobra, mux and chi). YAML, JSON, TOML and INI
  files are checked by key path and value; other files are matched as text.
- Cases where Cogni says VERIFIED but the note may be false are listed under
  [What it misses](#what-it-misses), not hidden. Anchoring notes to code and re-checking
  them is not new: see [Related work](docs/RELATED_WORK.md).

## Repository map

| Path | What it is |
|---|---|
| `src/cogni/` | the package: parsers, detector, store, CLI, MCP server, hooks |
| `tests/` | the test suite |
| `docs/` | [QUICKSTART](docs/QUICKSTART.md), [HOW_IT_WORKS](docs/HOW_IT_WORKS.md), [BENCHMARK](docs/BENCHMARK.md), [INTEGRATIONS](docs/INTEGRATIONS.md), [RELATED_WORK](docs/RELATED_WORK.md), the playground page |
| `integrations/claude-code/` | the Claude Code plugin: hooks, skill, slash command |
| `examples/`, `playground/` | a scripted agent session; the browser playground source |
| `bench/` | everything about measuring (more than 200 files); you do not need it to use Cogni |
| `bench/PREREGISTRATION-*.md` | the written plans, one per test set, and `bench/results/` with their tables and rows |
| `bench/stalebench*.py`, `bench/*_truth.*` | StaleBench and its answer keys |
| `bench/set4/` | the runner for the pre-registered set 4 (not run yet) |
| `bench/agents/` | the agent pilot (run: [RESULTS](bench/agents/RESULTS.md)) and the plans for a larger study |
| `bench/agents/v3/` | tooling, plan and draft pre-registration for that larger study. **Nothing in it has been run on agents**; it is unfinished |

## Try it

**In a browser:** download [docs/playground.html](https://github.com/KCMake/cogni/blob/main/docs/playground.html), open it and
edit code to see what each method concludes.

**Installed** (Python 3.10 or newer and [pipx](https://pipx.pypa.io) or
[uv](https://docs.astral.sh/uv/)). Cogni is not on PyPI yet, so install it from a
checkout of this repository, run from its top folder:

```bash
pipx install .       # or: uv tool install .
cogni --version
cogni demo           # a short tour in a temporary folder; touches nothing of yours
```

Either command puts `cogni` on your PATH, which the agent needs. If your shell cannot
find it, run `pipx ensurepath` (or `uv tool update-shell`) and open a new terminal.
Without pipx or uv, `python -m venv .venv && .venv/bin/pip install .` works too; then
give the agent the full path to `.venv/bin/cogni`.

A complete agent session you can run is in
[examples/agent_session.py](https://github.com/KCMake/cogni/blob/main/examples/agent_session.py), and
[docs/QUICKSTART.md](https://github.com/KCMake/cogni/blob/main/docs/QUICKSTART.md) is the same material on one page.

## Connect it to Claude Code

```bash
claude mcp add --scope user cogni -- cogni mcp
```

`--scope user` makes it available in every project; leave it out to add it to the
current project only. The `--` separates Claude Code's options from the command it will
run. Check that it connected with `/mcp` inside Claude Code. Cogni looks for the repository
from the project folder Claude Code reports (or the current folder) and keeps that
repository's memories in its `.cogni/` folder.

The agent gets four tools: `recall`, `remember`, `update_memory` and `forget`. There is
no separate confirm tool: to re-confirm a memory, the agent calls `update_memory` with
the same text and a new citation.
`cogni init claude-code` (or `cursor`, `vscode`, `codex`, `gemini`, `windsurf`, `zed`) does this
and the instruction block below for you: it prints what it would change, and `--write` applies
it without overwriting other settings. What is and is not verified for each tool:
[docs/INTEGRATIONS.md](docs/INTEGRATIONS.md#cogni-init-set-up-an-agent).

There is also a Claude Code plugin (hooks that report outdated notes at session start and
after edits, a skill and a slash command; [setup](docs/INTEGRATIONS.md#claude-code)). It has not
been run inside a live Claude Code session.

Agents may skip memory tools unless the project tells them to use them, so add this to your
`CLAUDE.md` or `AGENTS.md`:

```markdown
Use the cogni tools. Call recall before working in an unfamiliar area, and remember
non-obvious facts with the narrowest citation that proves them.
```

## In CI, pre-commit and AGENTS.md

`cogni check --format github` puts an error on each outdated memory's file and line in a pull
request; a composite GitHub Action (`uses: KCMake/cogni@main`) and a pre-commit hook
(`cogni-check`) run it for you. `cogni import AGENTS.md` turns bullets such as
`- Uploads are capped at 10 MB [cite: app/config.py::MAX_UPLOAD]` into memories, so the
claims in an instructions file are re-verified on every check. Recipes, and what is not
verified yet: [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md). `@main` follows the development
branch and can change under you; there are no releases or tags yet, so pin a commit SHA, and a
release tag once one exists.

## By hand

Cogni works in any folder that has a `.git` or `.cogni` folder above it. In a folder
with no project files, in your home folder or in `/`, it refuses to create `.cogni/`
unless you pass `--root .` (or set `COGNI_ROOT`). To try it on a throwaway project:

```bash
mkdir -p /tmp/try/app && cd /tmp/try && git init -q
printf 'MAX_UPLOAD = 10\n' > app/config.py
```

Then, from that folder:

```bash
cogni add "Uploads are capped at 10 MB" -c "app/config.py::MAX_UPLOAD"   # prints the memory's id
cogni recall upload limit    # search; every result is checked against the code first
cogni check                  # all memories; exit code 1 if any is outdated, for CI
```

Now change the file (`MAX_UPLOAD = 25`) and run `cogni recall upload` again: the memory
is OUTDATED and says why. Then choose one:

```bash
cogni update <id> "Uploads are capped at 25 MB" -c app/config.py::MAX_UPLOAD   # the fact changed
cogni confirm <id> -c app/config.py::MAX_UPLOAD   # the wording is still true: record the code as it is now
cogni forget <id>                                  # no longer useful
```

Use `confirm` only after reading the code: it keeps the old wording and makes the
memory pass again, so after the change above it would wrongly keep saying "10 MB".
A memory added without `-c` is stored but never checked (UNCHECKED). Exit codes: 0 fine,
1 `check` found outdated memories or damaged memory files, 2 a mistake in the command (the
message says how to fix it). A cited file that cannot be parsed is UNCHECKED and does not
make `check` exit 1 unless you pass `--strict`. With no memories at all, `check` prints a
visible notice and exits 0; with `--strict` it exits 1, so a CI gate pointed at the wrong
folder does not pass for ever.

What you can cite with `-c` (the same strings work in the agent's `remember` tool):

| Cite | Meaning |
|---|---|
| `app.py:12` or `app.py:12-14` | those lines |
| `app.py::Client.retries` | one assignment |
| `app.py::fetch(timeout)` | one parameter |
| `api.ts::Client.fetch` | a whole function or class |

A citation can cover at most 80 lines. Narrow ones raise far fewer false alarms.

A Python citation that shows every parameter of a def and stays in its header (decorators,
the `def` line, the parameters) is a claim about the whole parameter list: a parameter added,
removed, renamed, reordered or changed in kind makes the memory outdated, and `cogni add`
says it is watching the list. Type hints, defaults of parameters it does not show, comments
and layout do not matter. A citation that shows only some of a multi-line signature, or goes
on into the body, watches just the parameters and lines it shows, and `file::f(name)` watches
one parameter. A function with no parameter besides `self` or `cls` has no list.

## How well does it work?

Several tools already invalidate memories when code changes. I could not find a
public measurement of how *accurate* the different ways of doing that are, so this
repository includes one: **StaleBench**. It takes facts from old commits of
open-source projects, jumps forward 25 to 400 commits, works out which facts are
still true, and asks each method which memories it would flag.

Three sets of five projects per language were each named before they were
downloaded, with the method frozen first. That is a record of the order of work in git, not
independent proof: sets 1 and 2 were planned and run on 2026-12-11, before this repository
existed on GitHub; set 3's plan commit was on GitHub before its results commit was pushed, but
no public record shows when its projects were cloned. Details, with commit ids and dates, are
in [BENCHMARK.md](docs/BENCHMARK.md#what-can-be-checked-about-the-pre-registrations). Sets 1, 2
and 3 were run with detector versions 2, 3 and 4 respectively, not with the shipped level 6.
Citing exactly the lines that prove each fact:

| Test set | Checks (outdated) | Method | Outdated caught | True wrongly flagged | Warnings that were right |
|---|---|---|---|---|---|
| Python, set 1 (aiohttp, pydantic, scrapy, celery, black), version 2 | 21,868 (608) | **Cogni** | **99.5%** | **1.7%** | **62%** |
| | | search for the cited text | 78.5% | 4.4% | 34% |
| | | the same, following moved files | 77.5% | 4.4% | 33% |
| Python, set 2 (pytest, sphinx, fastapi, DRF, Pillow), version 3 | 21,900 (558) | **Cogni** | **96.4%** | **1.6%** | **61%** |
| | | search for the cited text | 83.3% | 5.4% | 29% |
| | | the same, following moved files | 79.2% | 3.8% | 35% |
| Python, set 3 (litestar, Prefect, dask, SQLAlchemy, poetry), version 4 | 21,943 (767) | **Cogni** | **99.1%** | **1.2%** | **75%** |
| | | search for the cited text | 82.0% | 2.6% | 53% |
| | | the same, following moved files | 79.4% | 2.3% | 55% |
| TypeScript, set 1 (TypeORM, Drizzle, RxJS, MobX, Socket.IO), version 2 | 17,684 (1,228) | **Cogni** | **98.8%** | **2.9%** | **72%** |
| | | search for the cited text | 86.7% | 12.5% | 34% |
| | | the same, following moved files | 83.6% | 6.5% | 49% |
| TypeScript, set 2 (vitest, zustand, TanStack Table, Svelte, Nuxt), version 3 | 14,765 (1,044) | **Cogni** | **99.6%** | **1.5%** | **83%** |
| | | search for the cited text | 89.5% | 4.5% | 60% |
| | | the same, following moved files | 84.2% | 3.4% | 65% |
| TypeScript, set 3 (Apollo Client, React Router, typescript-eslint, MikroORM, React Hook Form), version 4 | 20,447 (1,431) | **Cogni** | **98.1%** | **2.5%** | **74%** |
| | | search for the cited text | 91.1% | 9.0% | 43% |
| | | the same, following moved files | 85.7% | 4.4% | 59% |

![False alarm rate by method, Python test set 1](https://raw.githubusercontent.com/KCMake/cogni/main/docs/false-alarms.svg)

Read these numbers with their limits:

- **"Outdated" is the answer key's judgement.** In a small audit of TypeScript labels,
  one AI reader (not told what the key or Cogni had said; its verdict files are not
  published) agreed with the key on only 6 of 14 "outdated" TypeScript claims (it called 3
  still true and 5 unsure), so catch rates are relative to a strict key
  (details in docs/BENCHMARK.md).
- **Even with exact citations, roughly 2 to 4 warnings in 10 are wrong**, because most
  memories stay true. A warning means "re-read this", not "this is false".
- **Citation width matters as much as the method.** Wider citations make most
  warnings wrong (false alarms, warnings right; set 1 / set 2):

  | Citation | Python | TypeScript |
  |---|---|---|
  | exact lines | 1.7% / 1.6%, 62% / 61% | 2.9% / 1.5%, 72% / 83% |
  | three extra lines each side | 6.0% / 5.7%, 32% / 30% | 7.9% / 6.4%, 48% / 54% |
  | whole function or class | 16.0% / 15.2%, 15% / 14% | 18.6% / 13.3%, 29% / 36% |

- **It does not win everywhere.** On socket.io it caught 88.8%, slightly less than
  text search (90.0%), with far fewer false alarms. On fastapi and sphinx it caught
  about 90%. With wide citations, text search caught more outdated Python memories
  (97.5% against 94.8% on set 2) at twice the false alarms. On one earlier set of six
  Python projects, text search caught nearly as much (96.4% against 97.0%).
- **Only structural facts are measured** (defaults, constants, parameters,
  methods, fields, base classes, calls, raises), not claims about behaviour.
- The comparison methods are minimal versions of each idea written for this study,
  not the existing tools themselves.
- **No benefit to agents has been shown, and none has been ruled out.** A
  [pilot](https://github.com/KCMake/cogni/blob/main/bench/agents/RESULTS.md) of 12 small-model
  agents showed no measurable difference (agents that could cheaply re-read the code answered
  correctly with or without notes) and was too small to conclude anything. One of two agents
  given the label "the cited code is gone" after a rename answered "gone", wrongly by the
  answer key, and appears to have taken the label at its word: a label can mislead after a
  rename. A larger study was judged not feasible as designed
  ([STAGE0-RESULTS.md](https://github.com/KCMake/cogni/blob/main/bench/agents/STAGE0-RESULTS.md))
  and is being redesigned after its calibration failed (the model remembered famous
  libraries; [PLAN-v3.md](https://github.com/KCMake/cogni/blob/main/bench/agents/v3/PLAN-v3.md)).

[docs/BENCHMARK.md](https://github.com/KCMake/cogni/blob/main/docs/BENCHMARK.md) has the method, full tables and history.

## Languages

| Language | Files | Read with | Needs | Measured on unseen projects |
|---|---|---|---|---|
| Python | `.py`, `.pyi` | the built-in `ast` | nothing | yes: 15 projects in three sets |
| TypeScript | `.ts`, `.tsx`, `.mts`, `.cts` | tree-sitter | nothing | yes: 15 projects in three sets |
| JavaScript | `.js`, `.jsx`, `.mjs`, `.cjs` | tree-sitter, with the TSX grammar | nothing | **no**: only two development libraries (express, axios), see [BENCHMARK.md](docs/BENCHMARK.md#javascript-on-the-development-projects-not-a-result) |
| Go | `.go` | tree-sitter (`tree-sitter-go`) | the optional extra: `pipx install '.[go]'` or `pip install 'cogni-memory[go]'` | **no**: only three development libraries (cobra, mux, chi), see [BENCHMARK.md](docs/BENCHMARK.md#go-on-the-development-projects-not-a-result) |
| YAML, JSON, TOML, INI | `.yml`, `.json`, `.toml`, `.ini`, ... | small scanners | nothing | no |
| everything else | | text, with the line before it | nothing | no |

For JavaScript, Cogni records the same things as for TypeScript: constants, parameters with
their defaults (destructured ones too, and the default of the whole object), the conditions a
statement runs under, `throw`, imports and exports, class members (fields, `static`, `#private`,
getters). It also reads the CommonJS patterns: `module.exports = {...}` (each property can be
cited), `exports.x = ...`, `module.exports = function/class`, `Foo.prototype.m = function () {}`
and `app.use = function () {}` (a function scope named by the assigned path, without
`.prototype`), `const x = require("./m")` and its destructured forms (a constant read through
them is followed into `m`), and `export default {...}`. JSDoc and other comments, semicolons,
quotes, trailing commas and layout do not matter. `var X = 1` with an UPPER_CASE name counts as
a constant. The file is read with the TypeScript TSX grammar, which accepts JavaScript and JSX
([why](docs/HOW_IT_WORKS.md#javascript)); Flow annotations and a few sloppy-mode spellings (a
variable named `interface`) do not parse, and such a file is checked as text. JavaScript
memories saved by an earlier Cogni were text-only and stay so until they are saved again with
`cogni confirm` or `cogni update`. Gaps are under [What it misses](#what-it-misses).

Without the Go grammar a Go file is checked as text and every check says "checked as text
only: Go is not parsed here". A memory that was written with the grammar and is checked
without it is UNCHECKED (never OUTDATED), with the install command in the message. Nothing
crashes and no other language is affected.

For Go, Cogni records: `const` and `var` values (iota groups, typed constants), function and
method signatures (receiver, type parameters, each parameter with its type and order,
variadic `...T`, each result), struct fields (name, type, tag), interface methods and embedded
types, every statement with the conditions it runs under (`if`, `for`, `switch`, `select`,
`case`, including `if err := f(); err != nil`) and the earlier exits that decide whether it
runs (`return`, `break`, `continue`, `goto`, `panic`, `os.Exit`, `log.Fatal`), and the
package-level constants and simple variables that the cited code reads: in the same file, in
the other files of the same package, and through an import of a package of the same
repository (found through `go.mod`). `gofmt`, comments, the spelling of numbers and strings
(`1_000`, `0x10`, a raw tag against a quoted one), `interface{}` against `any`, and the name
of the receiver variable do not matter. What Go facts are not covered is listed under
[What it misses](#what-it-misses).

## How it works

Instead of hashing text, Cogni reads the syntax tree and records small facts:

| Cited code | What Cogni remembers |
|---|---|
| `retries: int = 3` | `retries = 3` inside `Client` |
| `def get(url, timeout=TIMEOUT):` | the parameters, their order and defaults, and the value of `TIMEOUT` |
| `raise ValueError(...)` under `if x < LIMIT:` | the statement, the condition it runs under, and the value of `LIMIT` |

Python is read with its built-in `ast` module and TypeScript with
[tree-sitter](https://tree-sitter.github.io/tree-sitter/). So comments, formatting,
type hints and moved lines do not matter. A changed value, condition or referenced
constant usually does (see the gaps below). If a function moves to another file, Cogni follows it when one
candidate matches and resembles the original.

[docs/HOW_IT_WORKS.md](https://github.com/KCMake/cogni/blob/main/docs/HOW_IT_WORKS.md) explains the whole thing.

## What it misses

**VERIFIED is not proof.** It means the cited facts are still there. Cogni still
says VERIFIED when:

- a check above the cited line is removed, changed or added. Cogni then says so
  (see below) but does not call the memory outdated, because the cited code is
  unchanged. Cite the check itself if the check is the point
- statements are reordered, or another line reassigns or overrides the value
  (including a local variable with the same name as a constant)
- a new statement appears inside cited code, or a new parameter appears beside cited ones
  when the citation does not show the whole parameter list (see "What you can cite")
- TypeScript `export`, `private` or `static` is added or removed
- a type annotation changes (except inside TypeScript interfaces and type aliases)
- a helper function it calls behaves differently
- a constant is not followed: reached through a TypeScript path alias such as
  `@/config`, an enum member, a base class in another package, or shadowed by a
  local variable added above the cited line
- an import is redirected to a module outside the repository
- a decorator is added when only a parameter was cited
- the cited code was deleted but an identical copy already existed elsewhere
  (reported as moved)
- an unconditional `return`, `raise`, `throw`, `break` or `continue` is added above the
  cited statement, or the statement is wrapped in a `try` that swallows errors, or its
  decorators or base classes are reordered, or a class option (`metaclass=`, a
  `@dataclass(...)` argument) or TypeScript `implements` changes. These now carry a
  caution (below) but the memory is still VERIFIED, because the cited code is as it was
- a lowercase module variable that the cited code reads changes (Python follows only
  UPPER_CASE constants; TypeScript follows any). Following lowercase names that are
  assigned once was built and measured, and not kept: on the development projects it
  caught nothing the answer key calls outdated and added 23 flagged memories that are
  still true (`bench/PREREGISTRATION-v4.md`)
- what a surrounding `except` does with an exception that a cited `raise` throws (cite the
  handler too). The `raise` itself is watched, including a changed exception or message
  when a `try` or `with suppress` may swallow it. A memory saved before that fix
  (detector level 4 or lower) is still compared the old way until it is saved again
- a later `def` of the same name replaces the cited one, but the first carries a decorator
  other than `staticmethod`, `classmethod`, `property` or `abstractmethod`, the second
  builds on it (`@name.setter`), or the name is read in between. The plain case is caught
- TypeScript `let` and `var` are not told apart, and `let` or `var` becoming `const` is
  not a change (only `const` becoming `let` or `var` is)
- base classes are reordered (`class A(B, C)` to `class A(C, B)`). This stays a caution,
  not a change: it did not occur in the replay or in the last 1,400 to 1,500 commits of
  the three Python development projects, so there was no data to promote it
- the file is not Python, TypeScript, JavaScript or (with the grammar installed) Go. YAML, JSON, TOML and INI files are checked by
  key path and value, so a value moved under another key is caught, but everything else is
  checked as text (next section), which cannot see a changed condition, a renamed variable
  or a function that moved. A JavaScript file that does not parse, and JavaScript memories saved
  before JavaScript was parsed, are in that group too

Cogni refuses to store text that looks like a secret, but it recognises known token
shapes and names (`SECRET_KEY = "..."`, `password: x` in a config file,
`export DB_PASSWORD=x`, tokens in URLs), not every secret: a plain-word password is not
found. Do not cite files that hold real credentials.

**Cautions.** If you cite `db.delete(user.id)` and someone removes the
`if not user.is_admin: raise` above it, the answer is

```
[3f2a9c10] VERIFIED WITH A CAUTION: the cited code is unchanged, what surrounds it is not.
  only admins can delete a user
  evidence: users.py:2
    no longer before it: if not user.is_admin
```

It covers an early `if` that returns, raises, breaks or continues, and a Python
`assert`, in the same function. Later versions added five more kinds, each with a
one-line reason:

- an unconditional `return`, `raise`, `throw`, `break` or `continue` now comes before the
  cited statement in the same block, so it may never run
- the cited statement now sits inside a `try` whose `except Exception`, bare `except` or
  `catch` never raises again (or a `with suppress(Exception)`), so errors raised there are
  now caught and may be hidden.
  Narrow handlers such as `except KeyError`, and `try/finally`, are not reported
- the decorators of the cited function or class, or of the class around it, were reordered,
  or the arguments of one changed (`@dataclass(frozen=True)` to `@dataclass()`)
- the base classes of the class around the cited code were reordered
- class options such as `metaclass=` or `frozen=True` changed, or TypeScript `implements`
  changed

These are cautions, not detection. Cogni does not work out what the change does, and
whether they are useful to an agent has not been measured. A caution only ever appears
on a memory that is otherwise VERIFIED, and never changes which memories are flagged
outdated (`tests/test_cautions_more.py` checks this against verdicts recorded before
they existed). It also cannot see: code made unreachable by `sys.exit()`, `while True`
or an `if` whose condition is always false; a swallowing `try` that is *removed*; a decorator that is added or removed (when it was not cited); a base class that
is added; or errors swallowed with `.catch(() => {})`.

The first kind appeared on about 0.5% of verified Python memories and 0.3% of
TypeScript ones in the unseen test (0.5 to 2% of those citing a statement). The five
later kinds were measured on the development projects only: they raised the Python share
of exact citations from 0.95% to 1.07% (click, requests, jinja) and changed nothing
for TypeScript (hono, zod, trpc), so for TypeScript they are exercised by hand-written
tests but not yet by real history. Most of the Python increase was Jinja replacing
`with_metaclass(X)` with `metaclass=X`, which changes the syntax and not the behaviour.
Reading a sample from the development projects, the changes looked real, such as a new
argument check; that sample is not committed.

It can say OUTDATED for something still true after a rename it does not follow (it follows
a rename within the same class or file when exactly one place matches; see
[HOW_IT_WORKS](docs/HOW_IT_WORKS.md#renamed-and-moved-code)), an unrelated edit to
a cited object or import list, or a refactor that keeps the behaviour.

Python, TypeScript (`.ts`, `.tsx`, `.mts`, `.cts`), JavaScript (`.js`, `.jsx`, `.mjs`, `.cjs`) and, with the grammar, Go files are parsed. Other files are
checked in one of two weaker ways, and the output says "checked as text only" for the
weakest. None of this changes how Python and TypeScript are checked.

**JavaScript** is read like TypeScript, so everything above about VERIFIED not being proof
applies, and JavaScript has its own gaps:

- there is no type information and no scope analysis: a local variable or parameter that
  shadows a constant is not noticed, and `this` is not resolved
- a CommonJS pattern outside the list above is one statement keyed by its text: `Object.assign(Foo.prototype, {...})`, IIFE and UMD
  wrappers (the statements inside are checked, but the wrapped functions are not scopes),
  `a.b = c.d = function () {}`, computed names such as `app[method] = function () {}`
- a constant is followed through `require` and ES imports of relative paths only, and
  exported constants only when the name is UPPER_CASE; `require` inside a function, dynamic
  `import()`, `package.json` `exports`/`main` and bundler aliases are not followed
- when an exported value is a different thing from a local constant of the same name
  (`const X = 1; module.exports = { X: 2 }`), the local one is what is followed
- JavaScript is read with the TSX grammar, so `a < b > (c)` would be read as a call with a
  type argument (in JavaScript it is two comparisons). No TypeScript-only node occurred in
  1,466 real JavaScript files checked (express, axios and npm's own source), but it is possible
- accuracy is a development number: see the JavaScript section of docs/BENCHMARK.md

**Go** (with the optional grammar) is read like TypeScript, so everything above about
VERIFIED not being proof applies, and Go has its own gaps. There is no type information:

- a method set is not a fact. Methods are declared outside their type and in any file of the
  package, so each method is cited and checked alone; a method added to or removed from a type
  is not noticed by a memory about the type
- a new parameter, field, interface method or struct tag option beside the cited ones is not
  noticed (the whole-parameter-list check above is Python only); the order of struct fields
  is not watched
- what a call does or returns is not followed: a changed signature of a function that the cited
  code calls, interface satisfaction, `x := f()` taking another type, a changed method
  resolution through embedding
- a package-level `var` is followed only when its value is data: literals, names, `pkg.Name`,
  `errors.New("...")` and small composite literals of those. Other variables, functions used
  as values, and `init()` are not
- a name is followed in the same file, in the same folder (test files excluded), and through
  `import "<module>/path"` of the repository's own `go.mod`. Not followed: other modules,
  `vendor/`, `go.work`, dot imports, a package whose declared name differs from the last
  element of its path (without an alias), and a constant that a followed constant reads from
  another file
- a package-level `const` or `var` that moves to another file is reported OUTDATED, not MOVED
  (functions, methods and types that move between files are followed when one candidate
  matches and resembles the original)
- build tags, `//go:generate`, cgo, assembly and generated code are not understood: a file with
  a `//go:build` line is read as it is written
- a struct tag is compared as one string (`json:"a,omitempty"` against `json:"a"` differ; the
  order of options does too)
- a Go file that the grammar cannot read (a syntax error, or syntax newer than the pinned
  grammar) is UNCHECKED, never OUTDATED
- its accuracy is a development number: see the Go section of docs/BENCHMARK.md

**YAML, JSON, TOML and INI** (`.yml`, `.yaml`, `.json`, `.toml`, `.ini`, `.cfg`,
`.properties`, `.editorconfig`, `.gitconfig`) are read by small scanners with no new
dependency. Each cited line is remembered as a key path and a value, such as
`prod.debug = false` or `servers[1].port = 443`. Comments, blank lines, indentation
width, quoting style and key order do not matter. A different value, a key that moved
under another parent, or a key that was removed is OUTDATED, and the message says what
the key is now. Known weaknesses:

- The YAML reader handles plain block YAML (mappings, lists, block scalars, one-line
  flow lists and maps). It gives up on anchors and aliases, merge keys, tags, several
  documents, multi-line plain or quoted scalars, flow collections over several lines,
  tab indentation and files over 60,000 lines. A file it gives up on is checked as
  text, like any other. JSON that is not strictly valid (comments, trailing commas, as
  in `tsconfig.json`) is checked as text for the same reason.
- A list item is found by position. If the list grew or shrank and the same value is
  still at exactly one other position, the answer is VERIFIED WITH A CAUTION ("list
  position changed"), which can be wrong for a list of similar items.
- A key that appears twice is judged by the last value, which is what most loaders
  keep, and gets a caution. TOML defines no such thing and rejects the file on Python
  3.11 and later (where it is then checked as text); on 3.10 Cogni has no TOML reader
  to ask.
- Interpolation, `extends`, includes, defaults and environment overrides are not
  followed. A value read from another file is not watched.
- The check follows the key within the same file only. A config file that was moved or
  renamed is reported as gone, as for any non-code file.

**Everything else** (shell, Dockerfile, Markdown, CSV, ..., and JavaScript that does not parse) is matched as
text. The cited block must appear again with the same leading indentation (other
whitespace is ignored, as are blank lines) and with the same non-blank line before it.
If the block appears only after a different line, the answer is VERIFIED WITH A CAUTION:
"found elsewhere in the file, context differs". It is a caution and not OUTDATED because
code that was merely moved or had a comment added above it looks the same. What it cannot
tell: an identical line elsewhere in the file still verifies (with the caution), a
changed condition or a renamed variable around the cited lines is invisible, and
re-indenting a block (for example wrapping it in a new `if`) is reported as OUTDATED.
`cogni add` prints a note for JavaScript that does not parse, and every check of a text-only citation shows
"(checked as text only)".

Memories written before this change keep the old, looser rule (the cited text anywhere in
the file, whitespace ignored). They are not rewritten; `cogni confirm` or `cogni update`
records the stronger form. The line before the cited block is stored as a hash, so it is
never copied into `.cogni/`.

**A Python file that the running Python cannot parse** is reported as UNCHECKED, never
OUTDATED. Two things cause it and Cogni cannot tell them apart for certain: an edit
broke the file, or it uses syntax newer than the Python doing the checking (a memory made
on Python 3.14 and checked on 3.11, say). The message gives the line where Python gave up
and, when the memory recorded the Python it was written under and that one is newer, says
so. `cogni check` counts these separately and does not fail on them, because nothing is
known to be outdated; read the code yourself, or check with a newer Python. The same
applies when a constant the cited code reads lives in such a file. Citing a name
(`file.py::func`) in an unparseable file is refused; citing line numbers works but is
saved with a warning, because it can only be checked as plain text. A TypeScript file that
the grammar cannot read is still compared as text and reported OUTDATED if the text is
gone. Memories saved before Cogni recorded the Python version get the generic message.

## Safety

- Memories are plain JSON in `.cogni/`, one file each, so they show up in code
  review and rarely conflict in git. A conflicted file is reported, not skipped.
- They contain copies of the cited lines. Cogni refuses files outside the
  repository, files that usually hold secrets, and lines containing well-known key
  formats. That is a safety net, not a guarantee: check before committing `.cogni/`
  to a public repository.
- `.cogni/` can arrive with a cloned repository, so it is treated as untrusted
  input: stored fields are validated, crafted ids cannot touch other files, and
  stored text cannot forge a VERIFIED line.
- Memory text still reaches your agent's context, so a hostile note can try to
  instruct it. With the Claude Code hooks this includes the SessionStart context, which is
  added before your first prompt: the text of up to 10 OUTDATED or MISSING notes is shown
  there, and whoever wrote the repository's `.cogni/` can make a note outdated by citing code
  that does not match. Each note is quoted as data, cut to 220 characters, stripped of
  control characters, quotes and angle brackets, and the whole message is capped below
  Claude Code's 10,000-character limit. That makes it harder for a note to pose as instructions;
  it does not stop a note from saying something false or misleading. Review `.cogni/` in
  repositories you did not write.

## Develop

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
python examples/agent_session.py  # the scripted agent session, also run by the tests
python playground/build.py        # after changing the detector
python bench/stalebench.py path/to/a/python/clone
pip install -e ".[dev,go]"        # the Go grammar; the tests skip the Go ones without it
python bench/stalebench_go.py path/to/a/go/clone  # the Go answer key is bench/go_truth (needs `go`)
npm install --no-save typescript@5  # the TypeScript answer key needs Node
NODE_PATH=node_modules python bench/stalebench_ts.py path/to/a/typescript/clone
NODE_PATH=node_modules python bench/stalebench_js.py path/to/a/javascript/clone
```

## Related work

Other tools and papers also anchor notes to code or check them for staleness, and some
do things Cogni does not. [docs/RELATED_WORK.md](docs/RELATED_WORK.md) compares them
and says what is and is not new here.

## License

MIT
