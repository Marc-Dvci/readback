"""The case set and its scoring: the files are intact and the scorer counts every hidden value."""

import hashlib
import json
from pathlib import Path

import pytest

from app.sandbox import run_reader
from eval.score import CASES, load_reference, match_series, score_file
from tests.helpers import FID, FID_READER, FID_SIBLING, RAW_READER

pytestmark = pytest.mark.timeout(120)
MANIFEST = json.loads((CASES / "manifest.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", MANIFEST, ids=[c["id"] for c in MANIFEST])
def test_every_case_file_matches_its_recorded_hash(case: dict[str, str]) -> None:
    assert hashlib.sha256((CASES / case["file"]).read_bytes()).hexdigest() == case["sha256"]
    if "sibling" in case:
        assert hashlib.sha256((CASES / case["sibling"]).read_bytes()).hexdigest() == case["sibling_sha256"]


@pytest.mark.parametrize("case", MANIFEST, ids=[c["id"] for c in MANIFEST])
def test_every_case_has_checks_and_the_controls_expect_cannot_verify(case: dict[str, str]) -> None:
    obs = json.loads((CASES / "observed" / f"{case['id']}.json").read_text(encoding="utf-8"))
    assert obs["checks"]
    assert (case["expect"] == "cannot_verify") == case["id"].startswith("control-")


def test_the_right_reader_reproduces_every_hidden_value_and_the_sibling() -> None:
    _, main, sib = load_reference("chemstation-fid-2019")
    r = run_reader(FID_READER, [FID, FID_SIBLING])
    assert score_file(main, r.outputs[0]).fraction == 1.0
    assert score_file(sib, r.outputs[1]).fraction == 1.0


def test_an_unscaled_reader_scores_only_the_values_it_gets_right() -> None:
    _, main, _ = load_reference("chemstation-fid-2019")
    r = run_reader(RAW_READER, [FID])
    s = score_file(main, r.outputs[0])
    assert s.values == 20394 and s.matched < 100


def test_a_missing_output_scores_zero() -> None:
    _, main, _ = load_reference("chemstation-fid-2019")
    assert score_file(main, None).matched == 0


def test_axes_computed_from_a_known_rate_are_not_scored() -> None:
    _, main, _ = load_reference("mitbih-212")
    assert {s.name for s in score_file(main, None).series} == {"lead0", "lead1"}


def test_per_sweep_tables_are_joined_by_column_name(tmp_path: Path) -> None:
    import numpy as np

    from app.output import Column, ReaderOutput, Table

    ref = np.arange(6, dtype=float)
    out = ReaderOutput(tables=[Table(f"sweep{i}", [Column("pA", True, num=ref[i * 3 : i * 3 + 3])]) for i in range(2)])
    n, where = match_series(ref, out)
    assert n == 6 and where == "*.pA joined"


def test_long_tables_are_split_by_their_channel_column() -> None:
    import numpy as np

    from app.output import Column, ReaderOutput, Table

    ch0, ch1 = np.arange(5, dtype=float), np.arange(5, dtype=float) * 10
    channel = np.array([0, 1] * 5, dtype=float)
    value = np.ravel(np.column_stack([ch0, ch1]))
    out = ReaderOutput(tables=[Table("t", [Column("channel", True, num=channel), Column("v", True, num=value)])])
    assert match_series(ch1, out)[0] == 5


def test_a_reader_that_decodes_one_sweep_of_two_is_credited_with_that_sweep() -> None:
    import numpy as np

    from app.output import Column, ReaderOutput, Table

    ref = np.sin(np.arange(4000) / 50.0)
    out = ReaderOutput(tables=[Table("t", [Column("v", True, num=ref[2000:])])])
    assert match_series(ref, out)[0] == 2000


def test_a_reader_that_starts_a_few_rows_early_loses_only_those_rows() -> None:
    import numpy as np

    from app.output import Column, ReaderOutput, Table

    ref = np.cos(np.arange(3000) / 40.0) + 2
    shifted = np.concatenate([np.zeros(8), ref[:-8]])
    out = ReaderOutput(tables=[Table("t", [Column("v", True, num=shifted)])])
    assert match_series(ref, out)[0] == 2992


def test_a_reader_that_fails_the_value_kept_back_is_not_counted_as_verified() -> None:
    from eval.run_eval import attempt_verified

    shown_only = {"type": "attempt", "report": {"verified": True}, "held": {"count": 1, "ok": False}}
    both = {"type": "attempt", "report": {"verified": True}, "held": {"count": 1, "ok": True}}
    nothing_held = {"type": "attempt", "report": {"verified": True}, "held": {"count": 0, "ok": None}}
    assert not attempt_verified(shown_only) and attempt_verified(both) and attempt_verified(nothing_held)
