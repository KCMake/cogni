# Using Cogni in Claude Code, CI, pre-commit and AGENTS.md

Cogni is not on PyPI yet, so every recipe below installs it from this repository. Memories
live in `.cogni/` and must be committed: a CI job can only check what is in the checkout.

- [`cogni check --format github`](#annotations-on-pull-requests): errors on the cited lines
- [GitHub Action](#github-action): one `uses:` line
- [pre-commit](#pre-commit)
- [Claims in AGENTS.md or CLAUDE.md](#claims-in-agentsmd-or-claudemd): `cogni import`
- [Claude Code](#claude-code): hooks, plugin, skill, slash command and MCP server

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

## Claude Code

Cogni ships a Claude Code plugin (`integrations/claude-code/`) and a hook command,
`cogni hook`. The hooks tell Claude when a stored note has gone out of date, without Claude having
to call anything; the plugin also adds the MCP server, a skill and a slash command.

**Status, stated plainly.** This was tested against the documented hook protocol with simulated
standard input (`tests/test_hooks.py`: the documented JSON shapes go through the real command in a
child process), and the plugin and marketplace files pass `claude plugin validate` (Claude Code
2.1.346). A local marketplace add and install (`claude plugin marketplace add <folder>`, then
`claude plugin install cogni@kcmake-cogni`, in a throwaway home folder) worked, and
`claude plugin details cogni` listed the two hooks, the MCP server, the skill and the command.
**It has not been run inside a Claude Code session with a model**, so that Claude sees the hook
text, and what it does with it, is untested. Whether it makes an agent more accurate has not been
measured.

### Install

1. Put the `cogni` command on your `PATH` (the hooks and the MCP server both run it; Python 3.10 or
   newer; Cogni is not on PyPI yet):

   ```
   pipx install git+https://github.com/KCMake/cogni    # or: pip install git+https://github.com/KCMake/cogni
   cogni --version
   ```

2. In Claude Code, add this repository as a marketplace and install the plugin:

   ```
   /plugin marketplace add KCMake/cogni
   /plugin install cogni@kcmake-cogni
   ```

   (Shell form: `claude plugin marketplace add KCMake/cogni`, then
   `claude plugin install cogni@kcmake-cogni`. Adding from GitHub has not been run, because the
   files are not on GitHub's `main` yet; adding from a local clone has.) To try the plugin
   without a marketplace, start Claude Code with `claude --plugin-dir /path/to/cogni/integrations/claude-code`.

3. Work in a repository that has notes (`cogni add`, or the MCP tools; commit `.cogni/`). Without
   a `.cogni/memories/` folder the hooks print nothing.

If `cogni` is not on `PATH`, each hook fails with "command not found" (exit code 127). Claude Code
documents any exit code other than 0 and 2 as a non-blocking error, so the session goes on without
the hooks. The plugin does not use `${CLAUDE_PLUGIN_ROOT}`, because it bundles no scripts; it
calls `cogni` from `PATH`.

Without the plugin, the same two hooks can go in `.claude/settings.json` (the documented
`settings.json` form):

```json
{
  "hooks": {
    "SessionStart": [{"hooks": [{"type": "command", "command": "cogni hook SessionStart", "timeout": 30}]}],
    "PostToolUse": [{"matcher": "Edit|Write|MultiEdit",
                     "hooks": [{"type": "command", "command": "cogni hook PostToolUse", "timeout": 30}]}]
  }
}
```

### What the hooks do

| Event | Output (`additionalContext`) | Silent when |
|---|---|---|
| `SessionStart` | How many notes are VERIFIED, OUTDATED (cited code changed) and MISSING (cited code gone), and the OUTDATED and MISSING notes (up to 10) with what changed | there is no `.cogni/memories/`, or it is empty |
| `PostToolUse`, matcher `Edit\|Write\|MultiEdit` | The notes that cite the edited file, and are OUTDATED now, with what changed and, for a constant or default, what it says now | no note cites the file, or none of them is outdated |
| `UserPromptSubmit` (not in the plugin; add it yourself) | Up to three notes that match the prompt by keyword, with their status | the prompt has no matching note |

Example of what Claude receives after an edit (one JSON object on standard output; `additionalContext`
is a string, shown here with its line breaks):

```
Cogni: after the change to app/config.py, 1 stored note citing it is OUTDATED against the code now on disk (1 other note(s) citing it still verify). Quoted notes, written earlier:
- [2602eca6] "Uploads are capped at 10 MB" (cites app/config.py:1: the cited code changed; MAX_UPLOAD = 10 is no longer found, it is now: MAX_UPLOAD = 20)
```

- The text states facts. It does not tell Claude what to do; the skill (`skills/cogni/SKILL.md`)
  carries the rules: treat OUTDATED as "re-read the code", never answer from an OUTDATED note.
- It is capped well below Claude Code's 10,000 character limit (at most 10 notes are named, each
  note's text is cut to 220 characters).
- On `PostToolUse` only notes that cite the edited file, directly or as a constant it reads from
  there, are re-checked, not the whole store.
- Always exit code 0, including after malformed input or any internal error (the error goes to
  standard error). The hook never uses exit code 2 or `decision: "block"`, so it cannot stop an
  edit or a prompt.
- Time: checking stops after 8 seconds (the output says how many notes were not reached), and
  after 25 seconds the process gives up and exits 0 with no output; `hooks.json` asks Claude Code
  to stop it at 30. On the 2-core Linux sandbox used for development (single runs, not a
  benchmark), a store of 4 notes took about 0.08 s from process start to exit, and 2,001 notes
  about 0.2 s whether all verified or all outdated. Looking for moved code in a large repository
  can take longer.
- The `UserPromptSubmit` matching is the same keyword ranking as `cogni recall`, with common words
  removed. It was not tuned and may surface weakly related notes, which is why it is off by default.
  To use it, add `{"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "cogni hook UserPromptSubmit"}]}]}}`
  to your settings.

### What the hooks do not do

- They report; they never change a note, a file or `.cogni/`. Fixing a note is `update_memory`,
  `forget`, `cogni update` or `cogni confirm`.
- Only edits made through the Edit, Write and MultiEdit tools are seen. A change made by a shell
  command (`sed`, `git checkout`, a formatter) is noticed at the next `SessionStart` or `cogni check`.
- There is no memory between calls: a note that was already outdated before an edit is named again
  after every later edit of a file it cites, until it is fixed or forgotten.
- A note whose cited code moved to another file is not matched when that other file is edited
  (it is still found at `SessionStart`).
- Only OUTDATED and MISSING notes are reported after an edit. Notes that cannot be checked
  (UNCHECKED) are only counted at `SessionStart`, and "verified with a caution" notes are not
  mentioned by the hooks at all (`recall` and `cogni check` show them).
- They do not decide whether a note is still true in words, only whether the code it cites changed
  (see [HOW_IT_WORKS.md](HOW_IT_WORKS.md) and [BENCHMARK.md](BENCHMARK.md) for what that detects
  and its false alarm rate). A false alarm costs Claude a re-read of the code.

### Privacy

The hook code opens no network connection and calls no model. It reads `.cogni/memories/*.json`
and the source files the notes cite, may run `git ls-files` in the project when looking for moved
code, and writes nothing. What it prints goes into Claude's context like anything else in a
session, so the note wording, the cited file names and, for a changed constant, one line of the
current value are sent to the model provider you use with Claude Code. A value that looks like a
secret is left out. The plugin's MCP server is the same `cogni mcp` described in the README: no
network access either.

Note text and file names come from `.cogni/`, which arrives with a cloned repository, so they are
treated as untrusted: control and invisible characters are removed, quotes and angle brackets are
neutralised, and every note is shown as a quote inside Cogni's own sentence. `tests/test_hooks.py`
tries a note that contains a closing `</system-reminder>` tag, line breaks and escape codes. That
reduces the chance that a note can steer Claude; it is not a guarantee, and a repository you do not
trust can still put misleading text in a note.

### Turning it off

- Set `COGNI_HOOK_DISABLE=1` (also `true`, `yes`, `on`) in the environment Claude Code starts with
  (or under `"env"` in `settings.json`): every `cogni hook` call then prints nothing.
- `claude plugin disable cogni@kcmake-cogni` or `/plugin` disables the plugin (hooks, skill, command
  and MCP server together); uninstalling removes it. If you added the hooks to `settings.json`,
  delete those entries.
- To keep the MCP server and skill but drop the hooks, install the MCP server alone
  (`claude mcp add --scope user cogni -- cogni mcp`) and do not install the plugin.

### What was verified against the Claude Code documentation, and what was not

Read from code.claude.com/docs on 2026-12-13 (hooks, plugin manifest, components and marketplace
pages) and confirmed where noted by running the Claude Code 2.1.346 command line:

| Used here | Status |
|---|---|
| Hook input is one JSON object on stdin with `session_id`, `transcript_path`, `cwd`, `hook_event_name`; `PostToolUse` adds `tool_name`, `tool_input`, `tool_response`, `tool_use_id` | documented |
| `Write` and `Edit` `tool_input.file_path` (absolute); `Write` `tool_response` has `filePath` | documented |
| `UserPromptSubmit` has `prompt`; `SessionStart` has `source` | documented |
| Output `{"hookSpecificOutput": {"hookEventName": ..., "additionalContext": ...}}`; the JSON must be the only thing on stdout; strings capped at 10,000 characters | documented |
| Exit 0 applies the JSON; exit 2 blocks (for `SessionStart`, stderr shown to the user only); other codes are non-blocking errors | documented |
| `timeout` in a command hook is in seconds | documented |
| `hooks/hooks.json` has a top-level `"hooks"` key; `.mcp.json` has `"mcpServers"`; skills and commands take a `description` in frontmatter; a command `commands/cogni-check.md` runs as `/cogni:cogni-check` | documented |
| `plugin.json` fields `name`, `version`, `description`, `author`, `homepage`, `repository`, `license`, `keywords`; `marketplace.json` fields `name`, `owner`, `plugins[].name/source/description`, relative `source` starting with `./` | documented, and accepted by `claude plugin validate` |
| `tool_input` of `MultiEdit` (assumed `file_path`) and of `NotebookEdit` (assumed `notebook_path`) | **not verified**: the documentation retrieved does not describe them; the code also reads `path` and `filePath` and `tool_response.filePath` defensively |
| Hooks and the skill actually running in a session, and Claude using the text | **not verified**: not run in a session with a model |
| `/plugin marketplace add KCMake/cogni` from GitHub | **not verified**: the files are not on GitHub yet; the same flow was run from a local folder |
| Windows and macOS | **not verified**: only Linux; Claude Code documents backslash paths on Windows, which Python's `Path` reads on Windows but this code has not been run there |
| Whether standard error on exit 0 is shown anywhere | **not verified** (it is only a diagnostic) |
