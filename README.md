# Readback

**Readback opens the files your software forgot: an agent writes a reader for a file no program can open, and
keeps rewriting it until the decoded values match what you can still see.**

[![Tests](https://github.com/Marc-Dvci/readback/actions/workflows/tests.yml/badge.svg)](https://github.com/Marc-Dvci/readback/actions/workflows/tests.yml)
[![Decision core coverage](https://img.shields.io/badge/decision%20core%20coverage-94%25-brightgreen)](#run-it)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[![The Readback film on YouTube: the bytes of an ECG file with no header become the trace its verified reader
decoded](docs/film.png)](https://youtu.be/z1SLECm8_mQ)

**[Watch the film](https://youtu.be/z1SLECm8_mQ)** (3 min) · **[Open the demo](https://huggingface.co/spaces/ab1221/readback)**: real decodes on Fireworks Ultra-fast, in your
browser, no sign-in.

In IT audits I worked on, I met data that only one old program could still read. Readback is the tool I wanted then.

| Track | Built with | Headline result |
|---|---|---|
| Indie | Fireworks Nexus, DeepSeek V4.1 Flash Ultra-fast | As shipped: 9 of 9 files verified, 3 of 3 controls refused; Ultra-fast fits 4.6 times the turns of the standard endpoint |

[For judges](#for-judges) · [See it work](#see-it-work) · [How it works](#how-it-works) ·
[Results](#results) · [Run it](#run-it)

## For judges

| Criterion | Where it is answered |
|---|---|
| User value (40 %) | [The problem](#the-problem): who it is for and what it saves. [Results](#results): all 9 files in 6 old formats verified; one reader, written in 13 s, decoded 48 ECG records with every one of 62.4 million samples right |
| Technical execution (30 %) | [How it works](#how-it-works), [the checks](app/checks.py), [the sandbox](app/sandbox_runner.py), [the loop](app/agent.py), 224 tests, three controls that must fail |
| Presentation and demo (25 %) | [The film](https://youtu.be/z1SLECm8_mQ), [the demo](https://huggingface.co/spaces/ab1221/readback), [See it work](#see-it-work) |
| Documentation (5 %) | [Run it](#run-it), [How Fireworks is used](#how-fireworks-is-used), [the case set](cases/README.md) |

## See it work

**[Open the demo](https://huggingface.co/spaces/ab1221/readback)**: real decodes, run on Fireworks Ultra-fast and
played back in your browser. To decode your own files, [run it](#run-it) with your own key.

The demo plays five real runs: the ECG record below, a 2019 gas chromatography run, a 2006 HPLC run whose samples
are delta-coded, a dBase table of 177 countries, and the random-bytes control. Each verified reader matches the
reference reader on every value of its file, and the two chromatography readers also on a second file of the same
kind that no model saw.

[![Readback decoding an ECG record with no header: the byte map lights up as the reader reads it, the decoded trace
passes through four values from a printed strip, and the verdict reads verified](docs/ecg.gif)](https://huggingface.co/spaces/ab1221/readback)

Above: an ambulatory ECG record in MIT-BIH format 212. No header, 1,950,000 bytes, two 12-bit
leads packed into three bytes. Four values are read off a printed strip. The reader reproduces all four, including
the one kept back from the model, in 13 seconds; a Kaitai Struct spec follows in under a second.

Below: the same kind of values on 4,032 random bytes. In 177 seconds the model writes 37 readers in 300 turns; none
reproduces the values, and Readback says so: **cannot verify**. A wrong reader never ships.

![Readback on random bytes: readers fail the checks one after another and the verdict reads cannot verify, with each
check's reason](docs/control.gif)

## The problem

A lab manager's 2009 chromatography PC dies. The vendor software will not install on a current Windows, and
thousands of run files sit on a backup disk. What is left: the files, and the printed run reports in a binder.

The same story plays out in archives, hospitals and engineering firms: a file format that only one old program
could read, and that program is gone. In one study of a molecular biology teaching lab, 62 % of the instruments'
data files were in proprietary formats[^1]. People ask in public how to read ChemStation `.ch` files[^2][^3], and
the open tools for HOBO data loggers say the native `.hobo` file must first be converted to CSV with the vendor's
software[^4]. Where open readers exist, volunteers reverse-engineered them one format at a time. Asking a model to
"convert the file" gives numbers nobody can check.

Readback needs two things the user still has: the file, and a few values they can still see, such as a printed
report, a photo of the old screen, or notes. It returns a reader only when the decoded output reproduces every one
of those values. Then the reader, plain Python, decodes the rest of the folder with no model.

## How it works

![Readback's loop: the file and the values the user can still see go to a byte scan, then to the model, which writes
scripts and readers; a sandbox runs them and the checks compare the output with the user's values, sending hints
back until every value matches or the time budget is spent](docs/architecture.png)

The model writes code; code decides. Every verdict comes from [`app/checks.py`](app/checks.py), never from the
model.

1. **Byte scan.** Plain code reads the file first: embedded text, where the user's values are stored as plain
   numbers, which sample type (float64, interleaved int16, packed 12-bit, ...) gives a smooth series in each data
   region and where that series starts, and whether the samples are delta-coded (16-bit steps from the previous
   sample, in segments, with an escape to a full 32-bit value), checked byte by byte to the end of the stream.
2. **The loop.** The model on Fireworks Ultra-fast, called with a Nexus key, sends three kinds of block: a probe
   (hex dumps, typed views), a script (analysis code run on the bytes), or a complete reader. Turns are fast, with reasoning off; on the second
   turn and whenever progress stalls, the model thinks for a bounded budget of about 4,000 tokens first.
3. **The sandbox.** Every script and reader runs in a fresh Python process: only standard-library parsing modules,
   an audit hook that blocks files, network and processes, a time limit, and a record of which bytes the reader read
   (the hex map lights up).
4. **The checks.** Each value the user typed is matched at its printed precision (`820.383` matches anything within
   half a unit of the last digit), by value, whatever the model names its columns. Points must sit on a real axis,
   and a column must not hold two channels row after row (a reader that did matched every point at the right times).
   When a check fails, the hint says why: the value is a few rows away, every point differs by one factor, or the
   factors disagree and the sample type is wrong.
5. **Solvers.** When the user's points miss, plain code tries every start-and-end (or start-and-step) pair the
   header stores, in the usual time units, and reports the one under which the points land on decoded values times
   one scale the header also stores: "start and end stored as i4be at 0x11a and 0x11e / 60000; scale stored as f8be
   at 0x127c". The model then reads those numbers from the bytes; nothing is copied into the reader.
6. **One value kept back.** The model never sees one of the user's values. A reader that only fits the values it
   was shown fails it, and the model is told so without being told the value.
7. **Refusals.** A reader that writes a user's value into its code, carries a long byte or hex constant (which can
   turn any bytes into the expected text), or carries a fitted number such as `1640.08`, is refused.
8. **Racing attempts.** In the app, two independent attempts at different temperatures race on each file; the first
   verified reader wins.
9. **What you keep.** `reader.py` (standard library only, with a command line for whole folders), the data as CSV,
   the header fields as JSON, and a Kaitai Struct `.ksy` spec, compiled with the official compiler and checked to
   cover the bytes the reader reads. When a spec fails, the feedback names the field and offset where parsing
   stopped, or the bytes the reader reads that the spec leaves out. Replayed three times on each of the nine
   verified readers, the step kept a spec 26 times out of 27, in 2.9 s at the median
   ([replay](eval/results/ksy-readback.md)).

## How Fireworks is used

| Product | What it does here | Why it is needed |
|---|---|---|
| Ultra-fast inference, through my Nexus key | The decode loop: every script, reader, thinking turn and `.ksy` turn runs on DeepSeek V4.1 Flash Ultra-fast, about 1,500 tokens per second | A decode is a chain of dependent turns (up to 150 in 3 minutes): speed turns into more write-test-fix cycles, and more files verified |
| Nexus Auto (`auto`) | Reads the values from a photo of the printout or the old screen (`READBACK_PHOTO_MODEL`) | One model id for a vision task; it served DeepSeek V4.1 Flash Ultra-fast in 1.4 s |
| Nexus with Claude Code | Build tasks ran through Nexus Auto, open and closed models: the web app's minimal restyle and the command line, reviewed and committed | The coding agent on the same router as the product |

## What it will not do

- It never calls a reader verified unless every value the user gave is reproduced and the axis and structure checks
  pass. Otherwise it says **cannot verify** and shows the best attempt.
- Random bytes, a truncated file, and the wrong file for the values all end in cannot verify (the three controls).
- Readers never touch files, the network or other processes, and never carry the user's values in their code.

## Results

The case set: 9 real files in 6 old formats, each with an open-source reference reader that the agent never sees,
plus 3 controls that must end in **cannot verify** ([cases/README.md](cases/README.md)). Every run below keeps one
of the user's values back from the model: a reader is verified only if it reproduces that value too.

![As shipped: 9 of 9 files verified, from 3 seconds for a dBase table to 113 seconds for a delta-coded HPLC run, and
3 of 3 controls refused](docs/results.png)

**As shipped, every file opens.** The app runs two independent attempts per file at different temperatures, on
Ultra-fast, keeps the first verified reader, and writes the Kaitai Struct spec
([product run](eval/results/readback.md)). 9 of 9 files verified, and 3 of 3 controls ended in cannot verify:

| File | Format | Verified in | Hidden values reproduced |
|---|---|---|---|
| Country table | dBase III | 3 s | 5,487 of 5,487 |
| ECG record 100 | MIT-BIH format 212, no header | 10 s | 650,000 of 650,000 on lead MLII, the lead the values came from |
| GC run, 2019 | Agilent ChemStation (float, scaled) | 14 s | 20,394 of 20,394 |
| FT-IR spectrum | Galactic SPC | 18 s | 3,552 of 3,552 |
| Patch-clamp, 4 channels | Axon ABF 1.8 | 19 s | 160,000 of 160,000 |
| Raman spectrum | Galactic SPC | 23 s | 7,264 of 7,264 |
| Current-clamp ramp, 2 sweeps | Axon ABF 2.6 | 28 s | 40,000 of 40,000 |
| HPLC run, 2006 | Agilent ChemStation (delta-coded) | 91 s | 2,702 of 2,702 |
| HPLC run, 2018 | Agilent ChemStation (delta-coded) | 113 s | 8,400 of 8,400 |
| Random bytes, truncated file, wrong file | controls | cannot verify, 3 of 3 | - |

The three ChemStation readers also decode a second file of the same kind, which no model saw, with every value equal
to the reference reader.

**The loop is the product.** The same Ultra-fast model, given the same first view of each file and asked for one
reader with no feedback, verifies 2 of 9 files ([baseline](eval/results/one-shot.md)).

**Ultra-fast fits more fixes into the same minutes.** Same model weights (DeepSeek V4.1 Flash 1017), same prompts,
one attempt per file, 3 minutes each ([comparison](eval/results/compare-standard-ultrafast.md)):

| | Standard | Ultra-fast |
|---|---|---|
| Model turns in the budget, all files | 142 | **660** |
| Median output speed | 298 tokens/s | 1,476 tokens/s |
| Files verified | 6 of 9 | **7 of 9** |
| Controls ending in cannot verify | 3 of 3 | 3 of 3 |
| HPLC run, 2018 (delta-coded) | not verified (42 turns) | verified in 159 s, after 125 turns |
| Patch-clamp, 4 channels (ABF 1.8) | not verified (17 turns) | verified in 107 s, after 69 turns |

Files that need many cycles get them only at Ultra-fast speed.

**Blind.** With no file name and no hints, only the bytes and the user's values, one attempt per file: 6 of 9
verified, including both delta-coded HPLC runs ([blind run](eval/results/blind.md)).

**The reader then works alone.** The ECG reader from the demo's saved run, written in 13 seconds from four values on
a printout, decoded all **48 records of the MIT-BIH Arrhythmia Database: 62,400,000 of 62,400,000 samples equal to
the reference reader, 93.6 MB in 67 s, with no model** ([folder decode](eval/results/folder-mitbih.md)).

**Verified covers every value you give.** The hidden-value column scores each verified reader against the reference
reader, on values nobody gave it. Give Readback values from each channel and column you want checked: the four ECG
values came from lead MLII, which the readers decode exactly, and the demo's ECG reader decodes both leads exactly.

The delta-coding detector and the axis solver look for general patterns (step-coded samples, start and end pairs
in a header), not for one format: the detector reports a layout only in files that really are delta-coded, and all
three controls still end in cannot verify.

Reproduce: `python -m eval.run_eval --label ultrafast --model accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast --budget 180`
(and `--label standard` with `accounts/fireworks/models/deepseek-v4p1-flash-1017`), then
`python -m eval.compare standard ultrafast`; the product run adds `--lanes 2`. Every run's full transcript is in
[`eval/runs/`](eval/runs) and is re-scored offline with `--rescore`.

The case files are public research and archive files (sources and licences in [cases/README.md](cases/README.md)).
Every number on this page comes from the runs saved in this repository.

## Run it

Python 3.12. Live decodes need a Fireworks key (Nexus or platform) in `.env`. Without one, the case set, the saved
runs and batch decoding with a saved reader all work.

```sh
python -m venv .venv
. .venv/Scripts/activate          # Linux, macOS: . .venv/bin/activate
pip install -r requirements.txt
npm ci --prefix tools/ksc          # the Kaitai Struct compiler, for the .ksy check
python -m uvicorn app.server:app --port 8787
```

Or with Docker: `docker compose up demo` (no key, http://localhost:8080) or `docker compose up app` (your key in
`.env`, http://localhost:8787).

Command line, no model:

```sh
python -m app.cli scan cases/files/chemstation-fid-2019/yellow.D_FID1A.ch
python -m app.cli batch --reader reader.py --out decoded/ path/to/folder/*.ch
```

Tests: `pip install -r requirements-dev.txt`, then `python -m pytest --cov`. 224 tests, in random order,
with no network and no key; they cover 94 % of the decision core's lines and 86 % of its
branches.

## Claims

| Claim | Code | Test |
|---|---|---|
| A value matches within half a unit of its last printed digit | [`app/checks.py`](app/checks.py) | [`tests/test_checks.py`](tests/test_checks.py) |
| Readers cannot open files, use the network or start processes | [`app/sandbox_runner.py`](app/sandbox_runner.py) | [`tests/test_sandbox.py`](tests/test_sandbox.py) |
| A reader that carries the user's values, or a long opaque constant, is refused | [`app/checks.py`](app/checks.py) | [`tests/test_checks.py`](tests/test_checks.py), [`tests/test_agent.py`](tests/test_agent.py) |
| Delta-coded samples are found byte by byte, and random bytes or plain samples are not taken for them | [`app/bytescan.py`](app/bytescan.py) | [`tests/test_axis.py`](tests/test_axis.py) |
| The axis and scale hint comes only from numbers the header stores, and stays silent when none fit | [`app/axis.py`](app/axis.py) | [`tests/test_axis.py`](tests/test_axis.py) |
| The `.ksy` is compiled with the official Kaitai compiler and checked on the file | [`app/ksy.py`](app/ksy.py) | [`tests/test_agent.py`](tests/test_agent.py) |
| A failed `.ksy` is told where: the field and offset where parsing stopped, or the bytes it leaves out | [`app/ksy.py`](app/ksy.py) | [`tests/test_agent.py`](tests/test_agent.py) |
| The saved reader decodes other files with no model | [`app/cli.py`](app/cli.py), [`app/export.py`](app/export.py) | [`tests/test_cli.py`](tests/test_cli.py), [`tests/test_export.py`](tests/test_export.py) |

## Layout

- `app/` the loop, the checks, the sandbox, the byte scan, the server and the command line
- `web/` the web app, served on the same port
- `cases/` the case set: files, the values a user could see, and the reference outputs that score the runs
- `eval/` the evaluation: scoring against the reference readers, and the comparison of two runs
- `tools/ksc/` the Kaitai Struct compiler, used to check the `.ksy`
- `tests/` unit, integration and browser tests

## License

[MIT](LICENSE). The case files keep their own licences, listed in [cases/README.md](cases/README.md).

[^1]: Ferguson et al., "Lurking in the lab: analysis of data from molecular biology laboratory instruments",
    Journal of eScience Librarianship: https://publishing.escholarship.umassmed.edu/jeslib/article/id/387
[^2]: MathWorks Answers, "Import data from *.ch file": https://www.mathworks.com/matlabcentral/answers/2110701-import-data-from-ch-file
[^3]: entab issue 42, a ChemStation FID file that fails to parse: https://github.com/bovee/entab/issues/42
[^4]: im-hobo documentation: https://im-hobo.readthedocs.io/en/latest/includeREADME.html
