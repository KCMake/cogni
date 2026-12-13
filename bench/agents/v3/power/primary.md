Simulated with 2000 datasets per cell (seed 20261213); Monte Carlo standard error of a power estimate is at most 0.016. Plain accuracy on true-target questions 90%, oracle accuracy on stale-target questions 95%, shared question difficulty 0.25; share of the within-session correlation that is run-level (not shared across arms) 1.0.

**H1 power** (decision rule: McNemar and session sign-flip both below 0.025). Rows: plain wrong rate -> cogni wrong rate on stale-target questions.

Within-session correlation rho = 0.0

| Plain wrong -> cogni wrong | 16 sessions | 24 sessions | 36 sessions | 48 sessions |
|---|---|---|---|---|
| 30% -> 10% | 41% | 72% | 93% | 98% |
| 30% -> 15% | 18% | 36% | 63% | 79% |
| 30% -> 25% | 2% | 3% | 5% | 7% |
| 50% -> 10% | 98% | 100% | 100% | 100% |
| 50% -> 15% | 89% | 99% | 100% | 100% |
| 50% -> 25% | 50% | 78% | 94% | 99% |
| 70% -> 10% | 100% | 100% | 100% | 100% |
| 70% -> 15% | 100% | 100% | 100% | 100% |
| 70% -> 25% | 98% | 100% | 100% | 100% |

Within-session correlation rho = 0.2

| Plain wrong -> cogni wrong | 16 sessions | 24 sessions | 36 sessions | 48 sessions |
|---|---|---|---|---|
| 30% -> 10% | 37% | 64% | 86% | 96% |
| 30% -> 15% | 17% | 32% | 52% | 69% |
| 30% -> 25% | 2% | 4% | 5% | 7% |
| 50% -> 10% | 93% | 100% | 100% | 100% |
| 50% -> 15% | 81% | 97% | 100% | 100% |
| 50% -> 25% | 41% | 67% | 87% | 96% |
| 70% -> 10% | 100% | 100% | 100% | 100% |
| 70% -> 15% | 100% | 100% | 100% | 100% |
| 70% -> 25% | 94% | 100% | 100% | 100% |

Within-session correlation rho = 0.4

| Plain wrong -> cogni wrong | 16 sessions | 24 sessions | 36 sessions | 48 sessions |
|---|---|---|---|---|
| 30% -> 10% | 30% | 54% | 78% | 90% |
| 30% -> 15% | 14% | 27% | 43% | 60% |
| 30% -> 25% | 2% | 3% | 5% | 6% |
| 50% -> 10% | 87% | 99% | 100% | 100% |
| 50% -> 15% | 72% | 92% | 99% | 100% |
| 50% -> 25% | 35% | 56% | 80% | 92% |
| 70% -> 10% | 100% | 100% | 100% | 100% |
| 70% -> 15% | 98% | 100% | 100% | 100% |
| 70% -> 25% | 88% | 99% | 100% | 100% |

**Minimum detectable lift in stale-target accuracy at 80% power** (cogni accuracy minus plain accuracy, linear interpolation on a 5-point grid; '>60' means not reached by a 60-point lift):

| Plain wrong rate | rho | 16 sessions | 24 sessions | 36 sessions | 48 sessions |
|---|---|---|---|---|---|
| 30% | 0.0 | >60 | 22 pts | 18 pts | 15 pts |
| 30% | 0.2 | >60 | 23 pts | 19 pts | 17 pts |
| 30% | 0.4 | >60 | 24 pts | 20 pts | 18 pts |
| 50% | 0.0 | 33 pts | 26 pts | 21 pts | 18 pts |
| 50% | 0.2 | 35 pts | 28 pts | 23 pts | 20 pts |
| 50% | 0.4 | 38 pts | 31 pts | 25 pts | 22 pts |
| 70% | 0.0 | 34 pts | 27 pts | 21 pts | 18 pts |
| 70% | 0.2 | 38 pts | 29 pts | 24 pts | 20 pts |
| 70% | 0.4 | 41 pts | 33 pts | 26 pts | 22 pts |

**H2 (non-inferiority, 10-point margin) power**: probability of claiming non-inferiority when cogni's true-target accuracy is 0, 5 or 10 points below plain. At 10 points this is the false-claim rate and should be at most 2.5%.

| rho | Drop | 16 sessions | 24 sessions | 36 sessions | 48 sessions |
|---|---|---|---|---|---|
| 0.0 | 0 pts | 31% (44%) | 47% (61%) | 68% (74%) | 82% (86%) |
| 0.0 | 5 pts | 10% (17%) | 12% (22%) | 19% (24%) | 24% (31%) |
| 0.0 | 10 pts | 2% (5%) | 2% (4%) | 3% (4%) | 2% (3%) |
| 0.2 | 0 pts | 30% (41%) | 46% (58%) | 62% (65%) | 75% (79%) |
| 0.2 | 5 pts | 10% (15%) | 14% (21%) | 17% (20%) | 24% (28%) |
| 0.2 | 10 pts | 2% (5%) | 3% (5%) | 3% (4%) | 3% (4%) |
| 0.4 | 0 pts | 29% (38%) | 40% (49%) | 56% (59%) | 71% (73%) |
| 0.4 | 5 pts | 10% (15%) | 13% (19%) | 17% (19%) | 21% (25%) |
| 0.4 | 10 pts | 3% (4%) | 3% (5%) | 2% (3%) | 2% (3%) |

**H3 (positive control) power**: oracle at 95% versus plain.

| Plain wrong rate | rho | 16 sessions | 24 sessions | 36 sessions | 48 sessions |
|---|---|---|---|---|---|
| 30% | 0.0 | 70% | 80% | 86% | 90% |
| 30% | 0.2 | 65% | 77% | 83% | 88% |
| 30% | 0.4 | 55% | 74% | 80% | 84% |
| 50% | 0.0 | 100% | 100% | 100% | 100% |
| 50% | 0.2 | 99% | 100% | 100% | 100% |
| 50% | 0.4 | 97% | 100% | 100% | 100% |
| 70% | 0.0 | 100% | 100% | 100% | 100% |
| 70% | 0.2 | 100% | 100% | 100% | 100% |
| 70% | 0.4 | 100% | 100% | 100% | 100% |

**H4 power**: cogni (true-target accuracy as plain's) versus filehash whose true-target accuracy is 0, 5, 10 or 20 points lower. The 0-point row is the false-claim rate.

| rho | filehash lower by | 16 sessions | 24 sessions | 36 sessions | 48 sessions |
|---|---|---|---|---|---|
| 0.0 | 0 pts | 0% | 0% | 0% | 0% |
| 0.0 | 5 pts | 2% | 4% | 7% | 12% |
| 0.0 | 10 pts | 9% | 18% | 35% | 50% |
| 0.0 | 20 pts | 41% | 73% | 92% | 99% |
| 0.2 | 0 pts | 0% | 0% | 1% | 1% |
| 0.2 | 5 pts | 2% | 4% | 8% | 12% |
| 0.2 | 10 pts | 7% | 17% | 30% | 45% |
| 0.2 | 20 pts | 38% | 63% | 86% | 96% |
| 0.4 | 0 pts | 0% | 0% | 1% | 1% |
| 0.4 | 5 pts | 1% | 4% | 6% | 10% |
| 0.4 | 10 pts | 6% | 15% | 26% | 37% |
| 0.4 | 20 pts | 28% | 54% | 79% | 91% |

**Joint power** (H1 and H2 and H3 all met, the pre-registered success criterion), rho = 0.2, cogni true-target accuracy equal to plain's (0 points lost) or 5 points lower:

| Plain wrong -> cogni wrong | Drop | 16 sessions | 24 sessions | 36 sessions | 48 sessions |
|---|---|---|---|---|---|
| 30% -> 10% | 0 pts | 13% | 30% | 49% | 66% |
| 30% -> 10% | 5 pts | 5% | 9% | 15% | 22% |
| 30% -> 15% | 0 pts | 7% | 18% | 34% | 52% |
| 30% -> 15% | 5 pts | 3% | 6% | 11% | 19% |
| 30% -> 25% | 0 pts | 1% | 2% | 4% | 6% |
| 30% -> 25% | 5 pts | 0% | 1% | 2% | 3% |
| 50% -> 10% | 0 pts | 29% | 46% | 62% | 75% |
| 50% -> 10% | 5 pts | 9% | 14% | 17% | 24% |
| 50% -> 15% | 0 pts | 27% | 46% | 62% | 75% |
| 50% -> 15% | 5 pts | 9% | 14% | 17% | 24% |
| 50% -> 25% | 0 pts | 16% | 35% | 56% | 73% |
| 50% -> 25% | 5 pts | 6% | 12% | 16% | 24% |
| 70% -> 10% | 0 pts | 30% | 46% | 62% | 75% |
| 70% -> 10% | 5 pts | 10% | 14% | 17% | 24% |
| 70% -> 15% | 0 pts | 30% | 46% | 62% | 75% |
| 70% -> 15% | 5 pts | 10% | 14% | 17% | 24% |
| 70% -> 25% | 0 pts | 30% | 46% | 62% | 75% |
| 70% -> 25% | 5 pts | 10% | 14% | 17% | 24% |

**Calibration of the decision rule under no effect** (cogni equal to plain on stale-target questions; share of simulated studies that claim H1): rule = the pre-registered one, McNemar only = question-level test alone.

| Plain wrong rate | rho | 16 sessions: rule / McNemar | 24 sessions: rule / McNemar | 36 sessions: rule / McNemar | 48 sessions: rule / McNemar |
|---|---|---|---|---|---|
| 30% | 0.0 | 0.5% / 0.8% | 0.5% / 0.8% | 0.7% / 0.9% | 0.9% / 1.1% |
| 30% | 0.2 | 0.6% / 1.8% | 0.9% / 1.7% | 0.9% / 1.6% | 0.8% / 1.7% |
| 30% | 0.4 | 0.5% / 2.7% | 1.0% / 2.6% | 0.5% / 2.6% | 0.9% / 3.2% |
| 50% | 0.0 | 0.4% / 0.7% | 0.7% / 0.9% | 0.5% / 1.0% | 0.9% / 1.1% |
| 50% | 0.2 | 0.4% / 1.2% | 0.9% / 1.8% | 0.9% / 1.9% | 0.9% / 1.7% |
| 50% | 0.4 | 0.5% / 2.5% | 0.4% / 2.6% | 0.8% / 3.3% | 0.9% / 4.0% |
| 70% | 0.0 | 0.4% / 0.5% | 0.5% / 0.8% | 0.8% / 1.2% | 0.8% / 1.1% |
| 70% | 0.2 | 0.7% / 1.7% | 0.7% / 1.3% | 0.8% / 1.8% | 0.9% / 1.8% |
| 70% | 0.4 | 0.6% / 2.6% | 0.6% / 2.4% | 0.9% / 2.9% | 0.9% / 3.0% |
