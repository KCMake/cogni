aiohttp: 13413 rows in 44s
pydantic: 13245 rows in 66s
scrapy: 13200 rows in 30s
celery: 13689 rows in 58s
black: 12057 rows in 55s

### exact citations (21868 checks, 608 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 18.6% | 0.1% | 90.4% | 0.31 |
| file-hash | 100.0% | 59.7% | 4.6% | 0.09 |
| line-range | 99.7% | 44.8% | 6.0% | 0.11 |
| line-search | 78.5% | 4.4% | 33.6% | 0.47 |
| line-search+moves | 77.5% | 4.4% | 33.5% | 0.47 |
| symbol-hash | 100.0% | 22.9% | 11.1% | 0.20 |
| symbol-ast-hash | 100.0% | 17.5% | 14.1% | 0.25 |
| cogni-no-moves | 100.0% | 2.2% | 56.9% | 0.73 |
| cogni-no-deps | 99.2% | 1.7% | 62.8% | 0.77 |
| cogni-no-guards | 92.8% | 1.1% | 69.8% | 0.80 |
| cogni | 99.5% | 1.7% | 62.4% | 0.77 |

### padded citations (21868 checks, 608 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 18.6% | 0.1% | 90.4% | 0.31 |
| file-hash | 100.0% | 59.7% | 4.6% | 0.09 |
| line-range | 100.0% | 45.7% | 5.9% | 0.11 |
| line-search | 94.4% | 12.4% | 17.9% | 0.30 |
| line-search+moves | 94.4% | 12.4% | 17.9% | 0.30 |
| symbol-hash | 100.0% | 42.2% | 6.3% | 0.12 |
| symbol-ast-hash | 100.0% | 36.9% | 7.2% | 0.13 |
| cogni-no-moves | 100.0% | 6.3% | 31.1% | 0.47 |
| cogni-no-deps | 99.5% | 5.9% | 32.5% | 0.49 |
| cogni-no-guards | 99.3% | 5.6% | 33.5% | 0.50 |
| cogni | 99.5% | 6.0% | 32.1% | 0.49 |

### whole-symbol citations (21868 checks, 608 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 18.6% | 0.1% | 90.4% | 0.31 |
| file-hash | 100.0% | 59.7% | 4.6% | 0.09 |
| line-range | 100.0% | 47.8% | 5.6% | 0.11 |
| line-search | 98.7% | 23.5% | 10.7% | 0.19 |
| line-search+moves | 98.7% | 23.4% | 10.8% | 0.19 |
| symbol-hash | 100.0% | 26.9% | 9.6% | 0.18 |
| symbol-ast-hash | 100.0% | 21.4% | 11.8% | 0.21 |
| cogni-no-moves | 100.0% | 16.3% | 14.9% | 0.26 |
| cogni-no-deps | 99.5% | 15.9% | 15.2% | 0.26 |
| cogni-no-guards | 99.3% | 15.8% | 15.3% | 0.26 |
| cogni | 99.5% | 16.0% | 15.1% | 0.26 |

### indirect-default claims only (468 checks, 7 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 0.0% | 0.0% | n/a | 0.00 |
| file-hash | 100.0% | 62.0% | 2.4% | 0.05 |
| line-range | 100.0% | 52.1% | 2.8% | 0.06 |
| line-search | 100.0% | 0.9% | 63.6% | 0.78 |
| line-search+moves | 100.0% | 0.9% | 63.6% | 0.78 |
| symbol-hash | 100.0% | 14.8% | 9.3% | 0.17 |
| symbol-ast-hash | 100.0% | 10.2% | 13.0% | 0.23 |
| cogni-no-moves | 100.0% | 0.7% | 70.0% | 0.82 |
| cogni-no-deps | 71.4% | 0.4% | 71.4% | 0.71 |
| cogni-no-guards | 100.0% | 0.4% | 77.8% | 0.88 |
| cogni | 100.0% | 0.4% | 77.8% | 0.88 |

### raises-when claims only (2675 checks, 115 outdated)

| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |
|---|---|---|---|---|
| never-check | 0.0% | 0.0% | n/a | 0.00 |
| file-deleted | 10.4% | 0.0% | 100.0% | 0.19 |
| file-hash | 100.0% | 62.4% | 6.7% | 0.13 |
| line-range | 99.1% | 49.4% | 8.3% | 0.15 |
| line-search | 54.8% | 3.4% | 42.0% | 0.48 |
| line-search+moves | 53.0% | 3.4% | 41.2% | 0.46 |
| symbol-hash | 100.0% | 21.2% | 17.5% | 0.30 |
| symbol-ast-hash | 100.0% | 16.6% | 21.3% | 0.35 |
| cogni-no-moves | 100.0% | 4.5% | 50.0% | 0.67 |
| cogni-no-deps | 100.0% | 3.8% | 54.2% | 0.70 |
| cogni-no-guards | 64.3% | 2.2% | 56.9% | 0.60 |
| cogni | 100.0% | 3.9% | 53.7% | 0.70 |
