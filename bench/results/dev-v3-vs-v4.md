# Development projects: version 3 (8b26299) against version 4

Default settings of bench/stalebench.py and bench/stalebench_ts.py (8 starting commits, horizons 25, 100 and 400, up to 25 claims per kind, seed 0). Only the Cogni detector is compared here; per kind, caught is the share of outdated memories flagged, fa the share of still-true memories flagged, flagged the number of memories flagged outdated. The headline Cogni detector gave the same verdict in both versions on every row. (One ablation control, `cogni-no-guards`, differs on 4 TypeScript rows, where a `const` became `let` and the control has no guard check to say so anyway; all four are rows the full detector flagged in both versions. No Python row differs for any detector.)

## Python: click, requests, jinja

```
== exact
kind             checks stale | v3 caught  fa   flagged | v4 caught  fa   flagged
base               1475   146 | 100.00%   0.75%   156 | 100.00%   0.75%   156
calls              1475   158 | 100.00%   4.40%   216 | 100.00%   4.40%   216
constant           1475   242 | 100.00%   0.49%   248 | 100.00%   0.49%   248
default            1475    88 | 100.00%   0.87%   100 | 100.00%   0.87%   100
indirect-default    525     4 | 100.00%   0.96%     9 | 100.00%   0.96%     9
method             1475    87 | 100.00%   0.43%    93 | 100.00%   0.43%    93
param              1475   114 | 100.00%   1.32%   132 | 100.00%   1.32%   132
raises             1475   138 | 100.00%  13.01%   312 | 100.00%  13.01%   312
raises-when        1475   172 | 100.00%   7.52%   270 | 100.00%   7.52%   270
ALL               12325  1149 | 100.00%   3.46%  1536 | 100.00%   3.46%  1536
== padded
kind             checks stale | v3 caught  fa   flagged | v4 caught  fa   flagged
base               1475   146 | 100.00%   6.09%   227 | 100.00%   6.09%   227
calls              1475   158 | 100.00%  12.30%   320 | 100.00%  12.30%   320
constant           1475   242 | 100.00%  10.38%   370 | 100.00%  10.38%   370
default            1475    88 | 100.00%   8.94%   212 | 100.00%   8.94%   212
indirect-default    525     4 | 100.00%   1.73%    13 | 100.00%   1.73%    13
method             1475    87 | 100.00%   9.73%   222 | 100.00%   9.73%   222
param              1475   114 | 100.00%   9.70%   246 | 100.00%   9.70%   246
raises             1475   138 | 100.00%  18.62%   387 | 100.00%  18.62%   387
raises-when        1475   172 | 100.00%  15.73%   377 | 100.00%  15.73%   377
ALL               12325  1149 | 100.00%  10.96%  2374 | 100.00%  10.96%  2374
== whole-symbol
kind             checks stale | v3 caught  fa   flagged | v4 caught  fa   flagged
base               1475   146 | 100.00%  18.74%   395 | 100.00%  18.74%   395
calls              1475   158 | 100.00%  20.27%   425 | 100.00%  20.27%   425
constant           1475   242 | 100.00%  12.00%   390 | 100.00%  12.00%   390
default            1475    88 | 100.00%  23.29%   411 | 100.00%  23.29%   411
indirect-default    525     4 | 100.00%  39.54%   210 | 100.00%  39.54%   210
method             1475    87 | 100.00%  47.91%   752 | 100.00%  47.91%   752
param              1475   114 | 100.00%  16.16%   334 | 100.00%  16.16%   334
raises             1475   138 | 100.00%  29.84%   537 | 100.00%  29.84%   537
raises-when        1475   172 | 100.00%  30.62%   571 | 100.00%  30.62%   571
ALL               12325  1149 | 100.00%  25.73%  4025 | 100.00%  25.73%  4025
== rows whose cogni verdict differs
0 rows differ
```

## TypeScript: hono, zod, trpc

```
== exact
kind             checks stale | v3 caught  fa   flagged | v4 caught  fa   flagged
base               1525   120 |  99.17%   0.00%   119 |  99.17%   0.00%   119
calls              1525    89 |  98.88%   7.03%   189 |  98.88%   7.03%   189
constant           1525   123 |  98.37%   0.00%   121 |  98.37%   0.00%   121
default            1010    33 | 100.00%   2.25%    55 | 100.00%   2.25%    55
field              1525   118 | 100.00%   0.78%   129 | 100.00%   0.78%   129
indirect-default     12     3 | 100.00%   0.00%     3 | 100.00%   0.00%     3
method             1525    61 |  95.08%   2.87%   100 |  95.08%   2.87%   100
param              1525    48 | 100.00%   1.35%    68 | 100.00%   1.35%    68
raises             1489    81 | 100.00%   5.18%   154 | 100.00%   5.18%   154
raises-when        1453   157 | 100.00%   3.01%   196 | 100.00%   3.01%   196
ALL               13114   833 |  99.16%   2.51%  1134 |  99.16%   2.51%  1134
== padded
kind             checks stale | v3 caught  fa   flagged | v4 caught  fa   flagged
base               1525   120 |  99.17%   3.20%   164 |  99.17%   3.20%   164
calls              1525    89 |  98.88%  10.24%   235 |  98.88%  10.24%   235
constant           1525   123 |  98.37%   2.50%   156 |  98.37%   2.50%   156
default            1010    33 | 100.00%   5.42%    86 | 100.00%   5.42%    86
field              1525   118 | 100.00%   3.06%   161 | 100.00%   3.06%   161
indirect-default     12     3 | 100.00%   0.00%     3 | 100.00%   0.00%     3
method             1525    61 |  96.72%   7.17%   164 |  96.72%   7.17%   164
param              1525    48 | 100.00%   8.46%   173 | 100.00%   8.46%   173
raises             1489    81 |  98.77%   9.87%   219 |  98.77%   9.87%   219
raises-when        1453   157 | 100.00%   7.33%   252 | 100.00%   7.33%   252
ALL               13114   833 |  99.16%   6.41%  1613 |  99.16%   6.41%  1613
== whole-symbol
kind             checks stale | v3 caught  fa   flagged | v4 caught  fa   flagged
base               1525   120 |  99.17%   3.13%   163 |  99.17%   3.13%   163
calls              1525    89 |  98.88%  16.43%   324 |  98.88%  16.43%   324
constant           1525   123 |  99.19%   9.42%   254 |  99.19%   9.42%   254
default            1010    33 |  96.97%  13.31%   162 |  96.97%  13.31%   162
field              1525   118 | 100.00%   3.70%   170 | 100.00%   3.70%   170
indirect-default     12     3 | 100.00%   0.00%     3 | 100.00%   0.00%     3
method             1525    61 |  98.36%  25.68%   436 |  98.36%  25.68%   436
param              1525    48 | 100.00%  11.65%   220 | 100.00%  11.65%   220
raises             1489    81 |  98.77%  24.01%   418 |  98.77%  24.01%   418
raises-when        1453   157 |  99.36%  24.85%   478 |  99.36%  24.85%   478
ALL               13114   833 |  99.16%  14.67%  2628 |  99.16%  14.67%  2628
== rows whose cogni verdict differs
0 rows differ
```
