# Quickstart

Python 3.10 or newer, plus pipx (or uv). Cogni is not on PyPI yet, so start from a
checkout of this repository.

```bash
# 1. Install, from the repository's top folder
pipx install .                      # or: uv tool install .
cogni demo                          # a short tour in a temporary folder

# 2. Try it on a throwaway project
mkdir -p /tmp/try/app && cd /tmp/try && git init -q
printf 'MAX_UPLOAD = 10\n' > app/config.py
cogni add "Uploads are capped at 10 MB" -c "app/config.py::MAX_UPLOAD"   # prints an id
cogni recall upload                 # VERIFIED against the current code
printf 'MAX_UPLOAD = 25\n' > app/config.py
cogni recall upload                 # OUTDATED, with what changed
cogni check; echo "exit code $?"    # 1 when anything is outdated: use it in CI

# 3. Fix it (use the id that `add` printed)
cogni update <id> "Uploads are capped at 25 MB" -c app/config.py::MAX_UPLOAD
cogni check                         # 1 memory: 1 verified, 0 outdated, 0 cite no code.

# 4. Connect Claude Code (run in any folder)
claude mcp add --scope user cogni -- cogni mcp
```

Then add this to your project's `CLAUDE.md` or `AGENTS.md`, so the agent uses the tools:

```markdown
Use the cogni tools. Call recall before working in an unfamiliar area, and remember
non-obvious facts with the narrowest citation that proves them.
```

The agent gets four tools: `recall`, `remember`, `update_memory`, `forget`. Memories are
JSON files in the repository's `.cogni/` folder.

To watch an agent use them end to end (a temporary repository, the real server, no AI
model and no network):

```bash
python -m venv .venv && .venv/bin/pip install .     # from the repository's top folder
.venv/bin/python examples/agent_session.py
```

Citations: `file.py:12`, `file.py:12-14`, `file.py::Client.retries`,
`file.py::fetch(timeout)`, `file.ts::Client.fetch`. Narrow ones raise fewer false alarms.
More in the [README](../README.md).
