# Related work

Notes that an AI coding agent keeps about a codebase go stale when the code changes.
Several projects, products and papers deal with that. This page says what each one
does about it, how it differs from Cogni, and where it does something Cogni does not.

## What is not new, and what is

**Not new:** anchoring a note to code, re-checking the anchor before the note is used,
and flagging or withholding notes whose code changed. GitHub Copilot Memory, limpet,
Kage, robo-cortex, Mnemolith, Verified Repo Memory and sdl-mcp all do a version of it,
and some do it without an AI model. Cogni does not claim the idea.

**What Cogni adds:**

- The re-check compares *facts read from the syntax tree* (a default value, a
  parameter, a condition the code runs under, the value of a constant it reads), not a
  hash of the file, the symbol or the lines. Reformatting, comments, type hints and
  moved code do not trigger it. Changing a constant that the cited line reads does.
- It is deterministic and uses no AI model.
- It comes with a benchmark, [StaleBench](BENCHMARK.md), run on 30 projects (three sets of ten, Python and TypeScript) named
  before the method was run on them (a record of the order of work, not independent proof),
  which reports how many outdated notes are caught
  and how many still-true notes are wrongly flagged, for Cogni and for simple hash and
  text-search baselines.

**What Cogni does not have:**

- Evidence that agents do better with it. A [pilot](../bench/agents/RESULTS.md) of 12
  small-model agents showed no measurable difference and was too small to conclude anything; a
  larger study was judged not feasible as designed
  ([STAGE0-RESULTS.md](../bench/agents/STAGE0-RESULTS.md)). Some of the works below report agent results of some kind
  (small, and from their own authors).
- Wide language support. It parses Python, TypeScript and JavaScript, and Go with an optional extra.
- A measured comparison with the tools below. StaleBench compares Cogni with minimal
  re-implementations of the *ideas* (file hash, symbol hash, AST hash, text search),
  written for that study. They are not these tools, which may do more. Nothing here
  shows that Cogni is more accurate than any of them.
- Proof that a VERIFIED note is true. It means the cited facts still exist. The cases
  where it is wrong are listed in the [README](../README.md#what-it-misses) and in
  [BENCHMARK.md](BENCHMARK.md#known-wrong-answers-in-the-detector).
- The benchmark's answer key is an author-written strict one (see
  [How far to trust the answer key](BENCHMARK.md#how-far-to-trust-the-answer-key)), and it
  covers structural facts in open-source libraries only.

## How this page was checked

Each tool and paper below was looked up on the page linked next to it in December
2026, and each claim about it comes from that page. Some pages were read as copies held
by a fetch service, dated between September and December 2026, so a page may have
changed since. None of these tools was installed or run. A statement that a page
"does not mention" something means only that: the tool may do it anyway. Where this page
says nothing about a number, no number was found on the page.

## Tools that anchor notes to code

| Tool | How it detects change | Language and license (as stated) | Agent-outcome measurement on its page |
|---|---|---|---|
| [GitHub Copilot Memory](https://docs.github.com/en/copilot/concepts/agents/copilot-memory) | checks the stored citation against the current branch | part of GitHub Copilot | none stated |
| [limpet](https://glama.ai/mcp/servers/KSym04/limpet) | hash of the normalized syntax tree of the symbol | Rust, MIT; 11 grammars | token-use benchmark on a small fixture; no accuracy figures found |
| [Kage](https://github.com/kage-core/Kage) | checks that cited files and code still match | GPL-3.0-only | self-reported benchmarks |
| [robo-cortex](https://dev.to/robotellimited/why-i-built-a-git-anchored-memory-for-ai-coding-agents-4mdl) | git blob hash of linked files | no LLM in the check | author's A/B, 30 sessions |
| [Mnemolith](https://hnshowcase.com/post/50199581/mnemolith-ai-coding-memory-that-goes-stale-when-your-code-ch) | git blob hash of linked files | not stated | none stated |
| [Verified Repo Memory](https://github.com/cognitivemyriad/mcp-verified-repo-memory) | hash of the cited snippet | MIT | none mentioned |
| [sdl-mcp](https://www.mintlify.com/GlitterKill/sdl-mcp/guides/development-memories) | memories linked to symbols flagged when the index refreshes | not stated | none stated |

### GitHub Copilot Memory

- **What it does about staleness:** its documentation says repository facts "are stored
  with citations pointing to the code that supports them", and that Copilot "checks those
  citations against the current branch to confirm the information is still accurate"
  before using a fact; only validated facts are used. Stored facts and preferences that
  go unused are deleted after 28 days. It is used by Copilot cloud agent, Copilot code
  review, Copilot CLI and agentic autofix.
- **How it differs from Cogni:** it is a feature of GitHub Copilot, not a separate tool
  that works with any MCP agent. The page does not say how a citation is checked, so
  whether the check is comparable to Cogni's is unknown. It publishes no accuracy
  figures on that page.
- **What it does better:** it is integrated into a product people already use, it has
  controls for repository owners to review and delete stored facts, and it has enterprise
  administration. Cogni has none of these.

### limpet

- **What it does about staleness:** each memory is anchored to "a normalized AST hash of
  the code it describes". Editing the function marks the memory stale (for example
  `body_edited`); a renamed symbol or moved file is followed; reverting the change heals
  the memory.
- **How it differs from Cogni:** it compares a hash of the whole symbol, so any
  meaningful edit to the body marks the memory stale. Cogni compares the specific facts
  the note cited, which is why it can ignore an edit elsewhere in the same function. That
  difference is a design choice; no comparison of the two was run, so which flags fewer
  wrong notes is not known.
- **What it does better:** it supports 11 languages at symbol level (PHP, JavaScript,
  TypeScript, Python, Rust, C/C++, Go, Java, Ruby, C#, Bash), with file-level anchors
  for other files. It follows renames and moves, and heals on revert. Cogni answers
  OUTDATED after some renames when the note is still true (see
  [known wrong answers](BENCHMARK.md#known-wrong-answers-in-the-detector)). It ships as one
  binary.

### Kage

- **What it does about staleness:** memories cite code, and the citations are checked "at
  write time, at recall time, and when a diff changes the code". A memory citing a file
  that does not exist is rejected. Memory that no longer matches is withheld. A
  `kage pr check` command flags memories affected by a diff.
- **How it differs from Cogni:** from the page, citations are to files. How finely it
  compares them was not stated. Its published benchmark figures are self-reported and
  the page does not independently verify them; this page does not repeat them.
  Cogni labels a stale memory OUTDATED and shows what changed, rather than withholding it.
- **What it does better:** it checks when a memory is written, and has a command aimed at
  pull requests. Cogni's equivalent is `cogni check`, which exits with code 1 if a memory
  is outdated; it does not look at a diff. Kage is licensed GPL-3.0-only (releases before
  the switch were MIT), which matters if you want to embed it; Cogni is MIT.

### robo-cortex

- **What it does about staleness:** a memory can link to files, recorded at the file's
  git blob hash. When the file changes, the memory is flagged `needs_review` at the
  next retrieval, and heals if the change is reverted. The page says there is "no LLM
  judgment call in the loop".
- **How it differs from Cogni:** it hashes whole files, so any change to a linked file
  flags the memory, including formatting and unrelated edits. Cogni's
  [benchmark](BENCHMARK.md) shows that a whole-file hash flags about 58% to 60% of true
  memories on its first Python and TypeScript test sets (59.7% and 57.8%), though robo-cortex's links may be coarser or finer than the
  baseline's citations and no run of robo-cortex itself was made.
- **What it does better:** it reports an agent experiment, which Cogni lacks: 30 sessions
  on 3 bugs from its own repository, with Claude Haiku 4.5, found identical fix quality
  (30 of 30 correct) and about 12% fewer fresh tokens with memory. The author lists the
  limits: one model, one well-documented codebase, three task types. That experiment
  tests memory in general, not the staleness check alone.

### Mnemolith and Verified Repo Memory

- **What they do about staleness:** Mnemolith stores each linked file's git blob hash
  and, if the contents change, "committed or not", sets the memory aside and flags it for
  review. Verified Repo Memory hashes the exact cited snippet, marks a memory
  STALE or MISSING and omits it if the code changed or was deleted, relocates the
  citation if the snippet moved, and expires memories after 28 days by default.
- **How they differ from Cogni:** the check is a hash of a file or snippet, not a
  comparison of facts. Neither page mentions a benchmark.
- **What they do better:** Verified Repo Memory relocates a citation when the snippet
  moved, and its page says it makes no network calls and expires unused memories by
  default. Mnemolith flags changes that are not yet committed. For files Cogni does not
  parse (anything except Python, TypeScript, JavaScript and, with the extra, Go; config files are
  read by key path), Cogni falls back to matching the cited text, so there the
  approaches are close.

### sdl-mcp

- **What it does about staleness:** memories link to code symbols. "When
  `sdl.index.refresh` runs, memories linked to changed symbols are automatically flagged
  as stale"; stale memories are still returned, with a `stale: true` flag.
- **How it differs from Cogni:** staleness is one feature of a larger code-intelligence
  server, not a standalone verifier. The page does not say what counts as a changed
  symbol.
- **What it does better:** it sits inside a code index that agents may already use, and
  linking by symbol survives line shifts.

## Research

### EA-Graph (Hsu, Chi, Everett)

[arXiv:2608.04278](https://arxiv.org/abs/2608.04278). Verification claims are anchored to
the content used to establish them, and "freshness is computed via content hash over the
anchored spans", not whole files; a claim whose required content has changed and cannot
be re-read is marked unprovable rather than guessed. It also covers config keys and
table entries, which Cogni does not. The testbed is 42 sessions over seven generated
worlds with 96 behaviours. On the smaller model, anchored memory beat prose notes in all
seven worlds; on the larger model, ceiling effects left the comparisons non-significant.
It is a controlled, synthetic setting, and the authors limit their claim to provability
judgments in it. It tests how an agent uses anchored memory, which Cogni's benchmark does
not, and it uses generated worlds rather than real project history, which Cogni's
benchmark does.

### projectmem (Malo and Qiu)

[alphaXiv 2606.12329](https://www.alphaxiv.org/abs/2606.12329.md). An event-log memory layer
served over MCP. Before an edit, a file-scoped check reports prior failed attempts and
open issues, and flags memories that cite a file that "has since changed substantially
or no longer exists". It reads git metadata, "never the file's contents", so it is
coarser than Cogni's check. The authors say they do not measure how often the gate
prevents a repeated failure, which is the same gap Cogni has.

### Context rot in AI configuration files (Treude and Baltes)

[arXiv:2606.09090](https://arxiv.org/abs/2606.09090). Runs an existing consistency checker
(DOCER) over the CLAUDE.md, AGENTS.md and `.cursorrules` files of 356 repositories. It
extracts code element references and calls one stale if it exists in the source at the
file's first commit but not at HEAD. It found stale references in 23.0% of the
repositories (95% CI 18.8 to 27.2%). One author inspected 50 flagged items and judged 32
(64%) genuine, with the rest false positives or ambiguous; the paper calls the figure a
feasibility signal. This is evidence that the problem is real for instruction files, and
it is a name-presence check, closer to StaleBench's text-search baseline than to Cogni.
It is not a memory tool, and Cogni has not been run on instruction files.

### Stale States in Agent Memory (Dubray)

[Preprints.org 202612.0303](https://www.preprints.org/manuscript/202612.0303), posted
December 2026. Studies 485 memory files from 60 projects on one developer's computer,
labelled by a language model. It is about facts in text that were superseded (statuses,
versions, counts), not about code that changed. Cogni does not address that kind of
staleness. The author lists the limits: one developer, one labeling model, small tests.

## Instruction files and built-in memory

### CLAUDE.md, AGENTS.md and auto memory in Claude Code

[Claude Code documentation](https://code.claude.com/docs/en/memory). These are plain
text loaded into context. The documentation says they are "context, not enforced
configuration", and advises periodically reviewing the files "to remove outdated or
conflicting instructions". It also describes `/doctor prompt-audit`, where Claude looks
for problems such as "references to files or commands that don't exist" and proposes
edits. For auto memory, Claude Code reminds Claude to "merge or drop stale entries" when
the index nears its size limit.

- **How it differs from Cogni:** the audit is run by the model on request and checks for
  things like missing files; the page does not describe a stored citation that is
  re-checked automatically. Cogni's check runs without a model and per note.
- **What it does better:** it needs no extra tool, and a model can judge claims Cogni
  cannot parse, such as a note about behavior. Cogni can sit beside these files (the
  README suggests a line for `CLAUDE.md` telling the agent to use it) but does not
  verify claims inside them.

### Cursor rules

Cursor's own documentation was not checked for this page: the address tried redirected
to a different site, so nothing here is claimed from it. The Treude and Baltes paper
above includes `.cursorrules` files in its study.

## General agent memory frameworks

These are built for a different job: remembering conversations, user preferences and
relationships between entities across sessions, for any kind of agent. Their pages were
read at the repository front page only.

| Framework | What the page says about change over time | Code check on that page |
|---|---|---|
| [Mem0](https://github.com/mem0ai/mem0) (Apache 2.0) | newer algorithm is "one LLM call, no UPDATE/DELETE. Memories accumulate; nothing is overwritten"; time-aware retrieval ranks the right dated instance | not mentioned |
| [Letta](https://github.com/letta-ai/letta) (Apache-2.0) | the page says only that agents' memory "can learn and improve over time" | not mentioned |
| [Graphiti](https://github.com/getzep/graphiti) (Apache-2.0; the commercial Zep product uses it) | "Facts have validity windows. When information changes, old facts are invalidated — not deleted"; facts trace back to source episodes | not mentioned |
| [cognee](https://github.com/topoteretes/cognee) (Apache-2.0) | `improve` enriches memory and applies feedback; `forget` removes an item or dataset; no stale-data mechanism described | says code becomes "a graph of symbols and dependencies"; no re-sync with code changes described |

**How they differ from Cogni:** they track what was said and when, so a changed fact in a
conversation can supersede an old one. They do not, on these pages, compare a note to
the current source code, and Cogni does not track conversations or entities.

**What they do better:** nearly everything outside this one check: storing and
retrieving memory of many kinds, relationships between entities, temporal queries,
and (for Graphiti) invalidation by time. Cogni's search is plain keyword ranking
(BM25), with no embeddings. A framework and Cogni could be used together; Cogni has not
been integrated with any of them.

Serena ([GitHub](https://github.com/oraios/serena)) is a code navigation and editing
toolkit with a memory feature; its page does not mention checking memories for staleness.
Cogni is not a code navigation tool.

## Summary

| If you want | Look at |
|---|---|
| a stale-memory check built into Copilot | GitHub Copilot Memory |
| symbol-level anchoring for many languages, with rename and move following | limpet |
| a check on writes, recalls and pull requests | Kage |
| coarse file-hash checks with an agent A/B reported by the author | robo-cortex |
| a deterministic check of whether the *facts* a note cited still hold in Python, TypeScript, JavaScript or Go (measured on unseen projects for Python and TypeScript only), with measured false-alarm rates | Cogni |
| general conversation and entity memory | Mem0, Letta, Graphiti, cognee |

If something on this page is wrong or out of date, please open an issue.
