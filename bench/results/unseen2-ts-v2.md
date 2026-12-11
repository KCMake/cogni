vitest: 14982 rows in 65s
zustand: 4359 rows in 4s
table: 9618 rows in 38s
svelte: 471 rows in 1s
nuxt: 14865 rows in 36s

### exact citations (14765 checks, 1044 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 44.9% | 1.6% | 67.9% | 0.54 |
| file-hash | 100.0% | 51.3% | 12.9% | 0.23 |
| line-range | 96.9% | 34.1% | 17.8% | 0.30 |
| line-search | 89.5% | 4.5% | 60.3% | 0.72 |
| line-search+moves | 84.2% | 3.4% | 65.2% | 0.73 |
| symbol-hash | 100.0% | 20.9% | 26.7% | 0.42 |
| symbol-ast-hash | 100.0% | 16.3% | 31.9% | 0.48 |
| cogni-no-moves | 100.0% | 3.1% | 71.0% | 0.83 |
| cogni-no-deps | 99.6% | 1.5% | 83.5% | 0.91 |
| cogni-no-guards | 98.1% | 1.3% | 85.6% | 0.91 |
| cogni | 99.6% | 1.5% | 83.3% | 0.91 |

### padded citations (14765 checks, 1044 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 44.9% | 1.6% | 67.9% | 0.54 |
| file-hash | 100.0% | 51.3% | 12.9% | 0.23 |
| line-range | 98.4% | 35.7% | 17.3% | 0.29 |
| line-search | 96.0% | 12.4% | 37.1% | 0.53 |
| line-search+moves | 94.7% | 11.9% | 37.8% | 0.54 |
| symbol-hash | 100.0% | 38.7% | 16.4% | 0.28 |
| symbol-ast-hash | 99.9% | 33.6% | 18.4% | 0.31 |
| cogni-no-moves | 100.0% | 7.6% | 50.1% | 0.67 |
| cogni-no-deps | 99.8% | 6.4% | 54.4% | 0.70 |
| cogni-no-guards | 99.8% | 6.3% | 54.6% | 0.71 |
| cogni | 99.8% | 6.4% | 54.1% | 0.70 |

### whole-symbol citations (14765 checks, 1044 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 44.9% | 1.6% | 67.9% | 0.54 |
| file-hash | 100.0% | 51.3% | 12.9% | 0.23 |
| line-range | 99.8% | 38.1% | 16.6% | 0.29 |
| line-search | 99.2% | 20.5% | 26.9% | 0.42 |
| line-search+moves | 98.8% | 20.1% | 27.2% | 0.43 |
| symbol-hash | 100.0% | 22.3% | 25.5% | 0.41 |
| symbol-ast-hash | 100.0% | 17.8% | 30.0% | 0.46 |
| cogni-no-moves | 100.0% | 14.2% | 34.8% | 0.52 |
| cogni-no-deps | 99.7% | 13.2% | 36.5% | 0.53 |
| cogni-no-guards | 99.7% | 13.3% | 36.3% | 0.53 |
| cogni | 99.7% | 13.3% | 36.2% | 0.53 |

### indirect-default claims only (49 checks, 0 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | nan% | 0.0% | n/a | 0.00 |
| file-deleted | nan% | 0.0% | n/a | 0.00 |
| file-hash | nan% | 36.7% | 0.0% | 0.00 |
| line-range | nan% | 32.7% | 0.0% | 0.00 |
| line-search | nan% | 0.0% | n/a | 0.00 |
| line-search+moves | nan% | 0.0% | n/a | 0.00 |
| symbol-hash | nan% | 8.2% | 0.0% | 0.00 |
| symbol-ast-hash | nan% | 4.1% | 0.0% | 0.00 |
| cogni-no-moves | nan% | 0.0% | n/a | 0.00 |
| cogni-no-deps | nan% | 0.0% | n/a | 0.00 |
| cogni-no-guards | nan% | 0.0% | n/a | 0.00 |
| cogni | nan% | 0.0% | n/a | 0.00 |

### raises-when claims only (1290 checks, 92 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 22.8% | 0.8% | 67.7% | 0.34 |
| file-hash | 100.0% | 54.6% | 12.3% | 0.22 |
| line-range | 92.4% | 37.2% | 16.0% | 0.27 |
| line-search | 73.9% | 2.8% | 67.3% | 0.70 |
| line-search+moves | 64.1% | 2.2% | 69.4% | 0.67 |
| symbol-hash | 100.0% | 24.5% | 23.8% | 0.38 |
| symbol-ast-hash | 100.0% | 18.2% | 29.7% | 0.46 |
| cogni-no-moves | 100.0% | 2.4% | 76.0% | 0.86 |
| cogni-no-deps | 100.0% | 1.3% | 85.2% | 0.92 |
| cogni-no-guards | 83.7% | 1.3% | 83.7% | 0.84 |
| cogni | 100.0% | 1.3% | 85.2% | 0.92 |
