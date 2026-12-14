# Set 4: summary and deviations

Pre-registered in `bench/PREREGISTRATION-v6-set4.md` (seed 20261213, freeze commit
0f51a6d). Detector level 6. Nothing was tuned on these repositories. Full tables:
`set4.md`; pooled rows: `set4-{py,ts,js,go}.rows.jsonl.gz`.

## Not supported or not testable (read these first)

- **H5 TypeScript: NOT SUPPORTED.** Rename following cost 2.79 points of strict-key catch
  (cogni 96.2% against cogni-no-renames 99.0%); the registered limit was 2.5. It also lowered
  false alarms (1.3% against 1.7%), but the catch cost is a real regression to report.
- **H8 Python: not testable.** Only 19 followed rename rows (20 needed).
- **H15 (answer-key audit): not judged.** The disagreement sample is written to
  `set4-audit-sample.jsonl`; no independent labels exist yet.
- Outliers: facebook/lexical caught 81.1% (below the 85% flag); node-red/node-red had 28.9%
  false alarms (the pooled JavaScript figure of 3.1% hides this, and its interval
  [1.2%, 5.8%] is wide for that reason).

## Supported

H1-H4, H6, H7, H9-H14 (Python 97.5% caught / 1.7% false alarms; TypeScript 96.2% / 1.3%;
JavaScript 97.3% / 3.1%; Go 98.2% / 1.3%; the `signature` kind catches 99.1% against 76.1%
without it; cogni catches more than line-search in all four languages).

## Deviations from the plan

- The GitHub API was unavailable in the run environment, so repository metadata (language,
  licence, stars, size, last push) came from a small local shim, not the API. The shim reported
  `parcel` and `dbt-core` as Rust, which is wrong for dbt-core; both were dropped by the
  language filter exactly as the rule says, and the next reserve was used.
- The harness crashed on JavaScript and Go trees (a missing `moves` attribute). The fix
  (commit 0f5c0a7, cherry-picked to main) changes only the two harness files; `src/` is
  byte-identical to the freeze commit. Affected repositories were rerun
  (`*.crashed-at-0f51a6d.txt` were kept in the working folder, not published).
- sympy/sympy was killed by the machine's memory limit three times (exit 137) and is recorded as
  a failed slot. It was not replaced as a hard-filter failure.
- Hard-filter failures and their reserve replacements are in `set4-run-log.txt`:
  spaCy, pytorch/vision, pyca/cryptography, dbt-core (Python); nx (TypeScript); parcel,
  playcanvas, knex, serverless (JavaScript); gin, ent, testify, zap, viper (Go).
  Python ran 4 repositories, not 5.
- The audit sample (H15) is unlabelled. Nobody has judged whether the answer key is right in
  the sampled disagreements.
