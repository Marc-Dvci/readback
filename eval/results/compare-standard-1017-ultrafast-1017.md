# Same case set, same budget: standard-1017 and ultrafast-1017

| | standard-1017 | ultrafast-1017 |
|---|---|---|
| Model | `accounts/fireworks/models/deepseek-v4p1-flash-1017` | `accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast` |
| Budget per file | 180 s | 180 s |
| Files verified | **6 of 9** | **6 of 9** |
| Controls ending in cannot verify | 3 of 3 | 2 of 3 |
| Hidden values reproduced | 1,352,753 of 1,547,799 | 1,516,303 of 1,519,005 |
| Model turns, all files | 254 | 529 |
| Median output speed | 276 tokens/s | 1322 tokens/s |

| File | standard-1017 | ultrafast-1017 |
|---|---|---|
| `chemstation-dad-2006` | not verified (61 turns) | not verified (150 turns) |
| `chemstation-adc-2018` | not verified (65 turns) | not verified (150 turns) |
| `chemstation-fid-2019` | not verified (43 turns) | not verified (150 turns) |
| `abf1-4ch` | verified in 156 s | verified in 14 s |
| `abf2-ramp` | verified in 74 s | verified in 38 s |
| `mitbih-212` | verified in 25 s | verified in 7 s |
| `spc-ftir` | verified in 68 s | verified in 16 s |
| `spc-raman` | verified in 36 s | verified in 12 s |
| `dbase-countries` | verified in 6 s | verified in 2 s |

Files verified within each budget (seconds: standard-1017, ultrafast-1017):

0 s: 0/0 · 30 s: 2/5 · 60 s: 3/6 · 90 s: 5/6 · 120 s: 5/6 · 150 s: 5/6 · 180 s: 6/6
