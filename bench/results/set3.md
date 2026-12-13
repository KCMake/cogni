# Set 3: results (detector v4 and v3, pre-registered in PREREGISTRATION-v4-set3.md)

Styles found in the rows: exact, padded, whole-symbol.


## Python, pooled

| width | version | checks | outdated | caught [95%] | false alarms [95%] | precision |
|---|---|---|---|---|---|---|
| exact | v4 | 21943 | 767 | 99.1% [97.9%, 99.9%] | 1.2% [0.9%, 1.5%] | 74.8% |
| exact | v3 | 21943 | 767 | 99.1% [97.9%, 99.9%] | 1.2% [0.9%, 1.5%] | 75.0% |
| padded | v4 | 21943 | 767 | 99.2% [98.2%, 99.9%] | 4.6% [3.6%, 5.5%] | 44.1% |
| padded | v3 | 21943 | 767 | 99.2% [98.2%, 99.9%] | 4.6% [3.6%, 5.5%] | 44.1% |
| whole-symbol | v4 | 21943 | 767 | 99.1% [97.9%, 99.9%] | 14.7% [12.1%, 17.3%] | 19.7% |
| whole-symbol | v3 | 21943 | 767 | 99.1% [97.9%, 99.9%] | 14.7% [12.1%, 17.3%] | 19.7% |

Baselines at exact width, Python (v4 run):

| detector | caught [95%] | false alarms [95%] |
|---|---|---|
| line-search | 82.0% [71.7%, 89.5%] | 2.6% [1.9%, 3.5%] |
| line-search+moves | 79.4% [69.4%, 86.5%] | 2.3% [1.7%, 3.1%] |
| symbol-hash | 99.6% [98.8%, 100.0%] | 17.5% [14.6%, 20.3%] |
| symbol-ast-hash | 99.6% [98.8%, 100.0%] | 14.5% [12.0%, 17.1%] |
| cogni | 99.1% [97.9%, 99.9%] | 1.2% [0.9%, 1.5%] |

Per claim kind at exact width, Python, v4 (exploratory):

| kind | checks | outdated | caught | false alarms |
|---|---|---|---|---|
| base | 2700 | 90 | 97.8% | 0.2% |
| calls | 2700 | 102 | 100.0% | 3.5% |
| constant | 2700 | 102 | 100.0% | 0.2% |
| default | 2700 | 86 | 97.7% | 0.7% |
| indirect-default | 343 | 11 | 100.0% | 0.0% |
| method | 2700 | 76 | 96.1% | 0.2% |
| param | 2700 | 90 | 100.0% | 0.7% |
| raises | 2700 | 86 | 100.0% | 2.7% |
| raises-when | 2700 | 124 | 100.0% | 1.7% |

v3 and v4 rows line up one to one: True.

Checks where v3 and v4 differ: 2 of 65829 (exact width: 2 of 21943, 0.0%).

| repo | width | kind | still true | v3 flags | v4 flags |
|---|---|---|---|---|---|
| poetry | exact | default | True | False | True |
| poetry | exact | default | True | False | True |

Per repository, exact width, Python, v4:

| repository | checks | outdated | caught | false alarms | text-search false alarms |
|---|---|---|---|---|---|
| dask | 4476 | 152 | 99.3% | 1.7% | 2.3% |
| litestar | 4359 | 188 | 100.0% | 1.2% | 3.1% |
| poetry | 4200 | 234 | 100.0% | 1.5% | 3.0% |
| prefect | 4493 | 28 | 89.3% | 0.3% | 0.9% |
| sqlalchemy | 4415 | 165 | 98.2% | 1.4% | 4.1% |

## TypeScript, pooled

| width | version | checks | outdated | caught [95%] | false alarms [95%] | precision |
|---|---|---|---|---|---|---|
| exact | v4 | 20447 | 1431 | 98.1% [96.4%, 99.4%] | 2.5% [1.8%, 3.4%] | 74.4% |
| exact | v3 | 20447 | 1431 | 98.1% [96.4%, 99.4%] | 2.5% [1.8%, 3.4%] | 74.4% |
| padded | v4 | 20447 | 1431 | 98.5% [97.1%, 99.5%] | 7.8% [5.8%, 10.1%] | 48.8% |
| padded | v3 | 20447 | 1431 | 98.5% [97.1%, 99.5%] | 7.8% [5.8%, 10.1%] | 48.8% |
| whole-symbol | v4 | 20447 | 1431 | 99.0% [98.0%, 99.7%] | 18.3% [15.2%, 21.8%] | 29.0% |
| whole-symbol | v3 | 20447 | 1431 | 99.0% [98.0%, 99.7%] | 18.3% [15.3%, 21.8%] | 29.0% |

Baselines at exact width, TypeScript (v4 run):

| detector | caught [95%] | false alarms [95%] |
|---|---|---|
| line-search | 91.1% [86.4%, 94.4%] | 9.0% [4.3%, 15.4%] |
| line-search+moves | 85.7% [81.4%, 89.1%] | 4.4% [2.9%, 6.1%] |
| symbol-hash | 99.9% [99.7%, 100.0%] | 27.3% [21.4%, 34.4%] |
| symbol-ast-hash | 99.8% [99.4%, 100.0%] | 21.8% [16.8%, 27.9%] |
| cogni | 98.1% [96.4%, 99.4%] | 2.5% [1.8%, 3.4%] |

Per claim kind at exact width, TypeScript, v4 (exploratory):

| kind | checks | outdated | caught | false alarms |
|---|---|---|---|---|
| base | 1974 | 131 | 100.0% | 0.1% |
| calls | 2625 | 181 | 98.9% | 7.9% |
| constant | 2523 | 136 | 93.4% | 4.0% |
| default | 2457 | 136 | 97.1% | 1.0% |
| field | 2625 | 208 | 98.1% | 0.3% |
| indirect-default | 23 | 2 | 100.0% | 0.0% |
| method | 2043 | 105 | 95.2% | 1.4% |
| param | 2625 | 162 | 98.8% | 1.1% |
| raises | 1860 | 176 | 99.4% | 4.0% |
| raises-when | 1692 | 194 | 100.0% | 2.7% |

v3 and v4 rows line up one to one: True.

Checks where v3 and v4 differ: 3 of 61341 (exact width: 0 of 20447, 0.0%).

| repo | width | kind | still true | v3 flags | v4 flags |
|---|---|---|---|---|---|
| apollo-client | whole-symbol | default | True | True | False |
| mikro-orm | padded | param | True | False | True |
| mikro-orm | whole-symbol | param | True | False | True |

Per repository, exact width, TypeScript, v4:

| repository | checks | outdated | caught | false alarms | text-search false alarms |
|---|---|---|---|---|---|
| apollo-client | 4576 | 500 | 99.6% | 1.3% | 13.0% |
| mikro-orm | 4950 | 167 | 100.0% | 1.5% | 3.6% |
| react-hook-form | 2619 | 217 | 100.0% | 3.8% | 6.8% |
| react-router | 3336 | 405 | 94.8% | 3.7% | 25.2% |
| typescript-eslint | 4966 | 142 | 97.2% | 3.3% | 2.1% |

## Hypotheses (point estimates, exact width)

- H1 Python caught >= 95%: **supported**. 99.1%
- H2 Python false alarms <= 3.0%: **supported**. 1.2%
- H3 TypeScript caught >= 96%: **supported**. 98.1%
- H4 TypeScript false alarms <= 4.0%: **supported**. 2.5%
- H5 Python: more caught and fewer false alarms than line-search: **supported**. caught 99.1% vs 82.0%; false alarms 1.2% vs 2.6%
- H6 Python: v4 not worse than v3: **supported**. caught 99.1% vs 99.1%; false alarms 1.2% vs 1.2%
- H7 Python: few verdicts move (<= 1.0% of checks, rates within 0.3 points): **supported**. 2 of 21943 checks differ (0.0%)
- H5 TypeScript: more caught and fewer false alarms than line-search: **supported**. caught 98.1% vs 91.1%; false alarms 2.5% vs 9.0%
- H6 TypeScript: v4 not worse than v3: **supported**. caught 98.1% vs 98.1%; false alarms 2.5% vs 2.5%
- H7 TypeScript: few verdicts move (<= 1.0% of checks, rates within 0.3 points): **supported**. 0 of 20447 checks differ (0.0%)
