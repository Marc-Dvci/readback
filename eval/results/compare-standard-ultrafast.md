# Same case set, same budget: standard and ultrafast

| | standard | ultrafast |
|---|---|---|
| Model | `accounts/fireworks/models/deepseek-v4p1-flash-1017` | `accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast` |
| Budget per file | 180 s | 180 s |
| Files verified | **6 of 9** | **7 of 9** |
| Controls ending in cannot verify | 3 of 3 | 3 of 3 |
| Hidden values reproduced | 1,375,852 of 1,547,799 | 714,160 of 1,547,799 |
| Model turns, all files | 142 | 660 |
| Median output speed | 298 tokens/s | 1476 tokens/s |

| File | standard | ultrafast |
|---|---|---|
| `chemstation-dad-2006` | verified in 34 s | verified in 82 s |
| `chemstation-adc-2018` | not verified (42 turns) | verified in 159 s |
| `chemstation-fid-2019` | verified in 24 s | verified in 134 s |
| `abf1-4ch` | not verified (17 turns) | verified in 107 s |
| `abf2-ramp` | verified in 76 s | not verified (146 turns) |
| `mitbih-212` | verified in 19 s | verified in 40 s |
| `spc-ftir` | not verified (34 turns) | not verified (147 turns) |
| `spc-raman` | verified in 42 s | verified in 12 s |
| `dbase-countries` | verified in 8 s | verified in 2 s |

Files verified within each budget (seconds: standard, ultrafast):

0 s: 0/0 · 30 s: 3/2 · 60 s: 5/3 · 90 s: 6/4 · 120 s: 6/5 · 150 s: 6/6 · 180 s: 6/7
