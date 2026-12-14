# Rename following on the development projects

Run on the development projects only (Python: click, requests, jinja; TypeScript: hono, zod,
tRPC), with the default StaleBench settings (8 starting commits, horizons 25/100/400, 25 claims
per kind, seed 0). Nothing here is an unseen-set result, and the thresholds in
`src/cogni/renames.py` were chosen on these projects. Each project is at the commit recorded in
the `config.heads` of its earlier run (click 656c391b, requests 76dfda3d, jinja 5ef70112; hono
9ead0de6, zod 9758cb66, tRPC 9ca380f2).

Produced with `python bench/stalebench.py click requests jinja` (and `stalebench_ts.py`), then
`python bench/rename_report.py ROWS --base ROWS_OF_THE_UNMODIFIED_DETECTOR`. The rows are
`rename-dev-py.rows.jsonl.gz` and `rename-dev-ts.rows.jsonl.gz`. `cogni-no-renames` is the
detector with rename following switched off; it matched the unmodified detector's `cogni` flag on
every one of the 41,400 Python and 39,342 TypeScript rows ("rows where cogni-no-renames
differs: 0").

The strict key (the one StaleBench always used) calls a claim about `get` false once `get` has
another name, so every followed rename counts as a missed outdated memory under it. The other two
keys were written for this change, in code that does not import Cogni, and are described in
`bench/rename_report.py`.

Re-run after merging the whole-parameter-list check and JavaScript (detector level 6); `cogni-no-renames` was compared with the merged detector (whole-parameter-list check and JavaScript) without rename following.

## Python


### exact citations: 13800 checks

strict key

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 100.00% [100.00%, 100.00%] (1302/1302) | 3.44% [2.52%, 4.42%] (430/12498) |
| after (cogni) | 97.39% [94.30%, 99.38%] (1268/1302) | 3.41% [2.51%, 4.39%] (426/12498) |

rename-aware key (pure rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 100.00% [100.00%, 100.00%] (1296/1296) | 3.49% [2.58%, 4.46%] (436/12504) |
| after (cogni) | 97.45% [94.36%, 99.47%] (1263/1296) | 3.45% [2.57%, 4.42%] (431/12504) |

rename-aware key (pure or line-similar rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 100.00% [100.00%, 100.00%] (1252/1252) | 3.83% [2.81%, 4.97%] (480/12548) |
| after (cogni) | 97.36% [93.83%, 99.46%] (1219/1252) | 3.79% [2.78%, 4.92%] (475/12548) |


### padded citations: 13800 checks

strict key

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 99.23% [98.30%, 99.85%] (1292/1302) | 11.47% [9.06%, 13.97%] (1433/12498) |
| after (cogni) | 98.62% [97.14%, 99.61%] (1284/1302) | 11.44% [9.06%, 13.95%] (1430/12498) |

rename-aware key (pure rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 99.23% [98.29%, 99.85%] (1286/1296) | 11.51% [9.10%, 14.00%] (1439/12504) |
| after (cogni) | 98.69% [97.12%, 99.69%] (1279/1296) | 11.48% [9.10%, 13.96%] (1435/12504) |

rename-aware key (pure or line-similar rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 99.20% [98.13%, 99.85%] (1242/1252) | 11.82% [9.33%, 14.45%] (1483/12548) |
| after (cogni) | 98.64% [96.86%, 99.69%] (1235/1252) | 11.79% [9.33%, 14.42%] (1479/12548) |


### whole-symbol citations: 13800 checks

strict key

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 99.85% [99.58%, 100.00%] (1300/1302) | 25.41% [21.86%, 29.52%] (3176/12498) |
| after (cogni) | 99.39% [98.59%, 99.86%] (1294/1302) | 25.40% [21.86%, 29.51%] (3175/12498) |

rename-aware key (pure rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 99.85% [99.57%, 100.00%] (1294/1296) | 25.45% [21.87%, 29.56%] (3182/12504) |
| after (cogni) | 99.46% [98.64%, 99.94%] (1289/1296) | 25.43% [21.86%, 29.54%] (3180/12504) |

rename-aware key (pure or line-similar rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 99.84% [99.54%, 100.00%] (1250/1252) | 25.71% [22.06%, 29.85%] (3226/12548) |
| after (cogni) | 99.44% [98.54%, 99.94%] (1245/1252) | 25.69% [22.04%, 29.83%] (3224/12548) |

click: caught 100.00% -> 92.69%, false alarms 4.91% -> 4.86% (strict, exact)
jinja: caught 100.00% -> 99.24%, false alarms 3.15% -> 3.13% (strict, exact)
requests: caught 100.00% -> 99.84%, false alarms 2.41% -> 2.39% (strict, exact)

All citation styles together:
OUTDATED turned into trusted: 56   trusted turned into OUTDATED: 0
  by how it was found: {'rename': 50, 'git': 2, 'git+rename': 4}
  MOVED by rename (OUTDATED before): 54
    claim kinds: {'default': 10, 'method': 10, 'param': 5, 'signature': 4, 'calls': 12, 'base': 2, 'constant': 5, 'raises': 3, 'raises-when': 3}
    the key (strict) calls them still true: 6 | rename-aware key calls them still true: 9 | a pure rename was found by the key: 3
    an independent line-similar rename exists: 0 | and it is the place Cogni named: 0
    the claim holds at the place Cogni pointed to (key's own check): {True: 54}
    followed although the claim does not hold there: 0
  imported back / git-moved file: 2 | strict key says still true: 2
OUTDATED with the rename named in the answer: 52
rows where cogni-no-renames differs from the unmodified detector: 0
flag differences in the baselines (file-hash, line-search, ...): 0

## TypeScript


### exact citations: 13114 checks

strict key

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 99.16% [97.40%, 100.00%] (826/833) | 2.51% [1.67%, 3.42%] (308/12281) |
| after (cogni) | 98.68% [96.68%, 99.63%] (822/833) | 2.13% [1.41%, 3.01%] (262/12281) |

rename-aware key (pure rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 99.13% [97.32%, 100.00%] (799/806) | 2.72% [1.78%, 3.70%] (335/12308) |
| after (cogni) | 98.64% [96.56%, 99.62%] (795/806) | 2.35% [1.55%, 3.31%] (289/12308) |

rename-aware key (pure or line-similar rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 99.10% [97.21%, 100.00%] (771/778) | 2.94% [1.94%, 4.01%] (363/12336) |
| after (cogni) | 98.84% [96.74%, 99.82%] (769/778) | 2.55% [1.67%, 3.61%] (315/12336) |


### padded citations: 13114 checks

strict key

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 99.16% [97.25%, 100.00%] (826/833) | 6.41% [4.74%, 8.36%] (787/12281) |
| after (cogni) | 94.96% [90.17%, 99.35%] (791/833) | 6.25% [4.60%, 8.15%] (767/12281) |

rename-aware key (pure rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 99.13% [97.16%, 100.00%] (799/806) | 6.61% [4.89%, 8.65%] (814/12308) |
| after (cogni) | 95.66% [91.37%, 99.34%] (771/806) | 6.39% [4.72%, 8.41%] (787/12308) |

rename-aware key (pure or line-similar rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 99.10% [97.03%, 100.00%] (771/778) | 6.83% [5.06%, 8.90%] (842/12336) |
| after (cogni) | 96.40% [91.91%, 99.81%] (750/778) | 6.55% [4.87%, 8.64%] (808/12336) |


### whole-symbol citations: 13114 checks

strict key

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 99.16% [97.42%, 100.00%] (826/833) | 14.67% [11.97%, 17.73%] (1802/12281) |
| after (cogni) | 98.32% [95.70%, 99.79%] (819/833) | 14.54% [11.76%, 17.64%] (1786/12281) |

rename-aware key (pure rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 99.13% [97.35%, 100.00%] (799/806) | 14.86% [12.09%, 17.94%] (1829/12308) |
| after (cogni) | 99.13% [97.35%, 100.00%] (799/806) | 14.67% [11.78%, 17.77%] (1806/12308) |

rename-aware key (pure or line-similar rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 99.10% [97.26%, 100.00%] (771/778) | 15.05% [12.14%, 18.21%] (1857/12336) |
| after (cogni) | 99.10% [97.26%, 100.00%] (771/778) | 14.87% [11.91%, 18.00%] (1834/12336) |

hono: caught 99.00% -> 99.00%, false alarms 2.62% -> 2.42% (strict, exact)
trpc: caught 100.00% -> 98.94%, false alarms 2.44% -> 2.42% (strict, exact)
zod: caught 98.41% -> 98.01%, false alarms 2.46% -> 1.53% (strict, exact)

All citation styles together:
OUTDATED turned into trusted: 128   trusted turned into OUTDATED: 0
  by how it was found: {'git': 82, 'rename': 44, 'git+rename': 2}
  MOVED by rename (OUTDATED before): 46
    claim kinds: {'base': 18, 'field': 3, 'default': 2, 'method': 20, 'param': 2, 'raises-when': 1}
    the key (strict) calls them still true: 0 | rename-aware key calls them still true: 14 | a pure rename was found by the key: 14
    an independent line-similar rename exists: 23 | and it is the place Cogni named: 23
    the claim holds at the place Cogni pointed to (key's own check): {True: 46}
    followed although the claim does not hold there: 0
  imported back / git-moved file: 82 | strict key says still true: 82
OUTDATED with the rename named in the answer: 16
rows where cogni-no-renames differs from the unmodified detector: 0
flag differences in the baselines (file-hash, line-search, ...): 0
