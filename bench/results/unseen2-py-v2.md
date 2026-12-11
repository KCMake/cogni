pytest: 13242 rows in 107s
sphinx: 13332 rows in 198s
fastapi: 13200 rows in 57s
django-rest-framework: 12600 rows in 36s
Pillow: 13326 rows in 82s

### exact citations (21900 checks, 558 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 26.0% | 2.4% | 22.4% | 0.24 |
| file-hash | 100.0% | 56.4% | 4.4% | 0.08 |
| line-range | 99.6% | 42.6% | 5.8% | 0.11 |
| line-search | 83.3% | 5.4% | 28.6% | 0.43 |
| line-search+moves | 79.2% | 3.8% | 35.3% | 0.49 |
| symbol-hash | 100.0% | 21.1% | 11.0% | 0.20 |
| symbol-ast-hash | 100.0% | 16.4% | 13.8% | 0.24 |
| cogni-no-moves | 100.0% | 3.8% | 40.5% | 0.58 |
| cogni-no-deps | 96.4% | 1.6% | 60.9% | 0.75 |
| cogni-no-guards | 91.8% | 1.3% | 64.6% | 0.76 |
| cogni | 96.4% | 1.6% | 60.8% | 0.75 |

### padded citations (21900 checks, 558 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 26.0% | 2.4% | 22.4% | 0.24 |
| file-hash | 100.0% | 56.4% | 4.4% | 0.08 |
| line-range | 100.0% | 43.4% | 5.7% | 0.11 |
| line-search | 97.5% | 11.6% | 18.0% | 0.30 |
| line-search+moves | 92.1% | 10.5% | 18.7% | 0.31 |
| symbol-hash | 100.0% | 38.9% | 6.3% | 0.12 |
| symbol-ast-hash | 100.0% | 35.0% | 6.9% | 0.13 |
| cogni-no-moves | 100.0% | 7.6% | 25.5% | 0.41 |
| cogni-no-deps | 94.8% | 5.6% | 30.5% | 0.46 |
| cogni-no-guards | 94.6% | 5.3% | 31.7% | 0.48 |
| cogni | 94.8% | 5.7% | 30.3% | 0.46 |

### whole-symbol citations (21900 checks, 558 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 26.0% | 2.4% | 22.4% | 0.24 |
| file-hash | 100.0% | 56.4% | 4.4% | 0.08 |
| line-range | 100.0% | 45.5% | 5.4% | 0.10 |
| line-search | 97.5% | 22.7% | 10.1% | 0.18 |
| line-search+moves | 93.0% | 22.0% | 10.0% | 0.18 |
| symbol-hash | 100.0% | 24.7% | 9.6% | 0.18 |
| symbol-ast-hash | 100.0% | 20.0% | 11.5% | 0.21 |
| cogni-no-moves | 100.0% | 16.9% | 13.4% | 0.24 |
| cogni-no-deps | 95.0% | 15.1% | 14.1% | 0.25 |
| cogni-no-guards | 95.0% | 14.9% | 14.3% | 0.25 |
| cogni | 95.0% | 15.2% | 14.0% | 0.24 |

### indirect-default claims only (100 checks, 7 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 0.0% | 0.0% | n/a | 0.00 |
| file-hash | 100.0% | 36.6% | 17.1% | 0.29 |
| line-range | 100.0% | 25.8% | 22.6% | 0.37 |
| line-search | 100.0% | 4.3% | 63.6% | 0.78 |
| line-search+moves | 100.0% | 4.3% | 63.6% | 0.78 |
| symbol-hash | 100.0% | 5.4% | 58.3% | 0.74 |
| symbol-ast-hash | 100.0% | 1.1% | 87.5% | 0.93 |
| cogni-no-moves | 100.0% | 0.0% | 100.0% | 1.00 |
| cogni-no-deps | 100.0% | 0.0% | 100.0% | 1.00 |
| cogni-no-guards | 100.0% | 0.0% | 100.0% | 1.00 |
| cogni | 100.0% | 0.0% | 100.0% | 1.00 |

### raises-when claims only (2725 checks, 94 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 28.7% | 3.2% | 24.3% | 0.26 |
| file-hash | 100.0% | 55.7% | 6.0% | 0.11 |
| line-range | 100.0% | 42.3% | 7.8% | 0.14 |
| line-search | 69.1% | 6.4% | 27.9% | 0.40 |
| line-search+moves | 64.9% | 4.7% | 33.0% | 0.44 |
| symbol-hash | 100.0% | 21.1% | 14.5% | 0.25 |
| symbol-ast-hash | 100.0% | 16.8% | 17.5% | 0.30 |
| cogni-no-moves | 100.0% | 6.7% | 34.8% | 0.52 |
| cogni-no-deps | 95.7% | 4.0% | 45.9% | 0.62 |
| cogni-no-guards | 69.1% | 3.8% | 39.2% | 0.50 |
| cogni | 95.7% | 4.1% | 45.7% | 0.62 |
