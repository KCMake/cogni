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
every one of the 36,975 Python and 39,342 TypeScript rows ("rows where cogni-no-renames
differs: 0").

The strict key (the one StaleBench always used) calls a claim about `get` false once `get` has
another name, so every followed rename counts as a missed outdated memory under it. The other two
keys were written for this change, in code that does not import Cogni, and are described in
`bench/rename_report.py`.

## Python


### exact citations: 12325 checks

strict key

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 100.00% [100.00%, 100.00%] (1149/1149) | 3.44% [2.52%, 4.49%] (385/11176) |
| after (cogni) | 97.91% [95.04%, 99.65%] (1125/1149) | 3.44% [2.52%, 4.49%] (385/11176) |

rename-aware key (pure rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 100.00% [100.00%, 100.00%] (1147/1147) | 3.46% [2.54%, 4.51%] (387/11178) |
| after (cogni) | 97.91% [95.04%, 99.65%] (1123/1147) | 3.46% [2.54%, 4.51%] (387/11178) |

rename-aware key (pure or line-similar rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 100.00% [100.00%, 100.00%] (1109/1109) | 3.79% [2.76%, 4.93%] (425/11216) |
| after (cogni) | 97.93% [94.75%, 99.71%] (1086/1109) | 3.78% [2.76%, 4.91%] (424/11216) |


### padded citations: 12325 checks

strict key

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 100.00% [100.00%, 100.00%] (1149/1149) | 10.96% [8.81%, 13.33%] (1225/11176) |
| after (cogni) | 99.39% [97.93%, 100.00%] (1142/1149) | 10.96% [8.81%, 13.33%] (1225/11176) |

rename-aware key (pure rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 100.00% [100.00%, 100.00%] (1147/1147) | 10.98% [8.83%, 13.35%] (1227/11178) |
| after (cogni) | 99.39% [97.92%, 100.00%] (1140/1147) | 10.98% [8.83%, 13.35%] (1227/11178) |

rename-aware key (pure or line-similar rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 100.00% [100.00%, 100.00%] (1109/1109) | 11.28% [9.11%, 13.69%] (1265/11216) |
| after (cogni) | 99.46% [97.87%, 100.00%] (1103/1109) | 11.27% [9.11%, 13.66%] (1264/11216) |


### whole-symbol citations: 12325 checks

strict key

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 100.00% [100.00%, 100.00%] (1149/1149) | 25.73% [22.09%, 29.91%] (2876/11176) |
| after (cogni) | 99.56% [98.52%, 100.00%] (1144/1149) | 25.71% [22.03%, 29.88%] (2873/11176) |

rename-aware key (pure rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 100.00% [100.00%, 100.00%] (1147/1147) | 25.75% [22.10%, 29.91%] (2878/11178) |
| after (cogni) | 99.56% [98.51%, 100.00%] (1142/1147) | 25.72% [22.04%, 29.89%] (2875/11178) |

rename-aware key (pure or line-similar rename)

| Detector | Outdated caught [95% CI] | False alarms [95% CI] |
|---|---|---|
| before (cogni-no-renames) | 100.00% [100.00%, 100.00%] (1109/1109) | 26.00% [22.24%, 30.12%] (2916/11216) |
| after (cogni) | 99.55% [98.40%, 100.00%] (1104/1109) | 25.97% [22.22%, 30.10%] (2913/11216) |

click: caught 100.00% -> 94.59%, false alarms 4.92% -> 4.92% (strict, exact)
jinja: caught 100.00% -> 98.62%, false alarms 3.09% -> 3.09% (strict, exact)
requests: caught 100.00% -> 100.00%, false alarms 2.49% -> 2.49% (strict, exact)

All citation styles together:
OUTDATED turned into trusted: 39   trusted turned into OUTDATED: 0
  by how it was found: {'rename': 36, 'git+rename': 3}
  MOVED by rename (OUTDATED before): 39
    claim kinds: {'calls': 6, 'default': 8, 'method': 3, 'param': 10, 'raises-when': 1, 'constant': 4, 'raises': 5, 'base': 2}
    the key (strict) calls them still true: 3 | rename-aware key calls them still true: 3 | a pure rename was found by the key: 0
    an independent line-similar rename exists: 2 | and it is the place Cogni named: 2
    the claim holds at the place Cogni pointed to (key's own check): {True: 39}
    followed although the claim does not hold there: 0
OUTDATED with the rename named in the answer: 46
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
