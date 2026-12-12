# How Cogni works

## The problem

AI coding agents forget everything between sessions. Memory tools fix that and
create a new problem: the note says "timeout is 30 seconds", someone changes it to
5, and the agent still believes 30.

## The idea

Save *proof* with each note, and re-check the proof before trusting the note.

The hard part is what "re-check" means:

- "Did the file change?" cries wolf. Files change constantly for unrelated reasons.
- "Is line 42 still the same?" cries wolf when anything above it is added.
- "Is that text still somewhere in the file?" is better, but breaks on
  reformatting and misses changes elsewhere.

Cogni asks: **are the facts in those lines still true of the same function?**

Anchoring a note to code and re-checking it is not new; other tools do it with file,
symbol or snippet hashes. [RELATED_WORK.md](RELATED_WORK.md) compares them with Cogni,
including what they do better.

## Syntax trees

Python can turn source code into a tree of its meaning with the built-in `ast`
module. These three lines state the same fact:

```python
retries = 3
retries = 3  # try a few times
retries: int = 3
```

The first two give identical trees. The third adds a type hint, which Cogni
deliberately drops. Comparing trees instead of text makes style changes invisible.

For TypeScript the tree comes from [tree-sitter](https://tree-sitter.github.io/tree-sitter/),
a parsing library that editors use for highlighting. Two things needed extra care:
callbacks (a change inside one should not flag the call around it) and timing (a
`throw` moved into a getter now runs later, so it is a real change).

## One memory, start to finish

1. The agent calls `remember("Client retries 3 times", ["client.py:5"])`.
2. Cogni parses `client.py` and finds what is on line 5.
3. It records an **anchor**:
   - the fact: `retries = 3`, inside `Client`
   - what it runs under: conditions, loops, `with` blocks, `finally`
   - the `UPPER_CASE` constants it reads, including those in the surrounding
     conditions. It follows `from x import NAME`, `from x import *`, `module.X`,
     `self.X` (also through base classes) and TypeScript re-exports, but not every
     path (the
     [known gaps](BENCHMARK.md#known-wrong-answers-in-the-detector))
   - a fingerprint of the enclosing class, to recognise it if it moves
4. The anchor is saved as JSON in `.cogni/memories/<id>.json`.
5. Later, `recall("retries")` finds the memory by keyword, re-parses the current
   code and labels it VERIFIED, OUTDATED or UNCHECKED.

The conditions that enclose the cited code must stay the same. A `with`, loop or
`finally` may be added around it, but removing one flags the memory. A `raise`
that becomes catchable by a surrounding `try` flags it too. Checks that come
*before* the cited code without enclosing it, such as `if not admin: raise`, do
not make a memory outdated, because the cited code itself is as it was. If one is
removed, changed or added, Cogni answers "verified with a caution" and names it.

The same answer is given for five other changes around code that is itself unchanged:
an unconditional `return`, `raise`, `break` or `continue` added above it in the same block
(so it may be dead code); it newly sitting inside a `try` that swallows errors (a broad
`except`, a `catch` that never throws, `with suppress(Exception)`); reordered decorators or
base classes; a changed decorator argument or class option such as `metaclass=`; and a
changed TypeScript `implements`. The first two ride on the `exits` list that the early
checks use (their keys start with `~`); the others come from a separate `layout` record
(scope, kind, ordered items). Neither is part of the facts, so neither can make a memory
outdated. Anchors saved before these records existed (`caution_level` 0) are not compared
on the new ones. These are cautions, not detection, and whether they help an agent has not
been measured.

## Where each piece lives

| File | Job |
|---|---|
| `evidence.py` | Python code to facts; the heart of it |
| `typescript.py` | TypeScript code to the same facts |
| `detectors.py` | are the facts still there? |
| `store.py` | save, load and search memories |
| `worktree.py` | read files safely: no secrets, nothing outside the repository |
| `cache.py` | size-bounded cache for parsed files |
| `server.py` | lets agents call Cogni over MCP |
| `cli.py`, `render.py` | the command and its output |
| `bench/` | StaleBench and the agent experiment |

**MCP** (Model Context Protocol) is a standard way to give agents tools. A server
lists functions and the agent calls them.

Search uses **BM25**, a keyword ranking: a note scores higher when it contains the
query's words, more so when those words are rare.

## Design choices

**No embeddings.** Checking truth is not a similarity problem. `timeout = 30` and
`timeout = 5` are very similar, and one of them makes the memory false.

**No language model.** It would cost money, need a key and answer differently on
different runs. Cogni does the cheap, repeatable check and shows the agent what
changed so the agent can judge.

**Prefer OUTDATED where the check can tell.** A false alarm costs a re-read. A false
VERIFIED means acting on something untrue. Some changes are not detected at all (see
the known gaps in BENCHMARK.md).

To see how these choices compare with other tools, and which of them already existed,
read [RELATED_WORK.md](RELATED_WORK.md).
