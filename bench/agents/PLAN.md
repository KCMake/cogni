# Does checked memory change what an agent does? (plan, written before any run)

**Question.** An agent is given notes from an earlier session, half of them now
false. Does it matter whether Cogni has checked them?

**Task sets.** One Python project (werkzeug) and one TypeScript project (Redux
Toolkit). For each, one pair of commits 400 apart and 12 facts noted at the old
commit: 6 still true and 6 now false. Candidates are drawn at random using the
answer key, never Cogni's verdict. A judge who sees neither rules on each
candidate against the new code, and only facts where judge and key agree are used.
(This replaced a plain hand check: a first draw held "stale" facts that were still
true after a refactor.)

**Conditions.** Same snapshot, same questions, same instructions.
- `none`: no notes
- `plain`: the notes as written
- `cogni`: the real output of Cogni's recall on the new snapshot

**Subjects.** Fresh agents on the small, cheap model (Haiku), two per condition per
task set (12 runs, 144 answers). The agent may read files in the snapshot (no git
history) and is not told to trust or to verify the notes.

**Measured.** Correct answers on stale facts and on true facts, tool calls and
tokens.

**Reporting.** Whatever comes out is reported, including no difference. This is a
small pilot: answers from one agent are not independent, so no significance claims.
