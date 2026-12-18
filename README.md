# Readback

**Readback opens the files your software forgot: an agent writes a reader for a file no program can open, and
keeps rewriting it until the decoded values match what you can still see.**

[![Tests](https://github.com/Marc-Dvci/readback/actions/workflows/tests.yml/badge.svg)](https://github.com/Marc-Dvci/readback/actions/workflows/tests.yml)
[![Decision core coverage](https://img.shields.io/badge/decision%20core%20coverage-94%25-brightgreen)](#run-it)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[![Readback decoding an ECG record with no header: the byte map lights up as the reader reads it, the decoded trace
passes through four values from a printed strip, and the verdict reads verified](docs/ecg.gif)](https://huggingface.co/spaces/ab1221/readback)

**[Open the demo](https://huggingface.co/spaces/ab1221/readback)**: real decodes on Fireworks Ultra-fast, in your
browser, no sign-in.

In IT audits I worked on, I met data that only one old program could still read. Readback is the tool I wanted then.

| Track | Built with | Headline result |
|---|---|---|
| Indie | Fireworks Nexus, DeepSeek V4.1 Flash Ultra-fast | Same model and budget: 5 of 9 files verified on Ultra-fast, 3 of 9 on standard |

[For judges](#for-judges) · [See it work](#see-it-work) · [How it works](#how-it-works) ·
[Results](#results) · [Run it](#run-it)

## For judges

| Criterion | Where it is answered |
|---|---|
| User value (40 %) | [The problem](#the-problem): who it is for and what it saves. [Results](#results): one reader, written in 8 s, decoded 48 ECG records with every one of 62.4 million samples right |
| Technical execution (30 %) | [How it works](#how-it-works), [the checks](app/checks.py), [the sandbox](app/sandbox_runner.py), [the loop](app/agent.py), 215 tests, three controls that must fail |
| Presentation and demo (25 %) | [The demo](https://huggingface.co/spaces/ab1221/readback), [See it work](#see-it-work) |
| Documentation (5 %) | [Run it](#run-it), [How Fireworks is used](#how-fireworks-is-used), [the case set](cases/README.md) |

## See it work

**[Open the demo](https://huggingface.co/spaces/ab1221/readback)**: real decodes, run on Fireworks Ultra-fast and
played back in your browser. To decode your own files, [run it](#run-it) with your own key.

At the top of this page: an ambulatory ECG record in MIT-BIH format 212. No header, 1,950,000 bytes, two 12-bit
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
   numbers, and which sample type (float64, interleaved int16, ...) gives a smooth series in each data region.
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
5. **One value kept back.** The model never sees one of the user's values. A reader that only fits the values it
   was shown fails it, and the model is told so without being told the value.
6. **Refusals.** A reader that writes a user's value into its code, carries a long byte or hex constant (which can
   turn any bytes into the expected text), or carries a fitted number such as `1640.08`, is refused.
7. **Racing attempts.** In the app, two independent attempts at different temperatures race on each file; the first
   verified reader wins.
8. **What you keep.** `reader.py` (standard library only, with a command line for whole folders), the data as CSV,
   the header fields as JSON, and a Kaitai Struct `.ksy` spec, compiled with the official compiler and checked to
   cover the bytes the reader reads.

## How Fireworks is used

| Product | What it does here | Why it is needed |
|---|---|---|
| Ultra-fast inference, through my Nexus key | The decode loop: every script, reader, thinking turn and `.ksy` turn runs on DeepSeek V4.1 Flash Ultra-fast, about 1,300 tokens per second | A decode is a chain of dependent turns (up to 150 in 3 minutes): speed turns into more write-test-fix cycles, and more files verified |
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

![Files verified within the time budget: Ultra-fast reaches 5 of 9 files by 68 seconds; standard reaches 3 of 9 by
104 seconds; one answer with no loop verifies 2](docs/results.png)

**Speed changes the outcome.** Same model weights (DeepSeek V4.1 Flash 1017), same prompts, same 3 minutes per
file ([comparison](eval/results/compare-standard-ultrafast.md)):

| | Standard | Ultra-fast |
|---|---|---|
| Files verified | 3 of 9 | **5 of 9** |
| Verified readers exact on every hidden value | 3 of 3 | 4 of 5 |
| Controls ending in cannot verify | 3 of 3 | 3 of 3 |
| Median output speed | 245 tokens/s | 1,324 tokens/s |
| Model turns in the budget, all files | 332 | 708 |
| ECG record (MIT-BIH format 212) | verified in 19 s | verified in 8 s |
| 4-channel patch-clamp recording (ABF 1.8) | verified in 104 s | verified in 68 s |
| FT-IR and Raman spectra (Galactic SPC) | not verified | verified in 40 s and 43 s |

**The loop is the product.** The same Ultra-fast model, given the same first view of each file and asked for one
reader with no feedback, verifies 2 of 9 files ([baseline](eval/results/one-shot.md)).

**The reader then works alone.** The ECG reader that Ultra-fast wrote in 8 seconds, from four values on a printout,
decoded all **48 records of the MIT-BIH Arrhythmia Database: 62,400,000 of 62,400,000 samples equal to the
reference reader, 93.6 MB in 73 s, with no model** ([folder decode](eval/results/folder-mitbih.md)).

**As shipped, two attempts race on each file.** The app runs two independent attempts per file at different
temperatures, on Ultra-fast, and keeps the first verified reader; it then writes the Kaitai Struct spec
([product run](eval/results/readback.md)). 6 of 9 files verified, and 3 of 3 controls ended in cannot verify:

| File | Format | Verified in | Hidden values reproduced |
|---|---|---|---|
| Country table | dBase III | 2 s | 5,487 of 5,487 |
| ECG record 100 | MIT-BIH format 212, no header | 9 s | 1,300,000 of 1,300,000 |
| Patch-clamp, 4 channels | Axon ABF 1.8 | 16 s | 160,000 of 160,000 |
| Raman spectrum | Galactic SPC | 18 s | 7,248 of 7,264 |
| FT-IR spectrum | Galactic SPC | 22 s | 3,552 of 3,552 |
| Current-clamp ramp, 2 sweeps | Axon ABF 2.6 | 25 s | 20,000 of 40,000 |
| GC run, 2019 | Agilent ChemStation (float, scaled) | not verified | - |
| HPLC runs, 2006 and 2018 | Agilent ChemStation (delta-compressed) | not verified | - |
| Random bytes, truncated file, wrong file | controls | cannot verify, 3 of 3 | - |

**Verified means every value you gave, not every value in the file.** The hidden-value column scores each verified
reader against the reference reader, on values nobody gave it. Where it falls short, the values given did not cover
it: all five values for the ramp came from sweep 1, and the reader decodes sweep 1 exactly but not sweep 2; the
Raman reader starts 8 points early. Give Readback values from every sweep and channel you care about, and keep a
value near each end of a spectrum.

Reproduce: `python -m eval.run_eval --label ultrafast --model accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast --budget 180`
(and `--label standard` with `accounts/fireworks/models/deepseek-v4p1-flash-1017`), then
`python -m eval.compare standard ultrafast`. Every run's full transcript is in [`eval/runs/`](eval/runs) and is
re-scored offline with `--rescore`.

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

Tests: `pip install -r requirements-dev.txt`, then `python -m pytest --cov`. 215 tests, in random order,
with no network and no key; they cover 94 % of the decision core's lines and 86 % of its
branches.

## Claims

| Claim | Code | Test |
|---|---|---|
| A value matches within half a unit of its last printed digit | [`app/checks.py`](app/checks.py) | [`tests/test_checks.py`](tests/test_checks.py) |
| Readers cannot open files, use the network or start processes | [`app/sandbox_runner.py`](app/sandbox_runner.py) | [`tests/test_sandbox.py`](tests/test_sandbox.py) |
| A reader that carries the user's values, or a long opaque constant, is refused | [`app/checks.py`](app/checks.py) | [`tests/test_checks.py`](tests/test_checks.py), [`tests/test_agent.py`](tests/test_agent.py) |
| The `.ksy` is compiled with the official Kaitai compiler and checked on the file | [`app/ksy.py`](app/ksy.py) | [`tests/test_agent.py`](tests/test_agent.py) |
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
