# Go replay on the development projects (cobra, mux, chi)

DEVELOPMENT numbers, not a result: every Go behaviour in `src/cogni/golang.py` was tuned on
these three libraries. The answer key is `bench/go_truth/main.go` (go/ast), not Cogni's parser.
Command: `python bench/stalebench_go.py mux chi cobra --horizons 25 100 400 --out go-dev.json`
(8 starts, 25 claims per kind, seed 0). Commits (HEAD when cloned): cobra 27be41434d81,
mux db9d1d0073d2, chi 7a71d40988a6. Raw rows: `go-dev.rows.jsonl.gz`.


### exact citations, by kind

| Kind | Checks (outdated) | Cogni caught | Cogni false alarms | Text search caught | Text search false alarms |
|---|---|---|---|---|---|
| calls | 1000 (84) | 100.0% | 5.8% | 89.3% | 3.4% |
| case | 522 (16) | 100.0% | 0.0% | 100.0% | 0.0% |
| constant | 551 (42) | 100.0% | 0.0% | 92.9% | 1.2% |
| embed | 56 (0) | n/a | 0.0% | n/a | 0.0% |
| exit | 377 (12) | 100.0% | 3.0% | 66.7% | 0.0% |
| field | 1000 (52) | 100.0% | 0.0% | 82.7% | 0.0% |
| guard-const | 94 (13) | 100.0% | 12.3% | 15.4% | 0.0% |
| guard-exit | 1000 (84) | 100.0% | 2.5% | 65.5% | 0.2% |
| imethod | 389 (12) | 100.0% | 0.0% | 100.0% | 1.3% |
| param | 1000 (61) | 100.0% | 1.1% | 100.0% | 3.5% |
| receiver | 1000 (21) | 100.0% | 0.2% | 100.0% | 1.1% |
| result | 1000 (34) | 100.0% | 0.0% | 100.0% | 1.1% |
| return | 1000 (82) | 100.0% | 1.3% | 87.8% | 0.2% |
| var | 113 (17) | 100.0% | 0.0% | 100.0% | 8.3% |

verdicts UNPARSED: 0 of 27306; anchors written with no facts (file unreadable at the base commit): 15

### exact citations (9102 checks, 530 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 19.2% | 0.2% | 82.9% | 0.31 |
| file-hash | 100.0% | 85.1% | 6.8% | 0.13 |
| line-range | 99.2% | 62.4% | 9.0% | 0.16 |
| line-search | 85.8% | 1.3% | 80.7% | 0.83 |
| line-search+moves | 85.5% | 1.0% | 83.4% | 0.84 |
| symbol-hash | 99.6% | 24.7% | 20.0% | 0.33 |
| symbol-ast-hash | 99.4% | 25.9% | 19.2% | 0.32 |
| cogni-no-moves | 100.0% | 1.7% | 78.2% | 0.88 |
| cogni-no-deps | 98.7% | 1.1% | 84.6% | 0.91 |
| cogni-no-guards | 96.4% | 0.9% | 87.4% | 0.92 |
| cogni | 100.0% | 1.4% | 81.4% | 0.90 |

### padded citations (9102 checks, 530 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 19.2% | 0.2% | 82.9% | 0.31 |
| file-hash | 100.0% | 85.1% | 6.8% | 0.13 |
| line-range | 99.4% | 63.7% | 8.8% | 0.16 |
| line-search | 97.7% | 9.8% | 38.1% | 0.55 |
| line-search+moves | 97.7% | 9.7% | 38.4% | 0.55 |
| symbol-hash | 99.8% | 62.9% | 8.9% | 0.16 |
| symbol-ast-hash | 99.6% | 60.3% | 9.3% | 0.17 |
| cogni-no-moves | 100.0% | 6.2% | 49.8% | 0.66 |
| cogni-no-deps | 99.1% | 5.5% | 52.9% | 0.69 |
| cogni-no-guards | 99.6% | 5.5% | 52.7% | 0.69 |
| cogni | 100.0% | 6.0% | 50.9% | 0.67 |

### whole-symbol citations (9102 checks, 530 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 19.2% | 0.2% | 82.9% | 0.31 |
| file-hash | 100.0% | 85.1% | 6.8% | 0.13 |
| line-range | 99.6% | 66.4% | 8.5% | 0.16 |
| line-search | 99.1% | 19.6% | 23.8% | 0.38 |
| line-search+moves | 99.1% | 19.5% | 23.9% | 0.39 |
| symbol-hash | 99.6% | 25.7% | 19.3% | 0.32 |
| symbol-ast-hash | 99.4% | 26.3% | 19.0% | 0.32 |
| cogni-no-moves | 100.0% | 13.6% | 31.3% | 0.48 |
| cogni-no-deps | 99.1% | 12.4% | 33.1% | 0.50 |
| cogni-no-guards | 100.0% | 13.0% | 32.2% | 0.49 |
| cogni | 100.0% | 13.3% | 31.7% | 0.48 |
