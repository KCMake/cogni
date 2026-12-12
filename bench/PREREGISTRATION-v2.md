# Detector v2: test plan, written before the test repositories were downloaded

(Commit ids were rewritten when private notes were removed from the history; they are the ids in this repository.)

The detector is frozen at the commit that adds this file. It was designed and
tuned on click, requests, jinja (Python) and hono, zod, trpc (TypeScript), plus
hand-written adversarial cases. The earlier test repositories have since been
inspected, so they cannot vouch for v2.

**Unseen repositories**
- Python: aio-libs/aiohttp, pydantic/pydantic, scrapy/scrapy, celery/celery, psf/black
- TypeScript: typeorm/typeorm, drizzle-team/drizzle-orm, ReactiveX/rxjs,
  mobxjs/mobx, socketio/socket.io

**Run** once, with the default settings of `stalebench.py` and `stalebench_ts.py`,
both for v2 and for v1 (the detector at 8575c5d) with the same graders.

**Report** whatever comes out: exact, padded and whole-symbol citations; caught,
false alarms and precision; each project; v1 beside v2; the text-search baseline.

**Rules**
- No detector change after seeing these results. Anything learned goes in the limits.
- A repository that cannot be run (too little history, a crash in the benchmark) is
  reported as such and not replaced.
- If the answer key turns out to be wrong, both the first and the corrected numbers
  are reported.
