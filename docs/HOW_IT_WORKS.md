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

## Go

Go is read like TypeScript: tree-sitter with the optional `tree-sitter-go` grammar
(`pip install 'cogni-memory[go]'`), and `golang.py` turns the tree into the same units. Three
things differ.

- **Types are content.** A Go signature has no meaning without its types, so `param n=<type>`,
  `result 0=<type>`, struct fields (`Name = <type>|<tag>`) and interface methods keep them.
  `a, b int` and `a int, b int` are the same two facts; `interface{}` and `any` are the same
  type; a raw tag and a quoted one are the same string.
- **Const groups.** A `const` that repeats the line above (`Green`, `Blue` under `Red Color =
  iota`) is recorded with the expression it repeats and its position in the group, so inserting
  or reordering members changes the ones after them. A `const` also records that it is one: a
  `var` that becomes a `const` with the same value is not a change, the reverse is.
- **Names are followed through the package, not through imports of the same file.** A name the
  cited code reads (and the function does not declare itself) is looked up in the file, then
  in the other non-test files of the same folder, and `pkg.Name` through the `go.mod` of the
  repository. `var`s are followed when their value is data (literals, names, `errors.New("x")`).

If the grammar is not installed, `parse` returns nothing, a Go citation is stored as text and
says so on every check, and a memory written with the grammar is reported UNCHECKED with the
install command. The fact keys of Go are as of detector level 5 and not versioned separately,
so changing one needs a new level. The answer key for the benchmark is a Go program using
go/ast (`bench/go_truth/`); see [BENCHMARK.md](BENCHMARK.md#go-on-the-development-projects-not-a-result).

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
   - a fingerprint of the enclosing class, to recognise it if it moves, and one of the cited
     symbol with names taken relative to it (`sshape`), to recognise it under another name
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

## JavaScript

JavaScript (`.js`, `.jsx`, `.mjs`, `.cjs`) goes through the same collector as TypeScript
(`typescript.py`), reading the file with the **TSX grammar** that `tree-sitter-typescript`
already provides. The alternative, `tree-sitter-javascript` as an optional extra, was tried
and not used:

- Both grammars parse the same files. On 1,466 real JavaScript files (express, axios and npm's
  own source) the TSX grammar had 2 parse errors and `tree-sitter-javascript` 1; on express and
  axios (399 files) both had none. One of the two TSX failures is a variable named
  `interface` (a keyword in TypeScript) in npm's `qrcode-terminal.js`; the other file fails on
  both grammars, and Flow annotations fail on both.
- The TS grammar's JSX-less variant fails on JSX, which is common in `.js` files, so the TSX
  variant is the one used for every JavaScript extension. Class fields, `static` blocks,
  `#private` members, getters and setters, JSX and its comments all parse and give the same
  facts as TypeScript's.
- `tree-sitter-javascript` names its nodes differently (parameters, class heritage, fields),
  which would need a second collector to keep in step with the first. TSX needs none and adds
  no dependency.
- What TSX gets wrong: `a < b > (c)` is read as a call with a type argument. No node that only
  TypeScript has (`type_arguments`, `as_expression`, ...) occurred in the 1,466 files.

With `js=True` the collector also understands CommonJS at module level: `module.exports =
{...}` and `export default {...}` make a scope whose properties can be cited;
`exports.x = ...`, `module.exports.x = ...`, `Foo.prototype.m = function () {}` and
`app.use = function () {}` make a function scope named by the assigned path (`.prototype`
dropped), so parameters and defaults can be cited; `exports = module.exports = x` is one
export. `const x = require("./m")`, `const { a, b: c } = require("./m")` and
`require("./m").a` are recorded as imports, so a constant read through them is followed into
`m` (relative paths, `.js`/`.mjs`/`.cjs`/`.jsx`, `index.js`), and `exports.NAME`,
`module.exports = { NAME }` and `const NAME` give the same dependency key, so rewriting one as
another is not a change. In JavaScript only, an UPPER_CASE `var` or `let` is a constant (old
code has no `const`), and the default of a whole destructured parameter (`({a, b} = {})`) and
nested destructuring defaults are facts. These are gated to JavaScript so TypeScript keys do
not change; a replay of hono, zod and tRPC (3 start points, jumps 25 and 100) gave identical
rows before and after.

JSDoc blocks are comments and are ignored like any other. A file that does not parse (Flow, for
example) is saved as text with a warning and checked as text only.

**Detector level 6.** JavaScript anchors used to be text-mode (`tkind: "text"`, no facts) and
still are when read: a `.js` anchor with a `tkind` is checked as text, never against the new
facts, so no old memory gains or loses a flag. Saving it again (`cogni confirm` or `update`)
records parsed facts at level 6. The level exists so that an older Cogni, which would read a
parsed `.js` anchor as unparseable, instead says "written by a newer Cogni". Levels 5 and 6 are
the same vocabulary for Python and TypeScript.

## The whole parameter list

A fact only says that something is still there, so a parameter added beside the cited ones
used to go unnoticed. When a Python citation shows every parameter line of a def (the first
parameter other than `self`/`cls` through the last one, or its default) and stays inside the
header (first decorator to the line before the body), `anchor.signatures` also holds the
list as one key: positional parameters in order with their kind, keyword-only ones as a set,
the names of `*args` and `**kwargs`; defaults, type hints and layout are not in it. A
different key is reported as a lost fact, `parameters (a, b)` against `parameters (a, b, c)`.
The key is stored in its own field, not in `facts`, so an older Cogni ignores it instead of
reading a fact it does not know as a change, and an anchor without it is checked as before:
the detector level is not changed. Not covered: a citation of part of a multi-line signature
or of the body as well, a one-parameter citation (`f(name)`), a def with no parameter besides
`self`/`cls`, and any language other than Python. The cost: a note about one parameter that
cites a one-line `def` also watches its neighbours.

## What counts as a different fact (detector version 4)

A fact's key is its identity, so anything the key leaves out cannot make a memory
outdated. Version 4 puts four more things into it:

- **Parameter kind.** `param` (either way), `posonly` (before `/`) and `kwonly` (after
  `*`) are different facts, so `def f(a, b=1)` becoming `def f(a, *, b=1)` is a change to
  `b`. A parameter becoming more permissive counts too (`kwonly` back to `param`).
- **`async for` and `async with`** are not `for` and `with`. As before, a plain `with` or
  loop may be added around code without flagging it, but not swapped for the async form.
- **A def that a later def replaces.** When a plain `def m` is followed in the same block
  by another `def m`, only the second runs, so the first one's facts are set aside (they
  are kept in `Parsed.shadowed`, not in `units`). Not when the first has a decorator that
  might register it (`@app.get`, `@overload`) or the second builds on it (`@m.setter`,
  `@m.register`), or when the name is read between the two.
- **TypeScript `const`.** A `const x = value` also records `const x`, on its first line, so
  turning it into `let` or `var` loses a fact. Going the other way adds one and loses
  nothing. Functions and classes assigned to a `const` are exempt, since `const f = () =>
  {}` becoming `function f() {}` is a style change. The `const` fact is kept out of the
  fingerprints that recognise moved code (`shape_of`, `symbol_ast_form`); an early version
  that put it in made some moved objects and functions look unrelated and raised four
  false alarms on the TypeScript development projects before it was fixed.

Three correctness fixes were made before the detector was frozen (detector level 5, still
described as version 4):

- **A `raise` that a handler may swallow.** The key used to be just `caught by X`, so what
  was raised could change unseen. It is now `<the raise> caught by X`. Moving the raise into
  or out of the handler, or changing what the handler catches, is still a change, as it was.
- **Empty JSX expressions.** `{/* comment */}` and `{}` between JSX children parse as an
  expression with nothing in it; they are skipped, and JSX text is compared word by word so
  that a comment between two words changes nothing.
- **Memory-file validation.** `symbol_text_hash` and `symbol_ast_hash` must be text.

Anchors record the version that wrote them (`detector`, 6 now, absent in older files).
When an older anchor is checked, the current tree is first described the way it was
when the anchor was written. Level 4 anchors get `as_written_before_v5` (a swallowed raise
is `caught by X`) and TypeScript is read with `before_v5=True` (JSX comments count). Anchors
below level 4 get `as_written_before_v4`, which also undoes level 5: every parameter is
`param`, `async for` is `for`, replaced defs still count. So a memory saved by an earlier
Cogni neither gains new flags nor loses old ones. The cost is that old memories do not get the new checks until they are
saved again. A memory saved by version 4 and read by version 3 would see keys it does not
know, so read it with version 4.

Two things were tried and left as they were. Following lowercase module variables that
are assigned once (the Python side follows only `UPPER_CASE`) found nothing the answer
key calls outdated on the development projects and flagged 23 memories that are still
true. Base-class order stays a caution, because in the replay and in the recent
history of the Python development projects it never changed.

## Renamed and moved code

When the cited facts are no longer in the cited scope, Cogni asks, in this order, whether the
code went somewhere else. Each step can only turn OUTDATED into MOVED, never the reverse, and a
step that is not sure answers nothing, which leaves the ordinary answer.

1. **The file git moved.** If the cited file is gone and the working tree's git history
   (`git log -M` over the last 1,000 commits, and uncommitted `git diff -M`) says where it
   went, the facts are looked for there first, before guessing by name.
2. **The same facts in one other file** (existing): the whole function or class is gone from the
   file, exactly one other file has all the cited facts, and it looks like the original.
3. **A renamed symbol** (`renames.py`). Say the memory cites something in `Client.send`, which
   no longer exists. In the same file (or the file git moved to) Cogni looks for a scope whose
   fingerprint matches, taken relative to the symbol so that the name is left out. Two grades:
   *exact* (the syntax tree of the cited symbol is identical, at least 3 facts) and *fuzzy* (at
   least 75% of the old facts are present and at least 60% of the new ones were there; needs the
   `sshape` that anchors save now, at least 6 facts; an older anchor gets fuzzy only for a
   top-level function or class, through its older fingerprint). A candidate is accepted only if
   it has the same parent, a name that the old fingerprint of the enclosing class does not
   already hold, and is the only candidate; the name did not become private (`_x`, `#x`); and the
   memory cites something besides the `def` line (a citation of nothing but the definition is
   about the name). If a *class* was renamed and the memory cites a method in it, the new class
   must also still resemble the old one (half of its fingerprint).
4. **The cited facts are read against the match.** All there: MOVED, with `renames` set and
   the output saying `renamed: Client.send -> Client.dispatch`, and `confirm` re-anchors under the new
   name. Some different: the memory is OUTDATED with the changed fact named and the rename
   mentioned. The guard, loop, exit and whole-parameter-list checks run on the renamed scope, so a changed
   condition or parameter list after a rename is still caught (a rename plus a changed parameter
   list is OUTDATED, never MOVED-clean, when the citation shows the whole list).
5. **A renamed member** of a class or object (`scheme = 'https'` to `url_scheme = 'https'`): the
   value is the same, the old name is gone, the new name shares a word with it, and it is not in
   the old fingerprint of that class or object. Module-level constants are not followed (nothing
   says whether the new name was already there).
6. **A constant moved to another module and imported back**: when every cited fact is a module
   constant that the file now imports from one other module with the same value.

Not followed: a rename to another class or into a file git did not move (two candidates in
different files are never guessed between); a renamed parameter; a symbol that became private;
two candidates with the same shape; a body that changed too much; deleted code whose identical
copy was already elsewhere (that case is still reported as moved, as before). Which of these
matter on real history has been measured only on the development projects
([BENCHMARK](BENCHMARK.md#rename-following-on-the-development-projects-not-a-result)). The same
rules work for Go because they use only scopes and facts, but that was not tested.

Rename following changed no fact key, so it did not raise `DETECTOR_LEVEL` (now 6, from JavaScript). Anchors written before this have no
`sshape`; they are still followed when the syntax tree is exactly the same, and for fuzzy
matches only for top-level symbols.

## Where each piece lives

| File | Job |
|---|---|
| `evidence.py` | Python code to facts; the heart of it |
| `typescript.py` | TypeScript and JavaScript code to the same facts |
| `golang.py` | Go code to the same facts (optional grammar) |
| `detectors.py` | are the facts still there? |
| `renames.py` | the cited code under another name, or in a file git moved |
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
