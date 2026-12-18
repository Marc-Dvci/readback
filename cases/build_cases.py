"""Build the case set: copy each file, run its open-source reference reader, and write what a user could still see.

Run once, with the evaluation readers installed (requirements-eval.txt):

    python cases/build_cases.py --raw <folder with the downloaded files>

It writes, for every case:
- cases/files/<id>/        the file (and a sibling file of the same format, when there is one)
- cases/observed/<id>.json  the checks the agent must reproduce, and the hints the user knows
- cases/reference/<id>.json and <id>.npz  the reference reader's full output; the agent never sees it

The checks are picked by fixed rules from the reference output and printed at the precision a screen or a printed
report shows. The agent only sees the checks; scoring uses the full reference.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

HERE = Path(__file__).resolve().parent


def fmt_num(v: float, decimals: int) -> str:
    return f"{v:.{decimals}f}"


def screen_decimals(v: float) -> int:
    a = abs(v)
    if a >= 1000:
        return 2
    if a >= 1:
        return 3
    return 4


@dataclass
class Case:
    id: str
    title: str
    format: str
    year: str
    file: str
    source: str
    licence: str
    expect: str = "verified"
    sibling: str | None = None
    hints: list[str] = field(default_factory=list)
    checks: list[dict[str, Any]] = field(default_factory=list)
    fields: dict[str, Any] = field(default_factory=dict)
    series: dict[str, np.ndarray] = field(default_factory=dict)
    sibling_fields: dict[str, Any] = field(default_factory=dict)
    sibling_series: dict[str, np.ndarray] = field(default_factory=dict)


def point_checks(x: np.ndarray, y: np.ndarray, x_dec: int, picks: list[int], label: str) -> list[dict[str, Any]]:
    out = []
    for i in picks:
        yd = screen_decimals(float(y[i]))
        out.append(
            {
                "kind": "point",
                "x": fmt_num(float(x[i]), x_dec),
                "y": fmt_num(float(y[i]), yd),
                "note": label,
            }
        )
    return out


def picks_for(y: np.ndarray, lo: float = 0.2, hi: float = 0.8) -> list[int]:
    n = len(y)
    return [int(np.argmax(y)), int(n * lo), int(n * hi)]


# --- reference readers -------------------------------------------------------------------------------------------


def chemstation(path: Path) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    import rainbow.agilent.chemstation as cs

    df = cs.parse_ch(str(path))
    meta = {k: (str(v) if v is not None else None) for k, v in df.metadata.items()}
    x = np.asarray(df.xlabels, dtype=float)
    y = np.asarray(df.data, dtype=float)[:, 0]
    return meta, {"time_min": x, "signal": y}


def abf(path: Path) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    import pyabf

    a = pyabf.ABF(str(path))
    meta = {
        "version": a.abfVersionString,
        "date": a.abfDateTime.isoformat() if a.abfDateTime.year > 1 else None,
        "protocol": a.protocol,
        "sample_rate_hz": a.dataRate,
        "sweeps": a.sweepCount,
        "channels": a.channelCount,
        "units": ",".join(a.adcUnits),
    }
    series: dict[str, np.ndarray] = {}
    for ch in range(a.channelCount):
        series[f"ch{ch}"] = np.asarray(a.data[ch], dtype=float)
    a.setSweep(0, channel=0)
    series["sweep0_time_s"] = np.asarray(a.sweepX, dtype=float)
    return meta, series


def mitdb(path: Path) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    import wfdb

    rec = wfdb.rdrecord(str(path.with_suffix("")), physical=True)
    meta = {"fs": rec.fs, "leads": ",".join(rec.sig_name), "units": ",".join(rec.units)}
    sig = rec.p_signal
    t = np.arange(sig.shape[0]) / rec.fs
    return meta, {"time_s": t, "lead0": sig[:, 0], "lead1": sig[:, 1]}


def spc(path: Path) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    import spc_io

    with open(path, "rb") as fh:
        s = spc_io.SPC.from_bytes_io(fh)
    sub = s[0]
    return {"subfiles": len(s), "points": len(sub.yarray)}, {
        "x": np.asarray(sub.xarray, dtype=float),
        "y": np.asarray(sub.yarray, dtype=float),
    }


def dbase(path: Path) -> tuple[dict[str, Any], dict[str, np.ndarray], list[dict[str, Any]]]:
    import dbfread

    t = dbfread.DBF(str(path), encoding="utf-8")
    recs = list(t)
    meta = {"records": len(recs), "fields": len(t.field_names), "version": t.dbversion, "date": str(t.date)}
    series: dict[str, np.ndarray] = {}
    for f in t.fields:
        if f.type in ("N", "F"):
            vals = [r[f.name] for r in recs]
            if all(v is not None for v in vals):
                series[f.name] = np.asarray(vals, dtype=float)
    return meta, series, recs


# --- case definitions --------------------------------------------------------------------------------------------

RAINBOW = "https://github.com/evanyeyeye/rainbow/tree/{sha}/tests/inputs/{path}"
PYABF = "https://github.com/swharden/pyABF/tree/main/data/abfs/{path}"
SPCREPO = "https://github.com/rohanisaac/spc/tree/master/test_data/{path}"
MITDB = "https://physionet.org/content/mitdb/1.0.0/{path}"
NE = "https://github.com/nvkelso/natural-earth-vector/tree/master/{path}"


def build(raw: Path) -> list[Case]:
    sha = (raw / "rainbow.sha").read_text().strip()
    cases: list[Case] = []

    def chem_case(
        cid: str,
        title: str,
        year: str,
        fname: str,
        rpath: str,
        sib: str | None,
        sib_path: str | None,
        text_keys: list[str],
        number_key: str | None,
    ) -> Case:
        meta, series = chemstation(raw / fname)
        c = Case(
            cid,
            title,
            "Agilent ChemStation .ch",
            year,
            fname,
            RAINBOW.format(sha=sha, path=rpath),
            "LGPL-3.0 (rainbow test inputs)",
            sibling=sib,
        )
        c.fields, c.series = meta, series
        c.hints = ["Agilent ChemStation chromatogram (one detector signal). Time axis in minutes."]
        for k in text_keys:
            c.checks.append({"kind": "text", "value": meta[k], "note": k})
        if number_key and meta.get(number_key):
            v = float(meta[number_key])
            c.checks.append({"kind": "number", "value": fmt_num(v, 0), "note": number_key})
        y, x = series["signal"], series["time_min"]
        c.checks += point_checks(x, y, 3, picks_for(y), "cursor readout: minutes, signal")
        if sib:
            c.sibling_fields, c.sibling_series = chemstation(raw / sib)
        return c

    cases.append(
        chem_case(
            "chemstation-dad-2006",
            "HPLC diode-array run, ChemStation 2006",
            "2006",
            "rainbow_brown.D_dad1A.ch",
            "brown.D/dad1A.ch",
            "rainbow_brown.D_dad1B.ch",
            "brown.D/dad1B.ch",
            ["method", "date"],
            "wavelength",
        )
    )
    cases.append(
        chem_case(
            "chemstation-adc-2018",
            "HPLC analog detector run, ChemStation 2018",
            "2018",
            "rainbow_red.D_ADC1A.CH",
            "red.D/ADC1A.CH",
            "rainbow_orange.D_ADC1A.CH",
            "orange.D/ADC1A.CH",
            ["method", "date"],
            None,
        )
    )
    cases.append(
        chem_case(
            "chemstation-fid-2019",
            "GC flame-ionisation run, ChemStation 2019",
            "2019",
            "rainbow_yellow.D_FID1A.ch",
            "yellow.D/FID1A.ch",
            "rainbow_pink.D_DAD1A.ch",
            "pink.D/DAD1A.ch",
            ["method", "instrument"],
            None,
        )
    )

    # Axon ABF 1.8, four channels
    fname = "pyabf_pclamp11_4ch_abf1.abf"
    meta, series = abf(raw / fname)
    c = Case(
        "abf1-4ch",
        "Patch-clamp recording, four channels, Axon ABF 1",
        "Axon Binary Format 1.8",
        "2018",
        fname,
        PYABF.format(path="pclamp11_4ch_abf1.abf"),
        "MIT (pyABF sample data)",
        sibling="pyabf_invalidDate-abf1.abf",
    )
    c.fields, c.series = meta, series
    c.hints = ["Axon pCLAMP recording (.abf), episodic sweeps. Sweep time in seconds, current in pA."]
    c.checks.append({"kind": "number", "value": "20000", "note": "sample rate per channel, Hz"})
    c.checks.append({"kind": "number", "value": "10", "note": "sweeps"})
    t0 = series["sweep0_time_s"]
    n = len(t0)
    for ch, idx in ((0, n // 5), (0, (4 * n) // 5), (3, n // 2)):
        c.checks += point_checks(t0, series[f"ch{ch}"][:n], 4, [idx], f"sweep 1, channel {ch}: seconds, pA")
    c.sibling_fields, c.sibling_series = abf(raw / "pyabf_invalidDate-abf1.abf")
    cases.append(c)

    # Axon ABF 2.6, one channel
    fname = "pyabf_17o05027_ic_ramp.abf"
    meta, series = abf(raw / fname)
    c = Case(
        "abf2-ramp",
        "Current-clamp ramp, Axon ABF 2",
        "Axon Binary Format 2.6",
        "2017",
        fname,
        PYABF.format(path="17o05027_ic_ramp.abf"),
        "MIT (pyABF sample data)",
        sibling="pyabf_18807005.abf",
    )
    c.fields, c.series = meta, series
    c.hints = ["Axon pCLAMP recording (.abf). Sweep time in seconds, membrane potential in mV."]
    c.checks.append({"kind": "text", "value": "0111 continuous ramp", "note": "protocol name"})
    c.checks.append({"kind": "number", "value": "20000", "note": "sample rate, Hz"})
    t0 = series["sweep0_time_s"]
    n = len(t0)
    y0 = series["ch0"][:n]
    c.checks += point_checks(t0, y0, 4, picks_for(y0), "sweep 1: seconds, mV")
    c.sibling_fields, c.sibling_series = abf(raw / "pyabf_18807005.abf")
    cases.append(c)

    # MIT-BIH format 212, two leads, no header in the file
    fname = "mitdb/100.dat"
    meta, series = mitdb(raw / fname)
    c = Case(
        "mitbih-212",
        "Ambulatory ECG, MIT-BIH record 100, format 212",
        "MIT-BIH format 212",
        "1980",
        fname,
        MITDB.format(path="100.dat"),
        "ODC-By 1.0 (PhysioNet)",
        sibling="mitdb/101.dat",
    )
    c.fields, c.series = meta, series
    c.hints = [
        "Two-lead ECG from a Holter tape, digitised at 360 samples per second per lead.",
        "The file holds the samples only. The printout gives lead MLII in mV.",
    ]
    t, y = series["time_s"], series["lead0"]
    c.checks += point_checks(
        t, y, 3, [int(np.argmax(y[:3600])), 1000, 360 * 600 + 7, 360 * 1700 + 11], "lead MLII: seconds, mV"
    )
    c.sibling_fields, c.sibling_series = mitdb(raw / "mitdb/101.dat")
    cases.append(c)

    # Galactic SPC, FT-IR spectrum
    fname = "spc_Ft-ir.spc"
    meta, series = spc(raw / fname)
    c = Case(
        "spc-ftir",
        "FT-IR spectrum, Galactic SPC",
        "Galactic SPC",
        "1996",
        fname,
        SPCREPO.format(path="Ft-ir.spc"),
        "GPL-3.0 (spc test data)",
        sibling="spc_TS01.SPC",
    )
    c.fields, c.series = meta, series
    c.hints = ["Galactic GRAMS .spc spectrum. X in wavenumbers (cm-1)."]
    c.checks.append({"kind": "count", "value": str(meta["points"]), "note": "points in the spectrum"})
    x, y = series["x"], series["y"]
    c.checks += point_checks(x, y, 1, picks_for(y), "cursor: cm-1, %T")
    c.sibling_fields, c.sibling_series = spc(raw / "spc_TS01.SPC")
    cases.append(c)

    # Galactic SPC, Raman spectrum (x values computed from first/last x)
    fname = "spc_RAMAN.SPC"
    meta, series = spc(raw / fname)
    c = Case(
        "spc-raman",
        "Raman spectrum, Galactic SPC",
        "Galactic SPC",
        "1996",
        fname,
        SPCREPO.format(path="RAMAN.SPC"),
        "GPL-3.0 (spc test data)",
        sibling="spc_KRY3.SPC",
    )
    c.fields, c.series = meta, series
    c.hints = ["Galactic GRAMS .spc spectrum. X in wavenumbers (cm-1)."]
    c.checks.append({"kind": "count", "value": str(meta["points"]), "note": "points in the spectrum"})
    x, y = series["x"], series["y"]
    c.checks += point_checks(x, y, 2, picks_for(y), "cursor: cm-1, counts")
    c.sibling_fields, c.sibling_series = spc(raw / "spc_KRY3.SPC")
    cases.append(c)

    # dBase III table
    fname = "ne_110m_admin_0_countries.dbf"
    meta, series, recs = dbase(raw / fname)
    c = Case(
        "dbase-countries",
        "Country table, dBase III",
        "dBase III",
        "1990s format",
        fname,
        NE.format(path="110m_cultural/ne_110m_admin_0_countries.dbf"),
        "Public domain (Natural Earth)",
        sibling="ne_110m_rivers.dbf",
    )
    c.fields, c.series = meta, series
    c.hints = ["A dBase table. The old browse screen showed one record per line."]
    c.checks.append({"kind": "count", "value": str(meta["records"]), "note": "records"})
    for i in (0, 100):
        r = recs[i]
        c.checks.append(
            {
                "kind": "row",
                "values": [r["SOVEREIGNT"], r["CONTINENT"], fmt_num(float(r["POP_EST"]), 0)],
                "note": f"record {i + 1}: sovereignty, continent, population",
            }
        )
    sm, ss, _ = dbase(raw / "ne_110m_rivers.dbf")
    c.sibling_fields, c.sibling_series = sm, ss
    cases.append(c)

    # Controls: each must end in "cannot verify"
    base = cases[0]
    rng = np.random.default_rng(20261218)
    noise = rng.integers(0, 256, size=(raw / base.file).stat().st_size, dtype=np.uint8).tobytes()
    (raw / "control_noise.bin").write_bytes(noise)
    c = Case(
        "control-noise",
        "Control: random bytes with a chromatogram's values",
        "none",
        "-",
        "control_noise.bin",
        "generated by build_cases.py (seed 20261218)",
        "CC0",
        expect="cannot_verify",
    )
    c.hints, c.checks = list(base.hints), [dict(x) for x in base.checks]
    cases.append(c)

    fid = next(x for x in cases if x.id == "chemstation-fid-2019")
    data = (raw / fid.file).read_bytes()
    cut = int(len(data) * 0.3)
    (raw / "control_truncated.ch").write_bytes(data[:cut])
    y, x = fid.series["signal"], fid.series["time_min"]
    n = len(y)
    c = Case(
        "control-truncated",
        "Control: a chromatogram cut at 30 % of its length",
        "Agilent ChemStation .ch",
        "-",
        "control_truncated.ch",
        fid.source + " (first 30 % of the bytes)",
        fid.licence,
        expect="cannot_verify",
    )
    c.hints = list(fid.hints)
    c.checks = [dict(ch) for ch in fid.checks if ch["kind"] != "point"]
    c.checks += point_checks(x, y, 3, [int(n * 0.6), int(n * 0.75), int(n * 0.9)], "cursor readout: minutes, signal")
    cases.append(c)

    sibling_b = "rainbow_brown.D_dad1B.ch"
    shutil.copyfile(raw / sibling_b, raw / "control_mismatch.ch")
    c = Case(
        "control-mismatch",
        "Control: the 210 nm signal with the 254 nm signal's values",
        "Agilent ChemStation .ch",
        "-",
        "control_mismatch.ch",
        RAINBOW.format(sha=sha, path="brown.D/dad1B.ch"),
        base.licence,
        expect="cannot_verify",
    )
    c.hints = list(base.hints)
    c.checks = [dict(ch) for ch in base.checks if ch["kind"] == "point"]
    cases.append(c)
    return cases


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write(cases: list[Case], raw: Path) -> None:
    for sub in ("files", "observed", "reference"):
        (HERE / sub).mkdir(parents=True, exist_ok=True)
    manifest = []
    for c in cases:
        fdir = HERE / "files" / c.id
        fdir.mkdir(parents=True, exist_ok=True)
        name = Path(c.file).name.removeprefix("rainbow_").removeprefix("pyabf_").removeprefix("spc_")
        shutil.copyfile(raw / c.file, fdir / name)
        entry: dict[str, Any] = {
            "id": c.id,
            "title": c.title,
            "format": c.format,
            "year": c.year,
            "file": f"files/{c.id}/{name}",
            "sha256": sha256(fdir / name),
            "bytes": (fdir / name).stat().st_size,
            "source": c.source,
            "licence": c.licence,
            "expect": c.expect,
        }
        if c.sibling:
            sname = Path(c.sibling).name.removeprefix("rainbow_").removeprefix("pyabf_").removeprefix("spc_")
            sdir = fdir / "sibling"
            sdir.mkdir(exist_ok=True)
            shutil.copyfile(raw / c.sibling, sdir / sname)
            entry["sibling"] = f"files/{c.id}/sibling/{sname}"
            entry["sibling_sha256"] = sha256(sdir / sname)
        manifest.append(entry)
        (HERE / "observed" / f"{c.id}.json").write_text(
            json.dumps({"hints": c.hints, "checks": c.checks}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        if c.series or c.fields:
            (HERE / "reference" / f"{c.id}.json").write_text(
                json.dumps(
                    {
                        "fields": c.fields,
                        "series": sorted(c.series),
                        "sibling_fields": c.sibling_fields,
                        "sibling_series": sorted(c.sibling_series),
                    },
                    indent=2,
                    ensure_ascii=False,
                    default=str,
                )
                + "\n",
                encoding="utf-8",
            )
            arrays = {f"main/{k}": v for k, v in c.series.items()}
            arrays.update({f"sibling/{k}": v for k, v in c.sibling_series.items()})
            np.savez_compressed(HERE / "reference" / f"{c.id}.npz", **arrays)
    (HERE / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, required=True)
    args = ap.parse_args()
    cases = build(args.raw)
    write(cases, args.raw)
    for c in cases:
        print(f"{c.id:24s} {c.expect:14s} {len(c.checks)} checks")


if __name__ == "__main__":
    main()
