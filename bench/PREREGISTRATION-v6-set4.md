# Detector v6: test plan for a fourth set of unseen projects (Python, TypeScript, JavaScript, Go), written before the test repositories were chosen or downloaded

(Commit ids are the ids in this repository.)

This file pre-registers the test of detector version 6 on twenty projects that no earlier
test, tuning or inspection has used: five in each of Python, TypeScript, JavaScript and Go. The
projects are drawn by a seeded script from a list that is written below before the draw.

**Detector under test: version 6** (`DETECTOR_LEVEL` 6 in `src/cogni/evidence.py`). Frozen at commit `0f51a6d` (the commit that contains the four
changes below, the benchmark harness, `bench/set4/` and `bench/set4_report.py`; this document is
committed after it, as for set 3).

**What changed since set 3** (set 3 measured version 4, `DETECTOR_LEVEL` 5, frozen at `0ebc07c`; `src/` is identical at
`44e2135`, its pre-registration, and at `6355d7f`, its results):

1. **The whole parameter list (Python).** A citation that shows every parameter of a `def` and
   stays in its header also anchors the list (anchor field `signatures`), so a parameter added
   beside the cited ones is noticed. Control in the harness: `cogni-no-signatures`. New claim kind
   in `bench/stalebench.py`: `signature`.
2. **Rename following (Python and TypeScript).** When the cited symbol is gone but a symbol with the
   same shape exists in the same file or in the file git renamed, the memory is moved to the new
   name (`src/cogni/renames.py`) instead of being outdated. Control: `cogni-no-renames`.
3. **JavaScript** as a first-class language (`.js .jsx .mjs .cjs`, CommonJS, JSDoc), detector level 6,
   through the TypeScript grammar. Harness: `bench/stalebench_js.py`; answer key: `bench/js_truth.js`
   (the TypeScript compiler reading the file as JavaScript).
4. **Go** as a new language (optional tree-sitter grammar). Harness: `bench/stalebench_go.py`;
   answer key: `bench/go_truth/main.go` (`go/parser`, `go/ast`, `go/scanner`).

None of the four has been measured on a project outside the development projects (Python: click,
requests, jinja; TypeScript: hono, zod, tRPC; JavaScript: express, axios; Go: cobra, mux, chi).
What the development replays showed is stated below where it bears on a hypothesis. Those are
development numbers: the changes were tuned on them.

**Comparison.** The detector of set 3 is not run again. The harness gives two controls, each the
current detector with one new feature switched off, computed on the same rows: `cogni-no-renames`
and `cogni-no-signatures`. They isolate each feature on the new projects. They do not give the set 3
detector itself (both features off together); the set 3 numbers on other projects are the only
reference for that, and the hypotheses H1 to H4 use them as such. JavaScript and Go have no earlier
detector.

## How the projects were chosen

The criteria and the draw script were written first, then the candidate list and the seed, and the
script was run once, on the list as committed. The code of the candidates was not cloned, read or run, and no metadata of any candidate
was looked up while writing the list: the names, the language and the one-line descriptions come
from general knowledge and may be out of date. The public metadata of the drawn projects is read
afterwards, to apply the hard filters, as below.

Hard filters (applied to the drawn projects, in the order of the draw):
1. Not used before: not in the excluded table below (development projects, version 1 tests, sets 1
   to 3, the backups named as rejected in the set 3 pre-registration, and projects opened in earlier
   audits). Applied to the candidates before the draw; the script refuses to draw if one is there.
2. Permissive licence: GitHub's `license.spdx_id` is one of MIT, MIT-0, BSD-2-Clause, BSD-3-Clause,
   Apache-2.0, ISC, 0BSD, Unlicense.
3. Popular: at least 4,500 stars.
4. Active: at least 300 first-parent commits in the two years to the cap date, counted on the clone
   (`git rev-list --first-parent --count --since=2024-12-13 --until=2026-12-12T23:59:59Z <pinned head>`);
   the last push on GitHub is on or after 2026-10-13 (60 days before the cap).
5. GitHub-reported size under 400,000 KB.
6. GitHub's primary language is the slot's language (Python, TypeScript, JavaScript, Go).
7. Not archived, not a fork, and the repository exists under the listed name.

A fixed "not dominated by generated code, vendored trees or near-copy example trees" filter, as in
set 3, cannot be applied without looking at the code, which is not allowed before the run. Candidates
that are known to be mostly generated were left off the list; nothing else is judged. A project with
thin evidence after the run is reported as such (see "What counts as failure").

Selection aim: libraries, frameworks and command-line tools, mid-size. There are no coverage
targets (heavy generics, monorepo, async and so on, as in set 3): the draw decides, so the mix may be
lopsided. That is a deliberate choice, made so that no one picks.

**Replacement rule.** A drawn project that fails a hard filter, or whose name does not resolve, or
that cannot be cloned, is replaced by the first unused reserve of the same language in the draw order
(table below), and the replacement and the reason are written in the results. The metadata filters
are applied by `bench/set4/run.sh` through `bench/set4/set4_tools.py prefilter`, and `run.sh --reserve LANG`
starts a reserve only after a recorded filter failure of that language, once per failure. A project is replaced
for no other reason: not for a crash, a timeout, few checks, or anything about its code or results.

## Excluded projects

Every repository listed in `docs/BENCHMARK.md` and in `bench/PREREGISTRATION-v2.md`, `-v3.md`, `-v4.md`
and `-v4-set3.md` is here, with the repositories opened in earlier audits on the same machine that
are not in any of them. The Stage 0 census of `bench/agents/STAGE0-RESULTS.md` counted facts in
35 repositories and ran no detector benchmark on them, so those that are not in a set are allowed.
The script (`bench/set4/draw_set4.py`) matches by full name and by bare name, ignoring case, so a
renamed owner does not slip through; `*/orca` is a bare name (the owner was not recorded).

<!-- excluded:start -->

| x | repository | where it was used |
|---|---|---|
| x | pallets/click | development |
| x | psf/requests | development |
| x | pallets/jinja | development |
| x | honojs/hono | development |
| x | colinhacks/zod | development |
| x | trpc/trpc | development |
| x | expressjs/express | development |
| x | axios/axios | development |
| x | spf13/cobra | development |
| x | gorilla/mux | development |
| x | go-chi/chi | development |
| x | pallets/flask | version 1 tests |
| x | encode/httpx | version 1 tests |
| x | Textualize/rich | version 1 tests |
| x | urllib3/urllib3 | version 1 tests |
| x | encode/starlette | version 1 tests |
| x | python-attrs/attrs | version 1 tests |
| x | marshmallow-code/marshmallow | version 1 tests |
| x | pallets/werkzeug | version 1 tests |
| x | tqdm/tqdm | version 1 tests |
| x | encode/uvicorn | version 1 tests |
| x | Kludex/uvicorn | version 1 tests |
| x | celery/kombu | version 1 tests |
| x | Delgan/loguru | version 1 tests |
| x | python-poetry/poetry-core | version 1 tests |
| x | TanStack/query | version 1 tests |
| x | vuejs/core | version 1 tests |
| x | nestjs/nest | version 1 tests |
| x | reduxjs/redux-toolkit | version 1 tests |
| x | vitejs/vite | version 1 tests |
| x | aio-libs/aiohttp | set 1 |
| x | pydantic/pydantic | set 1 |
| x | scrapy/scrapy | set 1 |
| x | celery/celery | set 1 |
| x | psf/black | set 1 |
| x | typeorm/typeorm | set 1 |
| x | drizzle-team/drizzle-orm | set 1 |
| x | ReactiveX/rxjs | set 1 |
| x | mobxjs/mobx | set 1 |
| x | socketio/socket.io | set 1 |
| x | pytest-dev/pytest | set 2 |
| x | sphinx-doc/sphinx | set 2 |
| x | fastapi/fastapi | set 2 |
| x | encode/django-rest-framework | set 2 |
| x | python-pillow/Pillow | set 2 |
| x | vitest-dev/vitest | set 2 |
| x | pmndrs/zustand | set 2 |
| x | TanStack/table | set 2 |
| x | sveltejs/svelte | set 2 |
| x | nuxt/nuxt | set 2 |
| x | litestar-org/litestar | set 3 |
| x | PrefectHQ/prefect | set 3 |
| x | dask/dask | set 3 |
| x | sqlalchemy/sqlalchemy | set 3 |
| x | python-poetry/poetry | set 3 |
| x | apollographql/apollo-client | set 3 |
| x | remix-run/react-router | set 3 |
| x | typescript-eslint/typescript-eslint | set 3 |
| x | mikro-orm/mikro-orm | set 3 |
| x | react-hook-form/react-hook-form | set 3 |
| x | Textualize/textual | named as rejected backups in the set 3 pre-registration |
| x | langchain-ai/langchain | named as rejected backups in the set 3 pre-registration |
| x | pnpm/pnpm | named as rejected backups in the set 3 pre-registration |
| x | yarnpkg/berry | named as rejected backups in the set 3 pre-registration |
| x | chartjs/Chart.js | named as rejected backups in the set 3 pre-registration |
| x | rollup/rollup | named as rejected backups in the set 3 pre-registration |
| x | immerjs/immer | named as rejected backups in the set 3 pre-registration |
| x | ajv-validator/ajv | named as rejected backups in the set 3 pre-registration |
| x | topoteretes/cognee | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | crewAIInc/crewAI | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | PrefectHQ/fastmcp | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | jlowin/fastmcp | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | BerriAI/litellm | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | mem0ai/mem0 | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | openai/openai-agents-python | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | pydantic/pydantic-ai | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | modelcontextprotocol/python-sdk | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | astral-sh/ruff | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | huggingface/smolagents | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | fastapi/typer | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | tiangolo/typer | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | apache/airflow | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | getsentry/sentry | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | vllm-project/vllm | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | continuedev/continue | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | vercel/ai | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | All-Hands-AI/OpenHands | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | OpenHands/OpenHands | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | sst/opencode | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | block/goose | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | openai/codex | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | zed-industries/zed | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | strands-agents/sdk-python | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |
| x | */orca | opened in earlier audits of Cogni on real projects (not in any pre-registration; left out to be safe) |

<!-- excluded:end -->

## Candidates

All of these are meant to pass the filters. The table is the whole pool; the draw is the only
selection. A candidate that is in a language slot other than the one GitHub reports fails filter 6
and is replaced as above.

<!-- candidates:start -->

Python (24 candidates)

| lang | repository | what it is |
|---|---|---|
| py | pypa/pip | Python package installer |
| py | python/mypy | static type checker |
| py | django/django | web framework |
| py | networkx/networkx | graph library |
| py | python-trio/trio | async I/O library |
| py | ipython/ipython | interactive shell |
| py | dbt-labs/dbt-core | data transformation tool |
| py | redis/redis-py | Redis client |
| py | keras-team/keras | deep-learning library |
| py | huggingface/peft | parameter-efficient fine-tuning library |
| py | huggingface/datasets | dataset library |
| py | huggingface/accelerate | training launcher library |
| py | benoitc/gunicorn | WSGI server |
| py | mlflow/mlflow | ML lifecycle platform |
| py | pyca/cryptography | cryptography library |
| py | scikit-image/scikit-image | image-processing library |
| py | pypa/pipenv | dependency and environment tool |
| py | sympy/sympy | computer algebra library |
| py | pytorch/vision | computer-vision library |
| py | Lightning-AI/pytorch-lightning | training framework |
| py | explosion/spaCy | NLP library |
| py | certbot/certbot | certificate client |
| py | pypa/virtualenv | environment creator |
| py | pyg-team/pytorch_geometric | graph neural-network library |

TypeScript (26 candidates)

| lang | repository | what it is |
|---|---|---|
| ts | prisma/prisma | ORM and database toolkit |
| ts | kysely-org/kysely | SQL query builder |
| ts | microsoft/playwright | browser automation |
| ts | langchain-ai/langchainjs | LLM application framework |
| ts | storybookjs/storybook | UI component workshop |
| ts | TanStack/router | router |
| ts | TanStack/form | form library |
| ts | pmndrs/jotai | state library |
| ts | date-fns/date-fns | date utilities |
| ts | Effect-TS/effect | functional runtime and libraries |
| ts | withastro/astro | web framework |
| ts | solidjs/solid | UI library |
| ts | facebook/docusaurus | documentation site generator |
| ts | chakra-ui/chakra-ui | component library |
| ts | mantinedev/mantine | component library |
| ts | radix-ui/primitives | component primitives |
| ts | vueuse/vueuse | composition utilities |
| ts | nitrojs/nitro | server toolkit |
| ts | nrwl/nx | build system |
| ts | puppeteer/puppeteer | browser automation |
| ts | payloadcms/payload | headless CMS |
| ts | medusajs/medusa | commerce framework |
| ts | graphql/graphql-js | GraphQL reference implementation |
| ts | facebook/lexical | text-editor framework |
| ts | ueberdosis/tiptap | text-editor framework |
| ts | xyflow/xyflow | node-graph UI library |

JavaScript (20 candidates)

| lang | repository | what it is |
|---|---|---|
| js | fastify/fastify | web framework |
| js | eslint/eslint | linter |
| js | prettier/prettier | code formatter |
| js | webpack/webpack | bundler |
| js | mochajs/mocha | test runner |
| js | sveltejs/kit | application framework |
| js | preactjs/preact | UI library |
| js | parcel-bundler/parcel | bundler |
| js | knex/knex | SQL query builder |
| js | Automattic/mongoose | MongoDB object modeller |
| js | pinojs/pino | logger |
| js | nock/nock | HTTP mocking library |
| js | mozilla/pdf.js | PDF renderer |
| js | nodejs/undici | HTTP client |
| js | serverless/serverless | deployment framework |
| js | playcanvas/engine | game engine |
| js | videojs/video.js | video player |
| js | node-red/node-red | flow-based programming tool |
| js | highlightjs/highlight.js | syntax highlighter |
| js | jsdom/jsdom | DOM implementation |

Go (24 candidates)

| lang | repository | what it is |
|---|---|---|
| go | gin-gonic/gin | web framework |
| go | labstack/echo | web framework |
| go | gofiber/fiber | web framework |
| go | go-gorm/gorm | ORM |
| go | spf13/viper | configuration library |
| go | urfave/cli | command-line framework |
| go | stretchr/testify | testing toolkit |
| go | uber-go/zap | logger |
| go | rs/zerolog | logger |
| go | prometheus/prometheus | monitoring system |
| go | etcd-io/etcd | key-value store |
| go | traefik/traefik | reverse proxy |
| go | caddyserver/caddy | web server |
| go | go-delve/delve | debugger |
| go | cli/cli | GitHub command-line tool |
| go | jesseduffield/lazygit | terminal Git interface |
| go | charmbracelet/bubbletea | terminal UI framework |
| go | nats-io/nats-server | messaging server |
| go | helm/helm | package manager for Kubernetes |
| go | redis/go-redis | Redis client |
| go | jackc/pgx | PostgreSQL driver |
| go | gohugoio/hugo | static site generator |
| go | ent/ent | entity framework |
| go | grpc/grpc-go | gRPC implementation |

<!-- candidates:end -->

## The draw

Script: `bench/set4/draw_set4.py` (tests: `tests/test_set4.py`). Every candidate gets the key
`sha256("<seed>:set4:<lang>:<owner/name in lower case>")`; the candidates of a language are sorted
by that key, ascending; the first five are drawn, the others are the reserves in that order. The
list of candidates and the table of excluded projects are read from this document (the two marked
tables), so nothing else enters the draw.

**Seed: 20261213** (the date of writing; no other seed was tried, and the candidate list was not
changed after the script ran). Command:

```
python bench/set4/draw_set4.py --seed 20261213 --json bench/set4/draw.json --repos-file bench/set4/repos.txt
```

**Result of the draw** (the script was run once, in the commit after the one that holds the tables;
the same lines are in `bench/set4/repos.txt` and the keys in `bench/set4/draw.json`). Drawn: five per
language; reserves in the order in which they replace a drawn project that fails a hard filter.

<!-- draw:start -->

Tables hash (`tables_sha256`, the two tables above): `138c96d002a48ed661c9dec37ed14e94f0b57f9943b1e6db35c5a6e1858fbe09`

| lang | rank | repository | role |
|---|---|---|---|
| py | 1 | huggingface/accelerate | **drawn** |
| py | 2 | ipython/ipython | **drawn** |
| py | 3 | explosion/spaCy | **drawn** |
| py | 4 | pytorch/vision | **drawn** |
| py | 5 | sympy/sympy | **drawn** |
| py | 6 | pyca/cryptography | reserve 1 |
| py | 7 | pypa/pipenv | reserve 2 |
| py | 8 | dbt-labs/dbt-core | reserve 3 |
| py | 9 | huggingface/peft | reserve 4 |
| py | 10 | Lightning-AI/pytorch-lightning | reserve 5 |
| py | 11 | huggingface/datasets | reserve 6 |
| py | 12 | certbot/certbot | reserve 7 |
| py | 13 | python/mypy | reserve 8 |
| py | 14 | mlflow/mlflow | reserve 9 |
| py | 15 | python-trio/trio | reserve 10 |
| py | 16 | redis/redis-py | reserve 11 |
| py | 17 | django/django | reserve 12 |
| py | 18 | pypa/pip | reserve 13 |
| py | 19 | networkx/networkx | reserve 14 |
| py | 20 | keras-team/keras | reserve 15 |
| py | 21 | scikit-image/scikit-image | reserve 16 |
| py | 22 | pypa/virtualenv | reserve 17 |
| py | 23 | pyg-team/pytorch_geometric | reserve 18 |
| py | 24 | benoitc/gunicorn | reserve 19 |
| ts | 1 | TanStack/router | **drawn** |
| ts | 2 | nrwl/nx | **drawn** |
| ts | 3 | facebook/lexical | **drawn** |
| ts | 4 | TanStack/form | **drawn** |
| ts | 5 | solidjs/solid | **drawn** |
| ts | 6 | chakra-ui/chakra-ui | reserve 1 |
| ts | 7 | langchain-ai/langchainjs | reserve 2 |
| ts | 8 | medusajs/medusa | reserve 3 |
| ts | 9 | ueberdosis/tiptap | reserve 4 |
| ts | 10 | nitrojs/nitro | reserve 5 |
| ts | 11 | vueuse/vueuse | reserve 6 |
| ts | 12 | payloadcms/payload | reserve 7 |
| ts | 13 | date-fns/date-fns | reserve 8 |
| ts | 14 | storybookjs/storybook | reserve 9 |
| ts | 15 | pmndrs/jotai | reserve 10 |
| ts | 16 | graphql/graphql-js | reserve 11 |
| ts | 17 | withastro/astro | reserve 12 |
| ts | 18 | prisma/prisma | reserve 13 |
| ts | 19 | Effect-TS/effect | reserve 14 |
| ts | 20 | kysely-org/kysely | reserve 15 |
| ts | 21 | radix-ui/primitives | reserve 16 |
| ts | 22 | microsoft/playwright | reserve 17 |
| ts | 23 | facebook/docusaurus | reserve 18 |
| ts | 24 | mantinedev/mantine | reserve 19 |
| ts | 25 | xyflow/xyflow | reserve 20 |
| ts | 26 | puppeteer/puppeteer | reserve 21 |
| js | 1 | parcel-bundler/parcel | **drawn** |
| js | 2 | playcanvas/engine | **drawn** |
| js | 3 | knex/knex | **drawn** |
| js | 4 | serverless/serverless | **drawn** |
| js | 5 | eslint/eslint | **drawn** |
| js | 6 | sveltejs/kit | reserve 1 |
| js | 7 | prettier/prettier | reserve 2 |
| js | 8 | node-red/node-red | reserve 3 |
| js | 9 | nodejs/undici | reserve 4 |
| js | 10 | webpack/webpack | reserve 5 |
| js | 11 | mochajs/mocha | reserve 6 |
| js | 12 | preactjs/preact | reserve 7 |
| js | 13 | Automattic/mongoose | reserve 8 |
| js | 14 | pinojs/pino | reserve 9 |
| js | 15 | videojs/video.js | reserve 10 |
| js | 16 | mozilla/pdf.js | reserve 11 |
| js | 17 | highlightjs/highlight.js | reserve 12 |
| js | 18 | jsdom/jsdom | reserve 13 |
| js | 19 | fastify/fastify | reserve 14 |
| js | 20 | nock/nock | reserve 15 |
| go | 1 | nats-io/nats-server | **drawn** |
| go | 2 | gohugoio/hugo | **drawn** |
| go | 3 | gin-gonic/gin | **drawn** |
| go | 4 | ent/ent | **drawn** |
| go | 5 | gofiber/fiber | **drawn** |
| go | 6 | etcd-io/etcd | reserve 1 |
| go | 7 | stretchr/testify | reserve 2 |
| go | 8 | uber-go/zap | reserve 3 |
| go | 9 | spf13/viper | reserve 4 |
| go | 10 | jesseduffield/lazygit | reserve 5 |
| go | 11 | redis/go-redis | reserve 6 |
| go | 12 | jackc/pgx | reserve 7 |
| go | 13 | prometheus/prometheus | reserve 8 |
| go | 14 | cli/cli | reserve 9 |
| go | 15 | grpc/grpc-go | reserve 10 |
| go | 16 | go-delve/delve | reserve 11 |
| go | 17 | rs/zerolog | reserve 12 |
| go | 18 | traefik/traefik | reserve 13 |
| go | 19 | charmbracelet/bubbletea | reserve 14 |
| go | 20 | helm/helm | reserve 15 |
| go | 21 | urfave/cli | reserve 16 |
| go | 22 | go-gorm/gorm | reserve 17 |
| go | 23 | caddyserver/caddy | reserve 18 |
| go | 24 | labstack/echo | reserve 19 |

<!-- draw:end -->

## How each project is run

Same settings as sets 2 and 3: 8 starting commits spread over the second half of the first-parent
history, moves of 25, 100 and 400 first-parent commits, up to 25 claims per kind at each start, seed
0, three citation widths (exact, three extra lines each side, whole function or type). One
repository at a time, to stay inside memory; every clone is deleted after its run. The scripts are
`bench/stalebench.py` (Python), `stalebench_ts.py`, `stalebench_js.py` and `stalebench_go.py`, run by
`bench/set4/run.sh`, which is part of this plan (log, pins and environment are written beside the
results).

Each repository is cloned in full (no shallow clone) and its HEAD is set to the newest first-parent
commit of the default branch dated on or before **2026-12-12 23:59:59 UTC**, so the history that is
measured is fixed whenever the clone happens. The pinned ids are filled in when each repository is cloned:

```
git clone -q https://github.com/OWNER/NAME work/repos/OWNER__NAME
sha=$(git -C work/repos/OWNER__NAME rev-list -1 --first-parent --before="2026-12-12 23:59:59 +0000" HEAD)
git -C work/repos/OWNER__NAME checkout -q -B bench-head "$sha"
git -C work/repos/OWNER__NAME rev-list --first-parent --count --since="2024-12-13 00:00:00 +0000" --until="2026-12-12 23:59:59 +0000" "$sha"   # at least 300
gh api repos/OWNER/NAME --jq '{language, license: .license.spdx_id, stars: .stargazers_count, size, pushed_at, archived, fork}'
```

| lang | repository | pinned commit | first-parent commits in 2 years | stars | size KB | licence |
|---|---|---|---|---|---|---|
| py | huggingface/accelerate | `<<to be filled at clone time>>` | | | | |
| py | ipython/ipython | `<<to be filled at clone time>>` | | | | |
| py | explosion/spaCy | `<<to be filled at clone time>>` | | | | |
| py | pytorch/vision | `<<to be filled at clone time>>` | | | | |
| py | sympy/sympy | `<<to be filled at clone time>>` | | | | |
| ts | TanStack/router | `<<to be filled at clone time>>` | | | | |
| ts | nrwl/nx | `<<to be filled at clone time>>` | | | | |
| ts | facebook/lexical | `<<to be filled at clone time>>` | | | | |
| ts | TanStack/form | `<<to be filled at clone time>>` | | | | |
| ts | solidjs/solid | `<<to be filled at clone time>>` | | | | |
| js | parcel-bundler/parcel | `<<to be filled at clone time>>` | | | | |
| js | playcanvas/engine | `<<to be filled at clone time>>` | | | | |
| js | knex/knex | `<<to be filled at clone time>>` | | | | |
| js | serverless/serverless | `<<to be filled at clone time>>` | | | | |
| js | eslint/eslint | `<<to be filled at clone time>>` | | | | |
| go | nats-io/nats-server | `<<to be filled at clone time>>` | | | | |
| go | gohugoio/hugo | `<<to be filled at clone time>>` | | | | |
| go | gin-gonic/gin | `<<to be filled at clone time>>` | | | | |
| go | ent/ent | `<<to be filled at clone time>>` | | | | |
| go | gofiber/fiber | `<<to be filled at clone time>>` | | | | |

## Report

Whatever comes out is reported: exact, padded and whole-symbol citations; caught, false alarms and
precision; each project; the controls beside the full detector; the text-search baselines
(line-search, line-search+moves); the hypotheses table; every outdated memory that the detector
misses at exact width (by repository, kind and the cited file, recovered by
`bench/set4/explain_rows.py`); the audit of the answer key below. The raw rows are kept (gzipped).
Intervals are those of `bench/report.py`: 95%, 2,000 resamples of repository and starting-commit
groups, seed 0. Script: `bench/set4_report.py` (tests: `tests/test_set4_report.py`), also run on development rows before
the run: on Python's it reproduces the `signature` figures of `bench/agents/v3/DRYRUN-MISSES.md`, on the
rename-following rows of the development projects the figures of `bench/results/rename-dev.md`, and on
`js-dev` and `go-dev` those of `docs/BENCHMARK.md`.

**Definitions.** *Exact width* is the citation that covers exactly the cited code. *Strict key* is
the key StaleBench has always used (`true` in the rows): a claim about `get` is false once `get` has
another name, so **a rename that Cogni follows counts as a missed outdated memory under it**. *Caught*
is the share of memories the strict key calls outdated that the detector flags. *False alarms* is the
share of memories the strict key calls still true that it flags. *Old kinds* are the claim kinds that
sets 1 to 3 had (every Python kind except `signature`; every TypeScript kind). Python and TypeScript
rows are pooled per language over repositories; JavaScript and Go likewise (all kinds). The
rename-aware keys (a pure rename found by the key's own code; a line-similar rename) and the check
"does the claim hold at the place Cogni named" are computed by `bench/set4_report.py` from the
`cogni` columns of the rows, as `bench/rename_report.py` does for the development rows; they are
exploratory except in H8. Where a hypothesis uses the old kinds, the numbers for all kinds are printed
beside it.

## Hypotheses

Stated before any result. All are judged on the point estimate at exact width; the 95% interval is
printed beside every estimate and says how far to trust it. Set 3 was Python 99.1% caught / 1.2% false
alarms and TypeScript 98.1% / 2.5%; line-search was 82.0% / 2.6% and 91.1% / 9.0%.

**Python and TypeScript, at the level of set 3** (strict key, exact width, old kinds):

- **H1** Python: caught at least 97.1% (set 3: 99.1%, minus 2.0 points).
- **H2** Python: false alarms at most 2.7% (set 3: 1.2%, plus 1.5 points).
- **H3** TypeScript: caught at least 96.1% (set 3: 98.1%, minus 2.0 points).
- **H4** TypeScript: false alarms at most 4.0% (set 3: 2.5%, plus 1.5 points).

Expected tension, stated beforehand: on the development projects rename following alone lowered the
strict-key catch rate of Python by 2.1 points (100% to 97.9%; click 94.6%) and of TypeScript by 0.5
points, because followed renames count as misses. So H1 may fail by a small margin for that reason
alone; if it does, it is reported as not supported, together with the figure of
`cogni-no-renames`, which tells how much of the drop is the renames.

**Rename following** (Python and TypeScript, `cogni` against `cogni-no-renames`, same rows, exact
width, strict key, all kinds):

- **H5** (cost) The catch rate of `cogni` is at most 2.5 points below that of `cogni-no-renames`, in
  each language. Development: Python 2.1, TypeScript 0.5; the line is 2.5 because Python's
  development figure is already above 2.0.
- **H6** (no new false alarms) The false-alarm rate of `cogni` is at most 0.1 points above that of
  `cogni-no-renames`, in each language. Development: 0.00 in Python and TypeScript (no row is
  flagged by `cogni` and not by the control).
- **H7** (the benefit predicted for the feature) The false-alarm rate of `cogni` is at least 0.1
  points below that of `cogni-no-renames`, in each language. Development: TypeScript 2.51% to 2.13%,
  Python 3.44% to 3.44%, so the prediction is expected to hold for TypeScript and not for Python.
  If it does not hold in a language, the claim "following renames lowers false alarms" is withdrawn
  for that language, whatever the other languages show.
- **H8** (the follows are right) Among the rows where `cogni-no-renames` flags and `cogni` does not
  because a rename was followed (three widths together, at least 20 such rows pooled per language;
  fewer is "not testable", not "supported"), at least 95% are rows where the claim holds at the place
  Cogni named, as the answer key's own code judges (`holds_there`). Development (three widths): 39 of 39 in Python, 46 of 46 in TypeScript.
  Rows newly flagged by `cogni` and not by the control are counted and listed.

**The whole parameter list** (Python, `cogni` against `cogni-no-signatures`, exact width, strict key):

- **H9** On the claim kind `signature` (at least 30 outdated rows pooled, else "not testable"):
  `cogni` catches at least 95% and at least 5.0 points more than `cogni-no-signatures`.
  Development: 100% against 83.2%; that was the kind the check was written for, so it is not an
  independent figure.
- **H10** On the old kinds, the false-alarm rate of `cogni` is at most 0.5 points above that of
  `cogni-no-signatures`. Development: 3.82% against 3.59% (0.23 points).
- **H11** On the kind `signature`, false alarms at most 1.0%. Development: 0.23%.

**JavaScript and Go** (all kinds, strict key, exact width, no earlier set):

- **H12** JavaScript: caught at least 95% **and** false alarms at most 5.0%. Development (two
  libraries, tuned on): 100% and 4.8%. Both parts are reported; the hypothesis needs both.
- **H13** Go: caught at least 95% **and** false alarms at most 5.0%. Development (three libraries,
  tuned on): 100% and 1.4%.

**Text search** (exact width, pooled):

- **H14** In Python and TypeScript, `cogni` catches more outdated memories than `line-search` and has
  fewer false alarms (as H5 of set 3). In JavaScript and Go, `cogni` catches more than `line-search`;
  the false-alarm comparison is reported but is not part of the hypothesis (development: JavaScript
  4.8% against 6.8%; Go 1.4% against 1.3%, so no advantage is expected in Go).

**The answer key** is code too, and written by the same author as the detector:

- **H15** In the audited sample of disagreements (below), the answer key is judged wrong in at most
  10% of the sampled rows, per language. The counts are reported whether or not this holds.

**Audit of the answer key.** A disagreement is a row at exact width where `cogni` and the strict key
differ in the way that counts against the detector: a *miss* (key: outdated, `cogni`: not flagged)
or a *false alarm* (key: true, `cogni`: flagged). Per language, all misses if there are at most 30,
else 30 of them, and 30 false alarms (all if fewer), are sampled by `sha256("<seed>:audit:<lang>:<miss
or false-alarm>:<row id>")` order with the seed of this document, by `bench/set4_report.py`; the row
id is the repository's directory name and the index of the row in that repository's stored rows. The claim
behind each sampled row is recovered by re-running the repository with `bench/set4/explain_rows.py`
(deterministic; it checks that kind and verdict of every row it reproduces match the stored rows) and read by hand at the old and
the new commit. Each gets one label: `detector-wrong` (a reading by hand agrees with the key and the
detector is wrong), `key-wrong` (a reading by hand disagrees with the key and the detector is right),
`claim-narrower` (false alarms only: the claim still holds as the key says, but the cited code changed
in a way the claim does not cover; a cost of citing more than the claim, not an error of either),
`unestablished`. The totals of all disagreements and of the sampled ones and the labels are
reported; a share over the whole set is an extrapolation and is labelled so. If H15 fails for a
language, the headline numbers of that language are reported with the first and the corrected figures
(rows with a wrong key re-labelled), and the language is marked "key unreliable".

Everything else in the report (padded and whole-symbol widths, per-kind tables, precision, cautions,
per-project tables, rename-aware keys, the old kinds against all kinds) is exploratory and is
labelled so. There are fifteen numbered hypotheses, H5 to H8 are judged once for Python and once for TypeScript,
and none is corrected for multiple comparisons.

## What counts as failure

- Any of H1 to H15 not met is reported as "not supported" in the first paragraph of the results, not
  in a footnote. "Not testable" (too few rows) is said in the same place and is not a pass.
- If rename following costs more than H5 allows, or adds false alarms (H6), say so and say whether
  `cogni-no-renames` would have been the better default for that language.
- If the whole-parameter-list check adds more false alarms than H10 allows, say so and say whether
  `cogni-no-signatures` would have been the better default.
- If, at exact width, text search has a higher catch rate (or, in Python and TypeScript, lower
  false alarms) than `cogni` in a language, the claim that `cogni` beats text search is withdrawn for
  that language.
- A JavaScript or Go catch rate or false-alarm rate outside H12 or H13 means that the language is
  reported as "not shown on unseen projects", with the figures; the development numbers are then not
  quoted as if they predicted anything.
- Any single repository with caught below 85% or false alarms above 6%, or with fewer than 100 checks
  or fewer than 20 outdated memories, is named as an outlier or as thin evidence. This does not change
  the pooled judgement.
- If fewer than 4 of the 5 repositories of a language run to completion, that language is reported as
  incomplete; with fewer than 3 no pooled claim is made for it.
- Any outdated memory that `cogni` misses at exact width is listed afterwards by repository, kind and
  file. Causes that were not established are said to be unestablished.

## Rules

- **Nothing is tuned on set 4, before or after.** No detector change is made because of these
  results. What is learned goes into the limits and into a list of ideas. Anything built from it is
  tuned on the development projects only, and a claim about it needs a new unseen set with its own
  pre-registration. A failed hypothesis is a result and stays in the report and in `docs/BENCHMARK.md`.
- A repository that cannot be run (too little history, a crash, or no result after 6 hours on one
  machine) is reported as such and not replaced. Only a filter failure before the run replaces a
  project (above).
- No repository is dropped or swapped because of what its code or results look like.
- If an answer key is wrong, both the first and the corrected numbers are reported.
- The graders (`stalebench.py`, `stalebench_ts.py`, `stalebench_js.py`, `stalebench_go.py`,
  `ts_truth.js`, `js_truth.js`, `go_truth/main.go`), the controls, `bench/set4/run.sh` and
  `bench/set4_report.py` are those at the freeze commit; a change after the first run is reported as a
  correction with both sets of numbers.
- No model is run and no money is spent: the benchmark is deterministic given the pinned commits, and
  a rerun must give the same rows (the harness seeds its sampling).

## Limits of this pre-registration

- This is a git commit that was pushed to GitHub before any project of this set was cloned (GitHub
  recorded the push of `51fd568` at 2026-12-13 23:39:26 UTC; the runner writes a UTC time for each
  clone into its log). It records the order of work and is not independent proof: the author could
  have rewritten history, or looked at the projects before. A reader can check that the push time
  precedes the clone times in the published run log. The draw was run once, on the list
  as committed; the order of the two commits (the list and script, then the result of the draw) is the
  only evidence of that.
- The candidates are well known, and the author and the AI assistant that helped write the detector
  know many of them in general. Their code was not read for this selection, but indirect familiarity
  cannot be ruled out. The candidate list is the author's own, from memory, and its names, licences,
  languages and sizes were not checked before the draw; a candidate that fails the filters is replaced,
  so the final sample is "a random draw among the candidates that pass", not among all projects.
- The same author, with an AI assistant, wrote the detector and all four answer keys. The JavaScript
  key is a copy of the TypeScript key with CommonJS added, so the two are not independent of each
  other. The audit of H15 is also done by that author, and is a sample.
- JavaScript and Go were tuned on two and three development libraries; Rename following and the
  parameter-list check on three Python and three TypeScript ones. The development numbers quoted
  here are not results.
- The strict key counts a followed rename as a miss, and the rename-aware keys are written by the same
  author; "caught" for Python and TypeScript is therefore partly a property of the key.
- A citation that shows only part of a signature is not covered by the parameter-list check
  (documented in `docs/HOW_IT_WORKS.md`); the `signature` claims cite the whole header, the case the
  check was made for, so H9 does not measure real agent-written notes. Whole-function and padded
  citations are not claims about the list.
- The whole-project mix is lopsided by design (random draw), and several candidates are monorepos or
  contain generated, vendored or example trees that a language-level filter cannot exclude.
- Set 4 can show the detector generalises to twenty more mature open-source projects in four
  languages. It cannot show that it helps an agent, and it does not test claims about behaviour that
  cannot be checked from structure.

## Edits after registration

This file was registered as commit `51fd568`. Later commits changed its wording only: the placeholders
for the pinned commits are written as `<<to be filled at clone time>>`, the sentence about who pins
the commits no longer names a role, and the first bullet of the limits section states the push time.
No hypothesis, filter, seed, candidate, threshold or rule was changed; `git diff 51fd568 -- bench/PREREGISTRATION-v6-set4.md`
shows every change.
