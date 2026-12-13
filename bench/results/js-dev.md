# JavaScript on the development projects (development numbers, not results)

expressjs/express and axios/axios, `bench/stalebench_js.py` (answer key `bench/js_truth.js`),
seed 0, 8 start points, jumps 25/100/400, 25 claims per kind, exact citations unless noted.
Both projects appear in no earlier set and no pre-registration. The detector was tuned on them,
so these say nothing about unseen JavaScript.

"Before" is the same replay with the code of the commit before JavaScript was parsed (`.js`
matched as text with the line before it); "after" is level 6.

| Seed | Width | Before: caught / false alarms | After: caught / false alarms |
|---|---|---|---|
| 0 | exact | 386/415 (93.0%) / 277/3871 (7.2%) | 415/415 (100%) / 184/3871 (4.8%) |
| 0 | three extra lines | 97.3% / 18.5% | 100% / 11.4% |
| 0 | whole function | 100% / 34.7% | 100% / 25.5% |
| 1 | exact | 418/446 (93.7%) / 286/3840 (7.4%) | 446/446 (100%) / 179/3840 (4.7%) |
| 1 | three extra lines | 97.8% / 18.0% | 100% / 11.2% |
| 1 | whole function | 100% / 34.6% | 100% / 26.2% |

Seed 0, exact, by project (after): axios 114/114 caught, 74 of 2,871 true wrongly flagged
(2.6%); express 301/301 caught, 110 of 1,000 (11.0%). Express's replayed history is its
2010 to 2014 code, which was rewritten heavily. By claim kind (after): calls 11.1%, raises 7.2%,
raises-when 4.3%, param 2.8%, method 0.7%, constant 0.0%.
Heads: express 43fca52d28a4, axios 26fd9fd43a0c.

Full tables for seed 0: `js-dev.json` (scores) and `js-dev.rows.jsonl.gz` (rows).
