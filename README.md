# Cogni

**Code memory for AI coding agents that knows when it is out of date.**

Agents that remember things about your codebase have a quiet failure: the code
changes and the memory does not. A stale note is worse than no note, because the
agent may act on it with confidence.

Cogni stores each memory with the lines that prove it. Before handing a memory
back, it checks that the proof still holds. It understands Python and TypeScript,
runs locally, calls no AI model and needs no API key.

```
[73a999e7] OUTDATED: the cited code changed. Do not rely on this.
  Client.get times out after 30 seconds
  evidence: client.py:7 changed
    no longer found: DEFAULT_TIMEOUT = 30
    it is now: DEFAULT_TIMEOUT = 5
    when it was written:
          def get(self, url, timeout=DEFAULT_TIMEOUT):
```

The cited code is unchanged in meaning. The constant it reads changed. (Output shortened.)

## Try it

**In a browser:** download [docs/playground.html](docs/playground.html), open it and
edit code to see what each method concludes.

**Installed** (Python 3.10 or newer). From this folder:

```bash
pipx install .       # or: uv tool install .
cogni demo           # ten-second tour in a temporary folder
```

Either command puts `cogni` on your PATH, which the agent needs (run `pipx ensurepath`
if your shell cannot find it). With Claude Code:

```bash
claude mcp add --scope user cogni -- cogni mcp
```

The agent gets four tools: `recall`, `remember`, `update_memory` and `forget`.
Agents may skip memory tools unless the project tells them to use them, so add this to your
`CLAUDE.md` or `AGENTS.md`:

```markdown
Use the cogni tools. Call recall before working in an unfamiliar area, and remember
non-obvious facts with the narrowest citation that proves them.
```

## By hand

```bash
cogni add "Uploads are capped at 10 MB" -c "app/config.py::MAX_UPLOAD"
cogni recall upload limit
cogni check                  # exit code 1 if any memory is outdated, for CI
cogni confirm <id> -c app/config.py:12   # still true, though the code changed
cogni update <id> "..." -c app/config.py:12
cogni forget <id>
```

| Cite | Meaning |
|---|---|
| `app.py:12` or `app.py:12-14` | those lines |
| `app.py::Client.retries` | one assignment |
| `app.py::fetch(timeout)` | one parameter |
| `api.ts::Client.fetch` | a whole function or class |

A citation can cover at most 80 lines. Narrow ones raise far fewer false alarms.

## How well does it work?

Several tools already invalidate memories when code changes. I could not find a
public measurement of how *accurate* the different ways of doing that are, so this
repository includes one: **StaleBench**. It takes facts from old commits of
open-source projects, jumps forward 25 to 400 commits, works out which facts are
still true, and asks each method which memories it would flag.

Two sets of five projects per language were each named in a local commit before they were
downloaded, with the method frozen first (a record of the order of work, not independent
proof; the history was later rewritten to remove private notes). Citing exactly the lines that prove each
fact:

| Test set | Checks (outdated) | Method | Outdated caught | True wrongly flagged | Warnings that were right |
|---|---|---|---|---|---|
| Python, set 1 (aiohttp, pydantic, scrapy, celery, black) | 21,868 (608) | **Cogni** | **99.5%** | **1.7%** | **62%** |
| | | search for the cited text | 78.5% | 4.4% | 34% |
| | | the same, following moved files | 77.5% | 4.4% | 33% |
| Python, set 2 (pytest, sphinx, fastapi, DRF, Pillow) | 21,900 (558) | **Cogni** | **96.4%** | **1.6%** | **61%** |
| | | search for the cited text | 83.3% | 5.4% | 29% |
| | | the same, following moved files | 79.2% | 3.8% | 35% |
| TypeScript, set 1 (TypeORM, Drizzle, RxJS, MobX, Socket.IO) | 17,684 (1,228) | **Cogni** | **98.8%** | **2.9%** | **72%** |
| | | search for the cited text | 86.7% | 12.5% | 34% |
| | | the same, following moved files | 83.6% | 6.5% | 49% |
| TypeScript, set 2 (vitest, zustand, TanStack Table, Svelte, Nuxt) | 14,765 (1,044) | **Cogni** | **99.6%** | **1.5%** | **83%** |
| | | search for the cited text | 89.5% | 4.5% | 60% |
| | | the same, following moved files | 84.2% | 3.4% | 65% |

![False alarm rate by method, Python test set 1](docs/false-alarms.svg)

Read these numbers with their limits:

- **"Outdated" is the answer key's judgement.** In a small audit of TypeScript labels,
  independent judges agreed with the key on only 6 of 14 "outdated" ones, so catch
  rates are relative to a strict key (details in docs/BENCHMARK.md).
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
- **No benefit to agents has been shown.** A [small pilot](bench/agents/RESULTS.md)
  found none: agents that could cheaply re-read the code answered correctly with
  or without notes.

[docs/BENCHMARK.md](docs/BENCHMARK.md) has the method, full tables and history.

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

[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) explains the whole thing.

## What it misses

**VERIFIED is not proof.** It means the cited facts are still there. Cogni still
says VERIFIED when:

- a check above the cited line is removed, changed or added. Cogni then says so
  (see below) but does not call the memory outdated, because the cited code is
  unchanged. Cite the check itself if the check is the point
- statements are reordered, or another line reassigns or overrides the value
  (including a local variable with the same name as a constant)
- a new statement or a new required parameter appears inside cited code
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
- a parameter becomes keyword-only or positional-only and only that parameter was cited;
  a lowercase module variable that is read changes (Python follows only UPPER_CASE
  constants; TypeScript follows any)
- the file is neither Python nor TypeScript: those are matched as text with whitespace
  ignored, so moving a YAML line under another key still verifies
- the memory was written with a newer Python than the one checking it, and the file uses
  syntax the older one cannot parse; that file then reports OUTDATED instead of unchecked

Cogni refuses to store text that looks like a secret, but it recognises known token
shapes and names such as `SECRET_KEY = "..."`, not every secret. Do not cite files that
hold real credentials.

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
  `catch` never raises again (or a `with suppress(Exception)`), so a failure is silent.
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

It can say OUTDATED for something still true after a rename, an unrelated edit to
a cited object or import list, or a refactor that keeps the behaviour.

Python and TypeScript (`.ts`, `.tsx`, `.mts`, `.cts`) files are parsed; other files are
checked by searching for the cited text.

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
  instruct it. Review `.cogni/` in repositories you did not write.

## Develop

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
python playground/build.py        # after changing the detector
python bench/stalebench.py path/to/a/python/clone
npm install --no-save typescript@5  # the TypeScript answer key needs Node
NODE_PATH=node_modules python bench/stalebench_ts.py path/to/a/typescript/clone
```

## Related work

[GitHub Copilot Memory](https://docs.github.com/en/copilot/concepts/agents/copilot-memory)
stores citations and has the agent verify them before use.
[Kage](https://github.com/kage-core/Kage),
[Mnemolith](https://hnshowcase.com/post/50199581/mnemolith-ai-coding-memory-that-goes-stale-when-your-code-ch),
[memreckon](https://github.com/ranadhir19/memreckon) and
[Verified Repo Memory](https://github.com/cognitivemyriad/mcp-verified-repo-memory)
are open-source takes on the same problem. What this project adds is the
measurement and the method it led to.

## License

MIT
