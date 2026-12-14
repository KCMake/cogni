# Security

## What Cogni refuses to store

Memories are saved as plain JSON in `.cogni/`, and they contain copies of the cited
lines. People commit and share that folder, so Cogni refuses to cite or store:

- files outside the repository, and the internal `.git` and `.cogni` folders;
- files that usually hold secrets, such as `.env*`, `*.pem`, `*.key`, SSH keys,
  `.npmrc`, `.pypirc`, `.netrc`, `*.tfstate`, `*.tfvars`, and `*credentials*.json`;
- lines that contain well-known secret formats: private keys, AWS, GitHub, Slack,
  Stripe, Google and npm tokens, signed tokens, `sk-` API keys, passwords and tokens
  inside URLs, bearer tokens, and secrets assigned to names such as `SECRET_KEY = "..."`
  (quoted anywhere), or `password: x`, `password = x` and `export DB_PASSWORD=x` (unquoted,
  in files that are not source code, when the value is at least 8 characters with a digit
  or a symbol).

This is a safety net, not a guarantee. It recognises known shapes and names, not every
secret: a plain-word password, a value in a name it does not recognise, or a secret in an
unusual format is saved. Do not cite files that hold real credentials, and look through `.cogni/` before
committing it to a public repository.

Memory text from a repository you did not write can try to instruct your agent. Cogni
validates stored fields and stops stored text from forging a VERIFIED line, but it
cannot judge what a note says. Review `.cogni/` in repositories you do not trust.

The full list of patterns is in `src/cogni/worktree.py`.

## Supported versions

The project is pre-release (0.1.x). Only the latest commit on the default branch is
supported.

## Reporting a problem

- **A vulnerability** (for example: a way to cite a file outside the repository, to read
  or write another project's memories, to forge a VERIFIED line, or to make Cogni run
  code from a repository): use GitHub private vulnerability reporting on
  [this repository's Security tab](https://github.com/KCMake/cogni/security/advisories/new).
  Do not put details in a public issue. Include the Cogni version, your Python version,
  and the smallest steps that reproduce it.
- **A secret that Cogni stored when it should have refused** (a token shape or file
  name that is missing from the lists): open a public issue with a made-up example of the
  shape, never a real credential.
- **Anything else** (wrong answers, crashes): open an
  [issue](https://github.com/KCMake/cogni/issues).

This is a small project maintained in spare time. Reports are read, but there is no
guaranteed response time.
