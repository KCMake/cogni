# Contributing

Thanks for looking. Bug reports, wrong verdicts (a memory called VERIFIED that is no
longer true, or OUTDATED that still is) and new benchmark projects are all welcome.

## Set up

Python 3.10 or newer. Node is not needed to run the tests.

```bash
python -m venv .venv && . .venv/bin/activate     # on Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

## Run the checks

CI runs exactly these; please run them before opening a pull request.

```bash
pytest               # the whole suite: about 2,150 tests, about a minute on two cores
ruff check .         # lint and import order
mypy                 # type-checks src/cogni (configured in pyproject.toml)
cogni demo           # end-to-end tour in a temporary folder
```

If you change `evidence.py` or `detectors.py`, rebuild the browser playground, or
`tests/test_playground.py` fails:

```bash
python playground/build.py
```

Add a test for every behaviour change. The tests in `tests/test_adversarial.py` and
`tests/test_review_fixes.py` show the style: a small piece of code, an edit, and the
verdict you expect.

## The detector is tuned only on the development repositories

The checking method is designed and debugged on a fixed set of **development**
projects only (click, requests and jinja for Python; hono, zod and tRPC for
TypeScript). Everything else is a **test** project.

The reason: a method adjusted until it scores well on the data it is scored on looks
better than it is. The published numbers mean something only if the test projects had no
influence on the rules. So:

- Do not adjust a rule, threshold or pattern because of what you saw on a test project.
  If a test project shows a real bug, record it as a known limit in `README.md` and
  `docs/BENCHMARK.md` and, if you want it fixed, fix it from a development project or from
  a small hand-written case, then re-evaluate on **new** unseen projects.
- A project that has been inspected is no longer unseen. Mark it as such in
  `docs/BENCHMARK.md` (see "Which projects were used for what").
- Report what comes out, including worse numbers. If the answer key (the grader) turns
  out to be wrong, report the numbers before and after the fix.
- Unit tests and hand-written cases may of course use any code.

## Add a benchmark project

StaleBench is in `bench/`. It needs a local clone with real history.

1. Pick a project that nobody has used for development or testing here (check the table
   in `docs/BENCHMARK.md`). Decide before running whether it is a development or a test
   project.
2. For a test project, write its name down in a commit **before** you clone it, and
   freeze the detector first. `bench/PREREGISTRATION-v3.md` is the pattern: what is
   frozen, which projects, what will be run, and the rule that nothing changes in
   response to the results. This records the order of work; it is not independent proof.
3. Clone it (the full history, not `--depth 1`) and run:

   ```bash
   python bench/stalebench.py path/to/a/python/clone
   npm install --no-save typescript@5     # the TypeScript answer key uses the compiler
   NODE_PATH=node_modules python bench/stalebench_ts.py path/to/a/typescript/clone
   NODE_PATH=node_modules python bench/stalebench_js.py path/to/a/javascript/clone
   ```

4. Summarise with `python bench/report.py <rows file>`, save the tables and the gzipped
   rows under `bench/results/`, and add the project to the table in
   `docs/BENCHMARK.md` and to the README's summary if it changes a number.
5. Run it once. If it cannot run (too little history, a crash), report that rather
   than swapping in another project.

## Pull requests

- Keep a change small and say what it fixes. Link the issue if there is one.
- Add a line under "Unreleased" in `CHANGELOG.md` for anything a user would notice.
- By contributing you agree that your work is released under the MIT license.

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md). To report a security problem,
see [SECURITY.md](SECURITY.md).
