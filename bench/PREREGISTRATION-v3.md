# Detector v3: test plan, written before the test repositories were downloaded

(Commit ids were rewritten when private notes were removed from the history; they are the ids in this repository.)

v3 follows constants through base classes, `from m import *`, `import pkg.mod` with
`pkg.mod.NAME`, tuple unpacking and TypeScript `export * from`, and treats a
`raise` inside `contextlib.suppress` as caught. On the development projects
(click, requests, jinja; hono, zod, trpc) results did not move: Python 100% caught
and 3.5% false alarms; TypeScript 99.2% and 2.5%.

The detector is frozen at the commit before this file (2e40551). The comparison is
c0eaa3d (version 2 plus cautions, which flags exactly what version 2 flagged).

**Unseen repositories** (none used in any earlier test or development)
- Python: pytest-dev/pytest, sphinx-doc/sphinx, fastapi/fastapi,
  encode/django-rest-framework, python-pillow/Pillow
- TypeScript: vitest-dev/vitest, pmndrs/zustand, TanStack/table, sveltejs/svelte,
  nuxt/nuxt

**Run** once, with the default settings of `stalebench.py` and `stalebench_ts.py`,
for v3 and for c0eaa3d, with the same graders. One run at a time, to stay inside memory.

**Report** whatever comes out: exact, padded and whole-symbol citations; caught, false
alarms and precision; each project; v2 beside v3; the text-search baseline.

**Rules**
- No detector change after seeing these results. Anything learned goes in the limits.
- A repository that cannot be run (too little history, a crash) is reported as such
  and not replaced.
- If the answer key is wrong, both the first and the corrected numbers are reported.
- If false alarms rise noticeably, say so, and say whether v2 is the better default.
