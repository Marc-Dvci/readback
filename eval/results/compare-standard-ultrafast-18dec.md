# Same case set, same budget: standard and ultrafast (18 Dec, before the delta and axis solvers; runs in git history at 122df6f)

| | standard | ultrafast |
|---|---|---|
| Model | `accounts/fireworks/models/deepseek-v4p1-flash-1017` | `accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast` |
| Budget per file | 180 s | 180 s |
| Files verified | **3 of 9** | **5 of 9** |
| Controls ending in cannot verify | 3 of 3 | 3 of 3 |
| Hidden values reproduced | 1,467,720 of 1,507,799 | 1,323,913 of 1,547,799 |
| Model turns, all files | 332 | 708 |
| Median output speed | 245 tokens/s | 1324 tokens/s |

| File | standard | ultrafast |
|---|---|---|
| `chemstation-dad-2006` | not verified (55 turns) | not verified (144 turns) |
| `chemstation-adc-2018` | not verified (60 turns) | not verified (150 turns) |
| `chemstation-fid-2019` | not verified (51 turns) | not verified (150 turns) |
| `abf1-4ch` | verified in 104 s | verified in 68 s |
| `abf2-ramp` | not verified (61 turns) | not verified (133 turns) |
| `mitbih-212` | verified in 19 s | verified in 8 s |
| `spc-ftir` | not verified (59 turns) | verified in 40 s |
| `spc-raman` | not verified (14 turns) | verified in 43 s |
| `dbase-countries` | verified in 8 s | verified in 3 s |

Files verified within each budget (seconds: standard, ultrafast):

0 s: 0/0 · 30 s: 2/2 · 60 s: 2/4 · 90 s: 2/5 · 120 s: 3/5 · 150 s: 3/5 · 180 s: 3/5
