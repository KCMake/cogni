---
description: Check every stored Cogni note against the current code and report the outdated ones
---

Run `cogni check` in the project folder and read its output.

For each memory it marks OUTDATED, read the code it cites (the output names the file and lines), then decide which of these is true and say so:

- the fact changed: correct the note with the `update_memory` MCP tool (or `cogni update <id> "new wording" -c file.py::name`), citing the code as it is now;
- the fact is still true although the code moved or was renamed: re-cite it with `update_memory` using the same wording and new citations (or `cogni confirm <id> -c ...`);
- the note is no longer useful: `forget` it.

A note marked UNCHECKED could not be verified (no citation, or the cited file does not parse); read the code before relying on it. Do not answer questions from an OUTDATED note.

Finish with the one-line count `cogni check` prints and what you changed.
