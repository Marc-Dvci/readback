# The .ksy step, replayed on the verified readers of `readback`

Each replay gives the model the first message, its verified reader and the .ksy request, with up to 8 tries. A spec is kept when it compiles with the official Kaitai Struct compiler, parses the whole file and describes at least 90 % of the bytes the reader reads. Run: `python -m eval.ksy_replay --repeats 3`.

| Case | Specs kept | Tries per replay | Seconds per replay |
|---|---|---|---|
| `chemstation-dad-2006` | 3 of 3 | 1, 1, 1 | 1.6, 1.9, 1.6 |
| `chemstation-adc-2018` | 3 of 3 | 1, 2, 1 | 1.6, 2.6, 1.2 |
| `chemstation-fid-2019` | 3 of 3 | 2, 1, 1 | 2.6, 1.3, 1.5 |
| `abf1-4ch` | 3 of 3 | 1, 1, 1 | 1.5, 1.7, 1.6 |
| `abf2-ramp` | 3 of 3 | 2, 1, 2 | 5.2, 4.5, 3.2 |
| `mitbih-212` | 3 of 3 | 1, 1, 1 | 14.0, 14.4, 14.5 |
| `spc-ftir` | 3 of 3 | 3, 3, 4 | 5.1, 4.4, 5.5 |
| `spc-raman` | 3 of 3 | 1, 4, 1 | 3.8, 4.8, 1.2 |
| `dbase-countries` | 2 of 3 | 8, 2, 3 | 11.6, 2.9, 5.1 |

Specs kept: 26 of 27. Median time per replay: 2.9 s.
