"""Download the 48 records of the MIT-BIH Arrhythmia Database (PhysioNet, ODC-By 1.0) for the folder decode.

python -m eval.fetch_mitdb data/mitdb
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

RECORDS = (
    "100 101 102 103 104 105 106 107 108 109 111 112 113 114 115 116 117 118 119 121 122 123 124 200 201 202 203 "
    "205 207 208 209 210 212 213 214 215 217 219 220 221 222 223 228 230 231 232 233 234"
).split()
BASE = "https://physionet.org/files/mitdb/1.0.0/"


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "data/mitdb")
    out.mkdir(parents=True, exist_ok=True)
    for r in RECORDS:
        for ext in (".dat", ".hea"):
            target = out / f"{r}{ext}"
            if not target.exists():
                urllib.request.urlretrieve(BASE + r + ext, target)
    print(f"{len(RECORDS)} records in {out}")


if __name__ == "__main__":
    main()
