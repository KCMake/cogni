# Using Cogni in CI, pre-commit and AGENTS.md

Cogni is not on PyPI yet, so every recipe below installs it from this repository. Memories
live in `.cogni/` and must be committed: a CI job can only check what is in the checkout.

- [`cogni check --format github`](#annotations-on-pull-requests): errors on the cited lines
- [GitHub Action](#github-action): one `uses:` line
- [pre-commit](#pre-commit)
- [Claims in AGENTS.md or CLAUDE.md](#claims-in-agentsmd-or-claudemd): `cogni import`

## Annotations on pull requests

`cogni check` exits 1 when a memory is outdated or a memory file is damaged (with
`--strict`, also when a cited file cannot be parsed). It has three output formats:

| Flag | Output |
|---|---|
| `--format text` (default) | the readable report |
| `--format json` (or `--json`) | the full report as JSON |
| `--format github` | [workflow commands](https://docs.github.com/en/actions/reference/workflow-commands-for-github-actions), then the one-line count |

In a GitHub Actions log, the `github` format puts a message on the file and line the memory
cites, in the pull request's "Files changed" tab and in the run summary. GitHub reads `file=`
from the root of the repository, so Cogni writes it relative to `$GITHUB_WORKSPACE` (which
Actions sets), even when the job runs in a subfolder through `working-directory`. Without
that variable, or for a file outside it, the path is relative to the folder Cogni runs in:

```
::error file=app/config.py,line=1,title=Cogni outdated memory::Memory 4bd6971a: Uploads are capped at 10 MB%0Athe cited code changed%0AMAX_UPLOAD = 10
1 memory: 0 verified, 1 outdated, 0 cite no code.
```

| Situation | Annotation |
|---|---|
| The cited code changed or is gone | `error`, on the lines now (or last) cited |
| A cited file cannot be parsed | `warning`; `error` with `--strict` |
| Verified, but the code around it changed (a caution) | `warning` |
| A memory file is damaged (a merge conflict?) | `error`, on that file |

GitHub limits how many annotations it shows per step (about 10 errors and 10 warnings); the
step's log holds every line, and `cogni check` without `--format github` prints the full report.

Memory text and cited paths come from `.cogni/`, which arrives with a cloned repository, so
they are treated as hostile. Every annotation is exactly one line: `%`, carriage returns and
line feeds are escaped as the Actions toolkit does, and `:` and `,` are escaped in the
`file=` and `title=` values, so a memory cannot end an annotation early, add a property
or start a second command. `tests/test_ci_output.py` tries this with newlines, `::` and
`%0A` in the text, the path and the damaged file's name.

## GitHub Action

This repository is a composite action. In a workflow, after checking out your code:

```yaml
# .github/workflows/cogni.yml
name: cogni

on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read

jobs:
  memories:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v4
      - uses: KCMake/cogni@main # pin a commit SHA once you have chosen one
```

Inputs, all optional:

| Input | Default | Meaning |
|---|---|---|
| `python-version` | `3.12` | Python used to run Cogni (3.10 or newer) |
| `strict` | `true` | `true`, `1` or `yes` (any capitals) pass `--strict`: a cited file that cannot be parsed also fails the job; anything else does not |
| `format` | `github` | `github`, `text` or `json` |
| `working-directory` | `.` | where the project is, if not at the top of the checkout |

The action runs `actions/setup-python`, which makes `python-version` the default Python for the
rest of the job, and installs Cogni into it. If later steps need another Python, run the
Action in its own job (or set `python-version` to the one they use).

The action installs Cogni from its own checkout, so the version that runs is the one named
after `@` in `uses:`. Without the action, the same job is:

```yaml
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install git+https://github.com/KCMake/cogni@main
      - run: cogni check --format github --strict
```

**Not verified:** this was written and validated against GitHub's action and workflow JSON
schemas (`check-jsonschema --builtin-schema vendor.github-actions` for `action.yml`,
`vendor.github-workflows` for the samples here), and its two scripts were run by hand, but it has not run on
GitHub Actions. Treat the first run as the test.

## pre-commit

[pre-commit](https://pre-commit.com) builds an environment from this repository and runs
`cogni check --strict` on every commit, whichever files changed (memories can go out of date
when code the commit did not touch is cited, so it is `always_run`):

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/KCMake/cogni
    rev: main # pin a commit SHA; pre-commit autoupdate can then move it
    hooks:
      - id: cogni-check
```

The hook is defined in [`.pre-commit-hooks.yaml`](../.pre-commit-hooks.yaml). It takes no
file names. It was run with `pre-commit try-repo` against a throwaway repository (passes when
verified, exits 1 when outdated). To run it only before pushing, add `stages: [pre-push]` to the hook entry.

## Claims in AGENTS.md or CLAUDE.md

Instruction files are full of statements that go stale: "uploads are capped at 10 MB",
"requests retry three times". If a bullet names the code that proves it, Cogni can verify it.

```markdown
- Uploads are capped at 10 MB [cite: app/config.py::MAX_UPLOAD]
- Requests retry three times, and the timeout is the
  module default [cite: app/client.py::fetch(retries); app/client.py::TIMEOUT]
- Always run the tests before committing.
```

Run `cogni import AGENTS.md`. Each bullet ending in `[cite: ...]` becomes a memory, with the
same citation forms as `cogni add -c` (`file.py:10-12`, `file.py::name`,
`file.py::func(param)`, `file.ts::Class.method`), separated by `;`. Paths are relative to the
repository, not to the instructions file. Bullets without `[cite: ...]` are ordinary
instructions and are left alone, as is everything inside a code block. A bullet may wrap onto
indented lines. One `.` or `;` after the closing bracket is accepted. A bullet that has
`[cite:` but does not end in a citation (words after the bracket, no closing bracket) is not
imported; Cogni warns about it on stderr and counts it as `malformed` in the summary, so a claim
is never dropped quietly.

```
$ cogni import AGENTS.md
added    AGENTS.md:1  [4bd6971a] Uploads are capped at 10 MB
refused  AGENTS.md:3  ../../etc/passwd is outside the repository
Imported 1, skipped 0 already stored, refused 1.
```

Every claim goes through the checks `cogni add` applies, one at a time: text that looks like
a secret, cited files that usually hold secrets, lines with key formats, paths outside the
repository (including symlinks that lead out), files that do not exist, and more than ten
citations are all refused and reported, and the other claims are still imported. The exit code
is 1 if anything was refused.

**It is idempotent, and it does not re-anchor.** A claim whose wording (ignoring case and
spacing) is already stored is skipped and reported, whatever code it cites now. This is
deliberate: if importing again re-recorded the code, a claim that had gone out of date would
quietly become true again. To change a claim, edit its bullet and `cogni forget` the old
memory, or use `cogni update` or `cogni confirm`. Deleting a bullet does not delete its memory.

**The code is recorded as it is when you import.** Run `cogni import` when you have just read
the code and the claims are true, as with `cogni add`, and commit `.cogni/`. Importing in CI
would only record whatever the code says that day and always pass. What CI does is:

```yaml
      - uses: actions/checkout@v4
      - uses: KCMake/cogni@main            # cogni check: are the stored claims still true?
      - run: cogni import AGENTS.md --check # is every cited bullet stored? writes nothing
```

`--check` exits 1 if a bullet in the file is not stored yet, would be refused or is malformed, so a claim
added to `AGENTS.md` without being imported cannot go unverified. (The last step relies on the
action having left `cogni` on the `PATH`, which `setup-python` does; with `pre-commit` or
without the action, install Cogni first.)

Limits: a claim is one bullet (`-`, `*` or `+`); the file may be up to 1 MB and hold 500
cited claims; the wording is stored as written, so it is as untrusted as any memory when an
agent reads it back.
