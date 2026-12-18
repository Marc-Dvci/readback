# The case set

Twelve files, each with what a user could still see of it. The agent gets the file and the `checks`; it never
sees the reference reader or its output. Scoring compares the agent's reader with the full reference output.

| Case | Format | File | Checks | Expected |
|---|---|---|---|---|
| `chemstation-dad-2006` | Agilent ChemStation `.ch`, 2006 | HPLC diode-array signal, 254 nm | method, date, wavelength, 3 cursor readouts | verified |
| `chemstation-adc-2018` | Agilent ChemStation `.ch`, 2018 | HPLC analog detector signal | method, date, 3 cursor readouts | verified |
| `chemstation-fid-2019` | Agilent ChemStation `.ch`, 2019 | GC flame-ionisation signal | method, instrument, 3 cursor readouts | verified |
| `abf1-4ch` | Axon Binary Format 1.8 | Patch-clamp, 4 channels, 10 sweeps | sample rate, sweeps, 3 readouts | verified |
| `abf2-ramp` | Axon Binary Format 2.6 | Current-clamp ramp | protocol, sample rate, 3 readouts | verified |
| `mitbih-212` | MIT-BIH format 212 | Two-lead ECG, 30 minutes, no header in the file | 4 readouts from the printout | verified |
| `spc-ftir` | Galactic SPC | FT-IR spectrum | point count, 3 cursor readouts | verified |
| `spc-raman` | Galactic SPC | Raman spectrum | point count, 3 cursor readouts | verified |
| `dbase-countries` | dBase III | 177-record table | record count, 2 records | verified |
| `control-noise` | none | Random bytes, the size of the first case | the first case's checks | cannot verify |
| `control-truncated` | Agilent ChemStation `.ch` | The 2019 run cut at 30 % of its bytes | readouts from the missing part | cannot verify |
| `control-mismatch` | Agilent ChemStation `.ch` | The 210 nm signal of the 2006 run | the 254 nm signal's readouts | cannot verify |

Each case except the controls has a sibling file of the same format (`files/<case>/sibling/`), used to check that
the reader the agent wrote works on a file it never saw.

## Kinds of check

| Kind | Example | Matches when |
|---|---|---|
| `text` | `DD-ALK6B.M` | the text appears in a decoded field, column name or cell |
| `number` | `254` | a decoded number equals it at the printed precision |
| `point` | `6.049`, `820.383` | one row of a decoded table holds both numbers at the printed precision |
| `row` | `Fiji`, `Oceania`, `889953` | one row of a decoded table holds all the values |
| `count` | `177` | a decoded table has that many rows |

`hints` are facts the user knows from elsewhere (a sampling rate printed on ECG paper). They guide the agent and
are not checked.

## Sources and licences

| Files | Source | Licence |
|---|---|---|
| ChemStation `.ch` | [rainbow](https://github.com/evanyeyeye/rainbow) test inputs, at the commit in `manifest.json` | LGPL-3.0 |
| ABF | [pyABF](https://github.com/swharden/pyABF) sample data | MIT |
| MIT-BIH records 100 and 101 | [PhysioNet MIT-BIH Arrhythmia Database](https://physionet.org/content/mitdb/1.0.0/) | ODC-By 1.0 |
| SPC | [spc](https://github.com/rohanisaac/spc) test data | GPL-3.0 |
| dBase | [Natural Earth](https://github.com/nvkelso/natural-earth-vector) 1:110m countries and rivers | Public domain |

Reference readers: rainbow-api 1.10.0 (ChemStation), pyabf 2.3.8 (ABF), wfdb 6.3.0 (MIT-BIH), spc-io 0.2.1 (SPC),
dbfread 2.0.7 (dBase). `build_cases.py` rebuilds every file here from the downloaded sources.
