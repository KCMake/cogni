# Cogni

**Code memory for AI coding agents that knows when it is out of date.**

Agents that remember things about your codebase have a quiet failure: the code
changes and the memory does not. A stale note is worse than no note, because the
agent acts on it with confidence.

Cogni stores each memory with the lines that prove it. Before handing a memory
back, it checks that the proof still holds. It understands Python and TypeScript,
runs locally, calls no AI model and needs no API key.

```
[e0f8c3fd] OUTDATED: the cited code changed. Do not rely on this.
  Client.get times out after 30 seconds
  evidence: client.py:7 changed
    when it was written:
          def get(self, url, timeout=DEFAULT_TIMEOUT):
    no longer found: DEFAULT_TIMEOUT = 30
    it is now: DEFAULT_TIMEOUT = 5
```

The cited line above did not change. The constant it reads did.

## Try it

**In a browser:** open [docs/playground.html](docs/playground.html) and edit code to
see what each method concludes.

**Installed** (Python 3.10 or newer):

```bash
pip install .        # from this folder
cogni demo           # ten-second tour in a temporary folder
```

Use it with Claude Code, in any project:

```bash
claude mcp add --scope user cogni -- cogni mcp
```

The agent gets four tools: `recall`, `remember`, `update_memory` and `forget`.
Agents use memory more reliably when the project asks them to, so add this to your
`CLAUDE.md` or `AGENTS.md`:

```markdown
Use the cogni tools. Call recall before working in an unfamiliar area, and remember
non-obvious facts with the narrowest citation that proves them.
```
You can also use it by hand:

```bash
cogni add "Uploads are capped at 10 MB" -c "app/config.py::MAX_UPLOAD"
cogni recall upload limit
cogni check          # exit code 1 if any memory is outdated, so CI can run it
```

## How well does it work?

Several tools already invalidate memories when code changes. I could not find a
public measurement of how *accurate* the different ways of doing that are, so this
repository includes one: **StaleBench**.

It takes real facts from old commits of open-source projects, jumps forward 25 to
400 commits, works out which facts are still true, and asks each method which
memories it would flag.

Each language was measured on projects that were not used to design the method:

| Test set | Checks (outdated) | Method | Outdated memories caught | True memories wrongly flagged |
|---|---|---|---|---|
| Python: 6 projects | 20,241 (1,799) | **Cogni** | **97.2%** | **2.5%** |
| | | search for the cited text | 96.5% | 9.4% |
| TypeScript: 5 projects | 23,696 (632) | **Cogni** | **98.3%** | **1.1%** |
| | | search for the cited text | 69.8% | 1.8% |

95% intervals for Cogni: Python 94.3 to 99.4% caught and 1.9 to 3.2% wrongly
flagged; TypeScript 97.1 to 99.5% and 0.7 to 1.7%.

![False alarm rate by method, Python test set](docs/false-alarms.svg)

Three things that came out of the Python study:

1. **Hashing the whole file is nearly useless as a signal.** It flagged 73% of
   memories that were still true (43% on TypeScript).
2. **How narrowly you cite matters about as much as the method.** Cogni's false
   alarms were 2.5% when citing the exact lines, 9% with three extra lines on each
   side, and 26% when citing the whole function.
3. **Checking only the cited lines misses changes made elsewhere.** For defaults
   written as named constants, tracking the constant raised the catch rate from
   46% to 91% (33 outdated cases, so treat the exact figures loosely).

Read [docs/BENCHMARK.md](docs/BENCHMARK.md) for the method, full tables and
limits. The most important limits:

- The facts are structural (defaults, constants, methods, base classes, calls,
  raises). Claims about runtime behaviour are not measured.
- The comparison methods are my own minimal versions of each idea, not the
  existing tools themselves.
- Fact checking covers Python and TypeScript (`.ts`, `.tsx`, `.mts`, `.cts`).
  JavaScript and other files fall back to text search.
- Type annotations are ignored, so changing only a type does not flag a memory.
  Interfaces and type aliases are the exception: there the types are the facts.

## How it works

Instead of hashing text, Cogni reads the syntax tree and records small facts:

| Cited code | What Cogni remembers |
|---|---|
| `retries: int = 3` | `retries = 3` inside `Client` |
| `def get(url, timeout=T):` | the parameters and defaults of `get`, and the value of `T` |
| `raise ValueError(...)` under `if x < 0:` | the statement and the condition it runs under |

Python is read with its built-in `ast` module and TypeScript with
[tree-sitter](https://tree-sitter.github.io/tree-sitter/). So comments, formatting,
type hints and moved lines do not matter. A changed
value, condition or referenced constant does. If a function moves to another file,
Cogni follows it, but only if exactly one place matches and it resembles the
original.

[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) explains the whole thing in plain
English.

## Safety

- Memories are plain JSON in `.cogni/`, one file each, so they show up in code
  review and rarely conflict in git.
- They contain copies of the cited lines. Cogni refuses files outside the
  repository, files that usually hold secrets, and lines containing well-known key
  formats. That is a safety net, not a guarantee: check before committing `.cogni/`
  to a public repository.
- `.cogni/` can arrive with a cloned repository, so it is treated as untrusted
  input: crafted ids cannot touch other files, and memory text cannot forge a
  VERIFIED label.
- Memory text still reaches your agent's context, so a hostile note can try to
  instruct it. Review `.cogni/` in repositories you did not write.

## Develop

```bash
pip install -e ".[dev]"
pytest
python playground/build.py        # after changing the detector
python bench/stalebench.py path/to/a/python/clone
npm install typescript@5            # the TypeScript answer key needs Node
NODE_PATH=node_modules python bench/stalebench_ts.py path/to/a/typescript/clone
```

## Related work

[GitHub Copilot Memory](https://docs.github.com/en/copilot/concepts/agents/copilot-memory)
stores citations and has the agent verify them before use.
[Kage](https://github.com/kage-core/Kage),
[Mnemolith](https://hnshowcase.com/post/50199581/mnemolith-ai-coding-memory-that-goes-stale-when-your-code-ch),
[memreckon](https://github.com/ranadhir19/memreckon) and
[Verified Repo Memory](https://github.com/cognitivemyriad/mcp-verified-repo-memory)
are open-source takes on the same problem. Cogni's contribution is the
measurement and the method it led to.

## License

MIT
