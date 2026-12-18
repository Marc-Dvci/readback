"""The rules that decide a verdict: every check kind, its precision, and the structure checks."""

import numpy as np
import pytest

from app.checks import Check, Printed, compare, copied_values, match, parse_date
from app.output import Column, ReaderOutput, Table


def signal(x: list[float], y: list[float], name: str = "signal") -> Table:
    return Table(name, [Column("time", True, num=np.array(x, float)), Column("value", True, num=np.array(y, float))])


def out(*tables: Table, **fields: object) -> ReaderOutput:
    return ReaderOutput(fields=dict(fields), tables=list(tables))  # type: ignore[arg-type]


# --- printed precision ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "inside", "outside"),
    [
        ("820.383", 820.3834, 820.3840),
        ("254", 254.4, 254.6),
        ("-0.3950", -0.39504, -0.39506),
        ("1,284.6", 1284.64, 1284.66),
    ],
)
def test_a_printed_number_matches_within_half_its_last_digit(text: str, inside: float, outside: float) -> None:
    p = Printed.parse(text)
    assert p.matches(inside)
    assert not p.matches(outside)


@pytest.mark.parametrize("text", ["abc", "", "nan", "inf"])
def test_a_printed_number_must_be_a_finite_number(text: str) -> None:
    with pytest.raises(ValueError):
        Printed.parse(text)


# --- building checks -----------------------------------------------------------------------------------------------


def test_check_from_dict_round_trips() -> None:
    d = {"kind": "point", "x": "1.5", "y": "2.25", "note": "cursor"}
    assert Check.from_dict(d).to_dict() == d


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "colour", "value": "red"},
        {"kind": "point", "x": "a", "y": "1"},
        {"kind": "row", "values": ["only one"]},
        {"kind": "count", "value": "3.5"},
        {"kind": "number", "value": ""},
    ],
)
def test_malformed_checks_are_refused(bad: dict[str, object]) -> None:
    with pytest.raises((ValueError, KeyError)):
        Check.from_dict(bad)


# --- matchers ------------------------------------------------------------------------------------------------------


def test_text_matches_a_field_ignoring_case_and_spacing() -> None:
    r = match(Check("text", value="DD-ALK6B.M"), out(method="  dd-alk6b.m  "))
    assert r.matched and "method" in r.where


def test_text_matches_a_string_cell_or_a_column_name() -> None:
    t = Table("t", [Column("SOVEREIGNT", False, text=["Fiji", "Bhutan"])])
    assert match(Check("text", value="Bhutan"), out(t)).matched
    assert match(Check("text", value="sovereignt"), out(t)).matched


def test_text_matches_the_same_date_written_another_way() -> None:
    r = match(Check("text", value="17-Jun-06, 15:40:38"), out(acquired="2006-06-17T15:40:38"))
    assert r.matched


def test_text_that_is_absent_is_not_matched_and_lists_what_was_decoded() -> None:
    r = match(Check("text", value="Mustang"), out(method="DD-ALK6B.M"))
    assert not r.matched and "DD-ALK6B.M" in r.hint


def test_number_matches_a_numeric_field_or_a_number_inside_text() -> None:
    assert match(Check("number", value="254"), out(wavelength=254.0)).matched
    assert match(Check("number", value="254"), out(signal="DAD A, Sig=254,10")).matched


def test_a_wrong_number_reports_the_closest_and_the_ratio() -> None:
    r = match(Check("number", value="20000"), out(rate=10000))
    assert not r.matched and "ratio 2" in r.hint


def test_a_point_needs_both_values_in_one_row() -> None:
    t = signal([0.0, 0.1, 0.2], [5.0, 6.0, 7.0])
    assert match(Check("point", x="0.1", y="6.0"), out(t)).matched
    assert not match(Check("point", x="0.1", y="7.0"), out(t)).matched


def test_a_point_with_the_right_x_reports_the_ratio_to_the_decoded_y() -> None:
    t = signal([0.0, 0.1, 0.2], [5.0, 3.0, 1.0])
    r = match(Check("point", x="0.1", y="6.0"), out(t))
    assert not r.matched and "Expected / decoded: value: 2" in r.hint


def test_an_x_found_only_among_the_values_is_not_taken_for_an_axis() -> None:
    t = signal([0.0, 1.0, 2.0, 3.0], [0.1, 9.0, 0.3, 7.0])
    r = match(Check("point", x="5.5", y="5.0"), out(t))
    assert not r.matched and "outside the axis column 'time'" in r.hint and "from 0 to 3" in r.hint


def test_a_table_without_an_axis_is_told_to_add_one() -> None:
    t = Table("t", [Column("a", True, num=np.array([3.0, 1.0, 2.0, 1.0]))])
    r = match(Check("point", x="1.5", y="2.0"), out(t))
    assert "no column rises or falls steadily" in r.hint


def test_a_point_with_the_right_y_on_the_wrong_axis_says_so() -> None:
    t = signal([0.0, 1.0, 2.0], [5.0, 6.0, 7.0])
    r = match(Check("point", x="0.1", y="6.0"), out(t))
    assert not r.matched and "where the axis says time=1" in r.hint and "decoded / expected = 10" in r.hint


def test_a_row_matches_text_and_numbers_together() -> None:
    t = Table(
        "countries",
        [
            Column("name", False, text=["Fiji", "Bhutan"]),
            Column("continent", False, text=["Oceania", "Asia"]),
            Column("pop", True, num=np.array([889953.0, 763092.0])),
        ],
    )
    assert match(Check("row", values=("Bhutan", "Asia", "763092")), out(t)).matched
    r = match(Check("row", values=("Bhutan", "Oceania", "763092")), out(t))
    assert not r.matched and "never all in one row" in r.hint


def test_count_matches_a_table_with_that_many_rows() -> None:
    t = signal([0, 1, 2], [0, 0, 0])
    assert match(Check("count", value="3"), out(t)).matched
    assert not match(Check("count", value="4"), out(t)).matched


# --- the verdict ---------------------------------------------------------------------------------------------------


def test_verified_needs_every_check_and_no_structure_problem() -> None:
    t = signal([0.0, 0.1, 0.2, 0.3], [5.0, 6.0, 7.0, 8.0])
    report = compare([Check("point", x="0.1", y="6.0"), Check("point", x="0.3", y="8.0")], out(t))
    assert report.verified and report.matched == 2


def test_an_empty_output_is_never_verified() -> None:
    report = compare([Check("count", value="0")], ReaderOutput())
    assert not report.verified
    assert "no fields and no table rows" in report.issues[0]


def test_an_axis_that_jumps_around_is_a_structure_problem() -> None:
    t = signal([0.0, 5.0, 0.1, 9.0, 0.2, 7.0], [1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    report = compare([Check("point", x="0.1", y="3.0")], out(t))
    assert report.matched == 1 and not report.verified
    assert "does not rise or fall steadily" in report.issues[0]


def test_an_axis_that_restarts_each_sweep_is_accepted() -> None:
    x = [i / 10 for i in range(20)] * 3
    t = signal(x, list(range(60)))
    assert compare([Check("point", x="0.2", y="22")], out(t)).verified


def test_a_column_of_mostly_missing_numbers_is_a_structure_problem() -> None:
    y = [np.nan] * 10 + [1.0]
    report = compare([Check("count", value="11")], out(signal(list(range(11)), y)))
    assert any("not finite" in i for i in report.issues)


def test_report_text_lists_every_check() -> None:
    report = compare([Check("number", value="7")], out(n=7))
    text = report.to_text()
    assert "Checks matched: 1 of 1" in text and "MATCHED: number '7'" in text


# --- values written into the code ----------------------------------------------------------------------------------


def test_check_values_written_into_the_code_are_found() -> None:
    checks = [Check("point", x="6.049", y="820.383"), Check("text", value="DD-ALK6B.M")]
    code = "def read(d):\n    return {'fields': {'m': 'DD-ALK6B.M'}, 'tables': {'t': [[6.049, 820.383]]}}"
    assert {"6.049", "820.383", "DD-ALK6B.M"} <= set(copied_values(code, checks))


def test_common_constants_in_the_code_are_not_counted_as_copies() -> None:
    checks = [Check("number", value="256"), Check("count", value="10"), Check("number", value="20000")]
    code = "def read(d):\n    n = 256 + 10\n    return {'x': 20000}"
    assert copied_values(code, checks) == ["20000"]


def test_code_that_does_not_parse_has_no_copies() -> None:
    assert copied_values("def read(:", [Check("number", value="1234")]) == []


@pytest.mark.parametrize("text", ["17-Jun-06, 15:40:38", "2006-06-17T15:40:38", "17 Jun 2006"])
def test_dates_in_the_usual_instrument_formats_parse(text: str) -> None:
    d = parse_date(text)
    assert d is not None and (d.year, d.month, d.day) == (2006, 6, 17)


def test_points_that_share_one_factor_say_which_scale_to_apply() -> None:
    t = signal([0.0, 0.1, 0.2, 0.3], [10.0, 20.0, 30.0, 40.0])
    report = compare([Check("point", x="0.1", y="2.0"), Check("point", x="0.3", y="4.0")], out(t))
    assert any("same factor, 0.1" in n for n in report.ratio_notes())


def test_points_that_disagree_on_the_factor_point_at_the_wrong_type() -> None:
    t = signal([0.0, 0.1, 0.2, 0.3], [10.0, 20.0, 30.0, 40.0])
    checks = [Check("point", x="0.1", y="5.0"), Check("point", x="0.2", y="900"), Check("point", x="0.3", y="40.5")]
    notes = compare(checks, out(t)).ratio_notes()
    assert any("disagree on the factor" in n and "fit no line" in n for n in notes)


def test_points_on_a_line_give_the_scale_and_the_offset() -> None:
    t = signal([0.0, 0.1, 0.2, 0.3], [10.0, 20.0, 30.0, 40.0])
    checks = [Check("point", x="0.1", y="45.0"), Check("point", x="0.2", y="65.0"), Check("point", x="0.3", y="85.0")]
    findings = compare(checks, out(t)).findings()
    line = next(f for f in findings if f.kind == "linear")
    assert abs(line.a - 2.0) < 1e-9 and abs(line.b - 5.0) < 1e-9


def test_where_the_values_sit_gives_the_axis() -> None:
    t = Table("t", [Column("v", True, num=np.array([3.0, 7.0, 1.0, 9.0, 4.0, 8.0]))])
    checks = [Check("point", x="1.25", y="7.0"), Check("point", x="1.75", y="9.0"), Check("point", x="2.25", y="8.0")]
    axis = next(f for f in compare(checks, out(t)).findings() if f.kind == "axis")
    assert abs(axis.a - 0.25) < 1e-9 and abs(axis.b - 1.0) < 1e-9


def test_points_that_share_one_offset_say_so() -> None:
    t = signal([0.0, 0.1, 0.2, 0.3], [10.0, 20.0, 30.0, 40.0])
    report = compare([Check("point", x="0.1", y="25"), Check("point", x="0.3", y="45")], out(t))
    assert any("same offset, 5" in n for n in report.ratio_notes())


def test_a_value_a_few_rows_away_says_the_axis_is_shifted() -> None:
    t = signal([0.0, 0.1, 0.2, 0.3, 0.4], [10.0, 20.0, 30.0, 40.0, 50.0])
    r = match(Check("point", x="0.1", y="40.0"), out(t))
    assert not r.matched and "2 rows later: shift the axis" in r.hint


@pytest.mark.parametrize(
    "literal",
    [
        'bytes.fromhex("b4a74a96e5393b8e067528005ec47108bd2261")',
        'b"\\xb4\\xa7\\x4a\\x96\\xe5\\x39\\x3b\\x8e\\x06\\x75\\x28\\x00"',
        '"QUJDREVGR0hJSktMTU5PUFFSU1RVVldY"',
    ],
)
def test_long_opaque_constants_are_refused(literal: str) -> None:
    code = f"KEY = {literal}\ndef read(d):\n    return {{}}"
    assert copied_values(code, [Check("number", value="7")])


def test_a_readable_signature_is_allowed() -> None:
    code = 'MAGIC = b"GC DATA FILE"\ndef read(d):\n    return {"ok": d.startswith(MAGIC)}'
    assert copied_values(code, [Check("number", value="7")]) == []


def test_an_x_between_rows_says_the_step_is_wrong() -> None:
    t = signal([0.0, 0.5, 1.0, 1.5], [1.0, 2.0, 3.0, 4.0])
    r = match(Check("point", x="0.70", y="9"), out(t))
    assert "the step is 0.5 over 4 rows" in r.hint


def test_photo_extraction_keeps_only_well_formed_checks() -> None:
    from app.photo import parse_extraction

    ex = parse_extraction('Here: {"checks": [{"kind": "number", "value": "254"}, {"kind": "colour"}], "hints": []}')
    assert ex.checks == [{"kind": "number", "note": "", "value": "254"}] and ex.dropped == 1
    assert parse_extraction("no json here").checks == []


@pytest.mark.parametrize(
    ("literal", "refused"),
    [("1640.08", True), ("0.023631", True), ("4.98", False), ("60000.0", False), ("273.15", False), ("1e-05", False)],
)
def test_fitted_numbers_with_five_or_more_digits_are_refused(literal: str, refused: bool) -> None:
    code = f"def read(d):\n    return {{'x': {literal}}}"
    assert bool(copied_values(code, [Check("number", value="7")])) is refused


def _wave(n: int, phase: float = 0.0) -> np.ndarray:
    t = np.arange(n) / 360
    return np.round(np.sin(2 * np.pi * 1.2 * t + phase) + 0.3 * np.sin(2 * np.pi * 7 * t), 3)


def test_two_channels_stored_row_after_row_are_refused_even_when_every_point_matches() -> None:
    lead0, lead1 = _wave(2000), _wave(2000, 2.0) - 0.5
    value = np.ravel(np.column_stack([lead0, lead1]))
    time = np.arange(len(value)) / 720
    out = ReaderOutput(tables=[Table("signal", [Column("time_s", True, num=time), Column("mv", True, num=value)])])
    checks = [Check.from_dict({"kind": "point", "x": f"{i / 360:.3f}", "y": f"{lead0[i]:.3f}"}) for i in (100, 900)]
    report = compare(checks, out)
    assert report.matched == 2 and not report.verified
    assert any("2 channels stored row after row" in i and "every second row" in i for i in report.issues)


def test_a_long_table_with_a_channel_column_is_fine() -> None:
    lead0, lead1 = _wave(2000), _wave(2000, 2.0) - 0.5
    value = np.ravel(np.column_stack([lead0, lead1]))
    time = np.repeat(np.arange(2000) / 360, 2)
    channel = np.tile([0.0, 1.0], 2000)
    cols = [Column("time_s", True, num=time), Column("channel", True, num=channel), Column("mv", True, num=value)]
    out = ReaderOutput(tables=[Table("signal", cols)])
    checks = [Check.from_dict({"kind": "point", "x": f"{i / 360:.3f}", "y": f"{lead0[i]:.3f}"}) for i in (100, 900)]
    assert compare(checks, out).verified


def test_one_smooth_channel_is_not_taken_for_two() -> None:
    lead0 = _wave(4000)
    out = ReaderOutput(
        tables=[Table("signal", [Column("time_s", True, num=np.arange(4000) / 360), Column("mv", True, num=lead0)])]
    )
    checks = [Check.from_dict({"kind": "point", "x": f"{i / 360:.3f}", "y": f"{lead0[i]:.3f}"}) for i in (100, 900)]
    assert compare(checks, out).verified
