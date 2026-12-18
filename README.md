# Readback

**Readback opens the files your software forgot: an agent writes a reader for a file no program can open, and
keeps rewriting it until the decoded values match what you can still see.**

[![Tests](https://github.com/Marc-Dvci/readback/actions/workflows/tests.yml/badge.svg)](https://github.com/Marc-Dvci/readback/actions/workflows/tests.yml)
[![Decision core coverage](https://img.shields.io/badge/decision%20core%20coverage-{{COVERAGE}}%25-brightgreen)](#run-it)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[![Watch the film: Readback](docs/film_thumbnail.jpg)](https://www.youtube.com/watch?v={{VIDEO_ID}})

**[Watch the film](https://www.youtube.com/watch?v={{VIDEO_ID}})**

In IT audits I worked on, I met data that only one old program could still read. Readback is the tool I wanted then.

| Track | Built with | Headline result |
|---|---|---|
| Indie | Fireworks Nexus (Nexus Auto), DeepSeek V4.1 Flash Ultra-fast | {{HEADLINE}} |

[For judges](#for-judges) · [See it work](#see-it-work) · [How it works](#how-it-works) ·
[Results](#results) · [Run it](#run-it)

## For judges

| Criterion | Where it is answered |
|---|---|
| User value (40 %) | [The problem](#the-problem): who it is for and what it saves. [Results](#results): {{VERIFIED_COUNT}} real files in six old formats decoded and verified |
| Technical execution (30 %) | [How it works](#how-it-works), [the checks](app/checks.py), [the sandbox](app/sandbox_runner.py), [the loop](app/agent.py), {{TEST_COUNT}} tests, three controls that must fail |
| Presentation and demo (25 %) | [The film](https://www.youtube.com/watch?v={{VIDEO_ID}}), [See it work](#see-it-work) |
| Documentation (5 %) | [Run it](#run-it), [How Fireworks is used](#how-fireworks-is-used), [the case set](cases/README.md) |

## See it work

<!-- GIFs from the real app go here. -->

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
2. **The loop.** The model on Fireworks, through Nexus, sends three kinds of block: a probe (hex dumps, typed views),
   a script (analysis code run on the bytes), or a complete reader. Turns are fast, with reasoning off; on the second
   turn and whenever progress stalls, the model thinks for a bounded budget of about 4,000 tokens first.
3. **The sandbox.** Every script and reader runs in a fresh Python process: only standard-library parsing modules,
   an audit hook that blocks files, network and processes, a time limit, and a record of which bytes the reader read
   (the hex map lights up).
4. **The checks.** Each value the user typed is matched at its printed precision (`820.383` matches anything within
   half a unit of the last digit), by value, whatever the model names its columns. Points must sit on a real axis.
   When a check fails, the hint says why: the value is a few rows away, every point differs by one factor, or the
   factors disagree and the sample type is wrong.
5. **Refusals.** A reader that writes a user's value into its code, or carries a long byte or hex constant (which
   can turn any bytes into the expected text), is refused.
6. **What you keep.** `reader.py` (standard library only, with a command line for whole folders), the data as CSV,
   the header fields as JSON, and a Kaitai Struct `.ksy` spec, compiled with the official compiler and checked to
   cover the bytes the reader reads.

## How Fireworks is used

| Product | What it does here | Why it is needed |
|---|---|---|
| Nexus Auto (`auto`) | Every model call in the product goes through Nexus: decode turns, thinking turns, the `.ksy` step | One key and one model id; Nexus serves each turn with DeepSeek V4.1 Flash on Ultra-fast |
| Ultra-fast inference | {{TPS}} tokens per second in the decode loop | A decode is a chain of {{TURNS}} dependent turns: speed turns into more write-test-fix cycles within the same budget |
| Nexus with Claude Code | Build tasks run through Nexus Auto, open and closed models (the web app's minimal restyle, the command line) | The coding agent on the same router as the product |

## What it will not do

- It never calls a reader verified unless every value the user gave is reproduced and the axis and structure checks
  pass. Otherwise it says **cannot verify** and shows the best attempt.
- Random bytes, a truncated file, and the wrong file for the values all end in cannot verify (the three controls).
- Readers never touch files, the network or other processes, and never carry the user's values in their code.

## Results

{{RESULTS}}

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

Tests: `pip install -r requirements-dev.txt`, then `python -m pytest --cov`. {{TEST_COUNT}} tests, in random order,
with no network and no key; they cover {{COVERAGE}} % of the decision core's lines and {{BRANCH_COVERAGE}} % of its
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
