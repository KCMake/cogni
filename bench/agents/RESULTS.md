# Agent pilot: results

**No measurable benefit.** Where a question had a clear answer, all 12 agents got
it right, with no notes, plain notes or Cogni-checked notes. Reading the code was
cheap enough that stale notes did not mislead them, so there was nothing for a
check to fix. The design is in [PLAN.md](PLAN.md); every answer is in `runs.json`.

| Project | Condition | Correct, clear items | Correct, all items by the answer key | Tool calls | Tokens (mean) |
|---|---|---|---|---|---|
| Python | none | 12/12, 12/12 | 12/12, 12/12 | 4, 5 | 77k |
| Python | plain notes | 12/12, 12/12 | 12/12, 12/12 | 6, 5 | 77k |
| Python | Cogni | 12/12, 12/12 | 12/12, 12/12 | 5, 4 | 76k |
| TypeScript | none | 9/9, 9/9 | 9/12, 9/12 | 5, 9 | 86k |
| TypeScript | plain notes | 9/9, 9/9 | 9/12, 9/12 | 9, 11 | 106k |
| TypeScript | Cogni | 9/9, 9/9 | 12/12, 9/12 | 6, 5 | 82k |

With two runs per cell, the differences in tool calls and tokens are noise-sized.

**The three disputed items.** The notes said "`build` accepts a parameter X". The
function is now called `buildSomethingHandler` and still takes X. The key and a
blind judge called the note false; a reasonable reader could call it true. Five of
the six TypeScript agents answered that it is still there. The sixth answered
"gone": it had been given Cogni's "the cited code is gone" label and appears to have taken it at its word. That is a warning:
after a rename, the label can steer an agent more than the code does.

**Cogni's verdicts on these 24 facts.** Python: 12 of 12 matched the key.
TypeScript: all 6 stale facts flagged, and 3 of the 6 still-true facts flagged too.

**What this does not test.** The questions could be re-checked with one search. A
fair test of the benefit needs facts that are expensive to re-verify, or long tasks
where an agent acts on a note without re-reading. Neither has been run.
