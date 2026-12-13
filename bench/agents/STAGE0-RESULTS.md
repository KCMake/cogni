# Stage 0 results: can the strict gates give 90 stale cross-file `default` tasks?

Run on 2026-12-12. **No agent or model was run; nothing was spent.** This is the free
feasibility step of [PLAN-v2.md](PLAN-v2.md) (sections 8, 9 and 12).

## Verdict

**NO-GO.** Across 19 qualifying Python repositories there are 125 cross-file `default`
facts that pass the strict gates and the text verifier, and **none is stale at the
400-commit horizon**: 0 stale `default` facts, against the 90 that Stage B needs. Eleven
qualifying TypeScript repositories give 2 facts and 0 stale. (35 repositories were run in
all; 5 are reported but excluded, see below.) The plan says "if under 90, stop and say so". So:

- Stage 1 (120 runs), Stage A (270 runs) and Stage B (1,080 runs) are **not started**. The
  agent runs spent so far are **0**; the 390 runs that Stage 1 plus Stage A would have
  cost, and the 1,470 for everything, are not justified by this data.
- The question "does a perfect flag help an agent on the one family where Cogni has a
  mechanism" cannot be asked with real history. Cross-file constant defaults almost never
  change: 0 of 125 changed in 400 commits, and 0 of 83 in 2,000 (four repositories: django, mlflow,
  openai-python and sentry-python; the choice of these four is not recorded, and mypy, with 8
  facts at 400 commits, has more than sentry-python, with 3). Zero stale out of 125 puts the stale rate below about 2.4% (rule
  of three); even at that upper bound, 90 stale ones would need about 3,700 facts, and the
  whole sample has 125.
- What is plentiful is the family where Cogni is blind by design: stale `calls` and
  `fanout` tasks (totals table below). Running Stage B on those alone would fill the
  180 stale slots but would measure a lift the plan already expects to be near 0, so it is
  not recommended as a test of Cogni. A different design (for example, injected default
  changes in cloned repositories) would need its own plan, and it would break the rule that
  nothing is invented.

## Repositories (pinned new commits)

Chosen for size and activity (at least 300 first-parent commits in the 2 years before
2026-12-12, counted with `git rev-list --first-parent --count --since=2024-12-12`), and
for being frameworks, ORMs, HTTP and CLI tools, bundlers and ML libraries likely to chain
defaults across imports. Not used in the detector benchmarks
(`docs/BENCHMARK.md` lists those), except four that overlap the version 1 tests and are
reported but excluded: starlette, Vite, Nest, Vue core. Tornado has 277 commits in 2 years
(below 300) and is excluded. No development repository (click, requests, jinja, hono, zod,
tRPC) and none of the version 2 or 3 test repositories is used.

The first 10 Python repositories and the first 10 TypeScript repositories were picked before
any numbers were seen. Because the `default` family came out empty, 11 more Python
repositories were added afterwards, looking for any with many cross-file defaults, and 4
more TypeScript ones (apollo-client, react-router, typescript-eslint, storybook) to replace
the ones that overlap the version 1 tests. Both additions are a post hoc search and not
part of any pre-registered set; none of it changed the answer.

The first-parent counts that applied the 300-commit rule were read from the clones and are
not in the committed JSON, so the table does not repeat them; every other cell comes from
`stage0/<repository>.json` (`totals`, in the order facts / stale / pass / pass and stale).

Cell format: **facts / stale / pass / pass-and-stale** per family at a 400-commit gap.
*facts* are candidate facts that exist at both commits (relaxed spread gate of 2 uses for
`fanout` and `calls`; for `default`, a literal constant defined in another file at the old
commit and still resolvable at the new one); *stale* is the value differing between the two
commits; *pass* is what survives the strict gates (`default`: defined in another file at
the new commit; `fanout` and `calls`: at least 12 uses over at least 4 files) **and** agreement
between the syntax-tree and the text-based derivations. The per-file cap (two targets per
cited file) is applied in the totals only. TypeScript has one derivation, so there
*pass* means cross-file at both commits.

| Language | Repository | New commit (12) | default | fanout | calls | In study set |
|---|---|---|---|---|---|---|
| py | django/django | 56b3b1bf0209 | 27/0/27/0 | 264/1/8/1 | 1282/51/47/12 | yes |
| py | sqlalchemy/sqlalchemy | c3c8a1f40d78 | 0/0/0/0 | 354/9/8/2 | 1029/86/31/12 | yes |
| py | pandas-dev/pandas | ab75e0ff1c43 | 0/0/0/0 | 88/3/1/1 | 1374/107/44/19 | yes |
| py | scikit-learn/scikit-learn | d42ef1273969 | 0/0/0/0 | 100/8/6/0 | 812/115/50/34 | yes |
| py | matplotlib/matplotlib | 5a61a78b8cdb | 0/0/0/0 | 131/5/7/1 | 1196/94/45/13 | yes |
| py | python/mypy | f959c661e78f | 8/0/8/0 | 63/3/5/2 | 1894/221/88/50 | yes |
| py | pypa/pip | 16e24adacc62 | 4/0/1/0 | 60/4/2/0 | 770/135/34/24 | yes |
| py | python-poetry/poetry | 3e3f1827b91d | 0/0/0/0 | 22/1/1/1 | 243/44/11/7 | yes |
| py | pylint-dev/pylint | 5152cda3daf7 | 0/0/0/0 | 32/3/1/1 | 429/51/14/10 | yes |
| py | encode/starlette | 3b1f01ec1e19 | 0/0/0/0 | 6/0/0/0 | 30/11/1/1 | no: overlaps v1 detector tests |
| py | getsentry/sentry-python | 5f9ef552fbc3 | 3/0/3/0 | 13/1/1/1 | 319/104/21/16 | yes |
| py | langchain-ai/langchain | f2904444fb3c | 0/0/0/0 | 122/6/6/1 | 765/53/25/9 | yes |
| py | mlflow/mlflow | 89fa726fbc9c | 63/0/63/0 | 88/4/9/4 | 3131/143/108/23 | yes |
| py | PrefectHQ/prefect | d205e38bcb06 | 1/0/1/0 | 140/3/2/0 | 1368/93/52/14 | yes |
| py | tornadoweb/tornado | 3e051be75c64 | 2/0/2/0 | 24/3/0/0 | 189/61/5/5 | no: only 277 first-parent commits in 2 years |
| py | huggingface/transformers | bfd7eeb78ba7 | 6/0/6/0 | 526/62/33/21 | 1771/183/128/67 | yes |
| py | scipy/scipy | 13dbe45e6e1c | 4/0/4/0 | 66/2/1/0 | 1308/94/45/16 | yes |
| py | numpy/numpy | 67a9e9885228 | 2/0/2/0 | 10/1/0/0 | 569/37/14/2 | yes |
| py | yt-dlp/yt-dlp | 4a30f99a1bb1 | 0/0/0/0 | 313/18/6/3 | 1178/181/115/89 | yes |
| py | openai/openai-python | 36545fd1769e | 7/0/7/0 | 40/11/5/4 | 245/51/24/23 | yes |
| py | dask/dask | b1e40047e49b | 3/0/3/0 | 55/3/2/1 | 510/64/30/11 | yes |
| ts | vitejs/vite | b021d811b97b | 0/0/0/0 | n/a | n/a | no: overlaps v1 detector tests |
| ts | rollup/rollup | b8b6366d3084 | 0/0/0/0 | n/a | n/a | yes |
| ts | nestjs/nest | f4ec6fd9ff38 | 0/0/0/0 | n/a | n/a | no: overlaps v1 detector tests |
| ts | prisma/prisma | b157b8791eaa | 0/0/0/0 | n/a | n/a | yes |
| ts | mikro-orm/mikro-orm | 834c0f1fadfc | 0/0/0/0 | n/a | n/a | yes |
| ts | kysely-org/kysely | 5ebdf0558cbb | 0/0/0/0 | n/a | n/a | yes |
| ts | vuejs/core | c38f697f1784 | 0/0/0/0 | n/a | n/a | no: overlaps v1 detector tests (Vue core) |
| ts | microsoft/playwright | dcbcc870499b | 0/0/0/0 | n/a | n/a | yes |
| ts | langchain-ai/langchainjs | 3c800266a21f | 2/0/2/0 | n/a | n/a | yes |
| ts | angular/angular | 5dd2c450a1ca | 0/0/0/0 | n/a | n/a | yes |
| ts | apollographql/apollo-client | 708b551e9b03 | 0/0/0/0 | n/a | n/a | yes |
| ts | remix-run/react-router | 954972db6b9c | 0/0/0/0 | n/a | n/a | yes |
| ts | typescript-eslint/typescript-eslint | 9d219b51a1d7 | 0/0/0/0 | n/a | n/a | yes |
| ts | storybookjs/storybook | c2f5739fdc8f | 0/0/0/0 | n/a | n/a | yes |


Totals over the rows marked "yes" (the cap of two targets per cited file applied to the
last column):

| Language | Family | facts | stale | pass | pass and stale | pass and stale, capped | distinct stale constants |
|---|---|---|---|---|---|---|
| Python (19 repos) | `default` | 128 | 0 | 125 | **0** | **0** | 0 |
| Python | `fanout` | 2,487 | 148 | 104 | 44 | 35 | n/a |
| Python | `calls` | 20,193 | 1,907 | 926 | 451 | 283 | n/a |
| TypeScript (11 repos) | `default` | 2 | 0 | 2 | **0** | **0** | 0 |

Required for the plan's go/no-go: at least 90 stale `default` tasks. Obtained: **0**.

Longer horizon (sensitivity, outside the pre-registered 400): `--gap 2000` on four of the
repositories that had `default` facts (django 24, mlflow 53, openai-python 5 at the 974
commits it has, sentry-python 1; 83 in all): 0 stale. The generator caps the gap at half of the
repository's history. Files: `stage0/gap2000-*.json`.

Why so few (an ad hoc count on the new commit, not committed): in django, 126 of 19,654
parameters with defaults use a bare name, 31 of those a literal defined in another file;
in mlflow 245 of 32,753 and 63; in pandas 26 of 20,862 and none. In Vite only 5 TypeScript
parameters have an identifier as default, 3 literals in the same file. Most defaults are
literals written in place, `None`, or sentinels such as `no_default`, which the family does
not use by design.

## Commands

```
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
git clone --no-tags https://github.com/OWNER/NAME NAME        # one at a time, deleted after the run
SHA=$(git -C NAME rev-parse HEAD)                              # the new commit, recorded below
python bench/agents/make_tasks_v2.py census --repo NAME --pin NAME=$SHA --out NAME.json
NODE_PATH=<dir with typescript> python bench/agents/ts_census.py --repo NAME --pin NAME=$SHA --out NAME.json
```

`census` runs the generator's own candidate search and verifier with relaxed spread gates,
then reports what survives the strict ones; it selects no task. The generator was also run
unchanged in `generate` mode with strict gates on two of the large repositories as a scale
check (pip: 10 tasks, 14 s, a second run byte-identical, 120 values re-verified from git;
django: 12 tasks, 33 s, 144 values re-verified, 0 problems).
Census JSON for every row is in `stage0/`. Times on 2 cores: 4 to 220 s per repository
(transformers the slowest); memory stayed well inside the machine's limit.

New commit ids, in full (the history was cloned on 2026-12-12 and the default branch head
at that time pinned):

```
django/django 56b3b1bf02099ec86c6a4ef7ed17dd674689cedd
sqlalchemy/sqlalchemy c3c8a1f40d787ae9e693de7130454f491589daf9
pandas-dev/pandas ab75e0ff1c43cd30040971d6f7eed496a527f837
scikit-learn/scikit-learn d42ef1273969e650154eeb0239fe51b740c35e87
matplotlib/matplotlib 5a61a78b8cdb783ce582ae9c87381d486e77e3ce
python/mypy f959c661e78f3c8eb72b309f280d651e19c4938f
pypa/pip 16e24adacc627af2b19354326d59210716d76c5c
python-poetry/poetry 3e3f1827b91d1c9b11be8fe6a8bcdb59732d2bfe
pylint-dev/pylint 5152cda3daf7457accbda6e399debfb10d911376
encode/starlette 3b1f01ec1e1900837158b08651377a41d25e9817
getsentry/sentry-python 5f9ef552fbc3100875c4f247efd93d3d11a95269
langchain-ai/langchain f2904444fb3cb8fed68116f858ccfff21c9f152f
mlflow/mlflow 89fa726fbc9cd206292ab3f6b015bfdf4ece7366
PrefectHQ/prefect d205e38bcb0603b0e3e78f6da060bacfd5d2aace
tornadoweb/tornado 3e051be75c64f2cb4610d9cb20a06f10609a3446
huggingface/transformers bfd7eeb78ba798ea9d6528b7b6e6901c4e662248
scipy/scipy 13dbe45e6e1c83fb3149f8cdd0eaa9ea43027563
numpy/numpy 67a9e988522847076a08d7e52a520cdd4d3d4e42
yt-dlp/yt-dlp 4a30f99a1bb1c9d1409e9ee0ce725fc94bee3be5
openai/openai-python 36545fd1769e316cf140b31551c54b6e4629743c
dask/dask b1e40047e49b0153ed2273a0614e5d418879ed50
vitejs/vite b021d811b97b565993924d8711a1162926ad4d52
rollup/rollup b8b6366d30841d03c6d32c8d4e2baa06d14e916c
nestjs/nest f4ec6fd9ff3881a2d8cc724b1c99de6be27048d3
prisma/prisma b157b8791eaa4e47522a6b47451fbdd5284cfe61
mikro-orm/mikro-orm 834c0f1fadfc337f7d86bb7f62ac34087fea318e
kysely-org/kysely 5ebdf0558cbbb94466d3362c72e2d2e38678b186
vuejs/core c38f697f17840716c2ce6cdaba26ed7853b1c1e3
microsoft/playwright dcbcc870499b8c4f05da35d9a52cc9c930cc5b7a
langchain-ai/langchainjs 3c800266a21f9ca9f3fd2bf90c16116faaec1ed0
angular/angular 5dd2c450a1caaaadb11ccdb9b323b3f152883375
apollographql/apollo-client 708b551e9b0339debc06e41c508d3eb5a229a2c7
remix-run/react-router 954972db6b9c329b705e49d0f178470383a45cdf
typescript-eslint/typescript-eslint 9d219b51a1d7136b89735d88e9432167a8301f38
storybookjs/storybook c2f5739fdc8f61c9769eaf6fb7adfad336f1c588
```

## What changed in the tools

- `make_tasks_v2.py`: `census` command; `world_pool` split out of `build_world` (task output
  is byte-identical to before on starlette with relaxed gates); and the two count checks
  (`check_calls`, `check_fanout`) now read per-snapshot counters built in one pass instead
  of scanning all files for each candidate. That was needed: the old scan would take hours
  on django-sized repositories. The old scans are kept as `*_slow` and tests assert equality,
  including on tricky text and on this repository.
- `ts_census.py` (+ `tests/test_ts_census.py`): `default` facts for TypeScript, using the
  TypeScript compiler through `bench/ts_truth.js`. It is a census only; the task generator
  still reads Python only, so there are no TypeScript tasks, and no second derivation.

## Limits of this census

- The Python numbers use the plan's own definition of a `default` fact (a bare name as the
  default, a literal in another file, at most 3 imports). Other kinds of default
  (attributes, calls, enums) are outside the family by design.
- Cogni's refusal of a target note (file over 1 MB, long lines) is not applied; it can only
  lower the counts.
- Counts of `fanout` and `calls` depend on the plan's counting rules (library code only).
- One horizon (400), one pinned commit per repository, one sample of repositories.
