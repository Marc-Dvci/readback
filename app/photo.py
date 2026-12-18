"""Read the values a user can still see from a photo of a printed report or of the old program's screen.

The model transcribes; code keeps only well-formed checks, and the user confirms them before any decode runs.
"""

from __future__ import annotations

import base64
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from .checks import Check
from .llm import Endpoint

PROMPT = """This image shows what a user can still see of a data file that no software opens anymore: a printed \
report, a photo of the old program's screen, or handwritten notes.

List the values that the data file itself should contain, so a reader of the file can be checked against them. \
Answer with JSON only, in this shape:
{"checks": [
  {"kind": "text", "value": "DD-ALK6B.M", "note": "method name"},
  {"kind": "number", "value": "254", "note": "wavelength, nm"},
  {"kind": "point", "x": "6.049", "y": "820.383", "note": "retention time (min) and signal (mAU)"},
  {"kind": "row", "values": ["Fiji", "Oceania", "889953"], "note": "one table row"},
  {"kind": "count", "value": "177", "note": "number of records"}
 ],
 "hints": ["facts that help but are not values in the file, such as the sampling rate or the instrument"]}

Rules: copy every number exactly as printed, with all its digits and its sign, and without units (put units in \
note). Use a point as decimal separator; when a comma separates two settings (such as "Sig=254,10"), list each \
number on its own. A "point" is an axis value and the reading at it, from a cursor readout or a table of the signal. \
Leave out the file's own name, page numbers, file paths, page headers, words like on/off, and anything you cannot \
read clearly."""

MAX_CHECKS = 20
MIME = {"image/png", "image/jpeg", "image/webp", "image/gif"}


@dataclass
class Extraction:
    checks: list[dict[str, Any]] = field(default_factory=list)
    hints: list[str] = field(default_factory=list)
    dropped: int = 0
    model: str = ""
    seconds: float = 0.0


_JSON = re.compile(r"\{.*\}", re.DOTALL)


def parse_extraction(text: str) -> Extraction:
    """Keep the checks that parse as checks; count the rest."""
    m = _JSON.search(text or "")
    if not m:
        return Extraction()
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return Extraction()
    out = Extraction()
    for item in list(data.get("checks", []))[: MAX_CHECKS * 2]:
        if not isinstance(item, dict):
            out.dropped += 1
            continue
        try:
            c = Check.from_dict(item)
        except (ValueError, KeyError, TypeError):
            out.dropped += 1
            continue
        if len(out.checks) < MAX_CHECKS:
            out.checks.append(c.to_dict())
    out.hints = [str(h)[:200] for h in list(data.get("hints", []))[:6] if str(h).strip()]
    return out


def extract(image: bytes, mime: str, endpoint: Endpoint) -> Extraction:
    from openai import OpenAI

    client = OpenAI(api_key=endpoint.api_key, base_url=endpoint.base_url, timeout=120, max_retries=1)
    url = f"data:{mime};base64," + base64.b64encode(image).decode("ascii")
    started = time.perf_counter()
    r = client.chat.completions.create(
        model=endpoint.model,
        max_tokens=2000,
        temperature=0,
        response_format={"type": "json_object"},
        extra_body={"reasoning_effort": "none"},
        messages=[
            {
                "role": "user",
                "content": [{"type": "text", "text": PROMPT}, {"type": "image_url", "image_url": {"url": url}}],
            }
        ],
    )
    out = parse_extraction(r.choices[0].message.content or "")
    out.model = r.model or endpoint.model
    out.seconds = round(time.perf_counter() - started, 2)
    return out
