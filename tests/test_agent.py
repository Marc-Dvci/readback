"""The decode loop, driven by a scripted model on real case files."""

import json
from pathlib import Path

import pytest

from app.agent import (
    MAX_CONTEXT_CHARS,
    Budget,
    DecodeRun,
    coverage_text,
    first_message,
    locate_checks,
    parse_blocks,
    run_probe,
)
from app.checks import Check
from app.llm import Completion, LLMError, ScriptedLLM
from tests.helpers import FID, FID_READER, FID_SIBLING, NOISE, PROBE, RAW_READER, fenced

pytestmark = pytest.mark.timeout(120)
ROOT = Path(__file__).resolve().parents[1]


def case_checks(case_id: str) -> tuple[list[Check], list[str]]:
    obs = json.loads((ROOT / "cases" / "observed" / f"{case_id}.json").read_text(encoding="utf-8"))
    return [Check.from_dict(c) for c in obs["checks"]], obs["hints"]


def run(answers: list[str], path: Path = FID, case: str = "chemstation-fid-2019", **kw: object) -> DecodeRun:
    checks, hints = case_checks(case)
    events: list[dict[str, object]] = []
    kw.setdefault("ksy_turns", 0)
    kw.setdefault("think_tokens", 0)
    d = DecodeRun("test", path, checks, hints, ScriptedLLM(answers), emit=events.append, **kw)  # type: ignore[arg-type]
    d.run()
    return d


def kinds(d: DecodeRun) -> list[str]:
    return [str(e["type"]) for e in d.events]


# --- parsing the model's answer ------------------------------------------------------------------------------------


def test_parse_blocks_reads_python_and_probe_blocks() -> None:
    codes, probes, problems = parse_blocks(PROBE + "\n" + fenced(RAW_READER))
    assert len(codes) == 1 and "def read" in codes[0]
    assert probes == [{"hexdump": [[278, 16]], "find_text": ["Mustang"]}]
    assert problems == []


def test_parse_blocks_skips_drafts_inside_think_tags() -> None:
    text = "<think>maybe\n```python\ndef read(d): return {}\n```\n</think>\n" + fenced(RAW_READER)
    codes, _, _ = parse_blocks(text)
    assert len(codes) == 1 and "struct" in codes[0]


def test_parse_blocks_ignores_python_without_a_read_function() -> None:
    codes, _, _ = parse_blocks("```python\nprint('hi')\n```")
    assert codes == []


def test_parse_blocks_reports_a_probe_that_is_not_json() -> None:
    _, probes, problems = parse_blocks("```probe\n{hexdump: [0, 4]}\n```")
    assert probes == [] and "not valid JSON" in problems[0]


def test_a_probe_returns_hex_text_and_number_locations() -> None:
    data = FID.read_bytes()
    out = run_probe(data, {"hexdump": [["0x0", 16]], "find_text": ["Mustang"], "find_number": ["not a number"]})
    assert out.startswith("hexdump at 0x0, 16 bytes")
    assert "find_text 'Mustang': 0xc12 (utf16le)" in out
    assert "not a number" in out


def test_the_first_message_names_the_file_the_checks_and_where_values_are_stored() -> None:
    checks, hints = case_checks("chemstation-fid-2019")
    data = FID.read_bytes()
    msg = first_message(FID.name, data, checks, hints, locate_checks(data, checks))
    assert "Size: 87720 bytes" in msg
    assert "text 'Mustang ChemStation'" in msg and "at 0xc12 (utf16le)" in msg
    assert hints[0] in msg


def test_coverage_text_names_the_largest_unread_region() -> None:
    text = coverage_text([(0, 4), (0x1800, 0x2000)], 0x2000)
    assert "2052 of 8192" in text and "0x4-0x1800" in text


# --- whole runs ----------------------------------------------------------------------------------------------------


def test_a_correct_reader_is_verified_and_the_loop_stops() -> None:
    d = run([PROBE, fenced(RAW_READER), fenced(FID_READER), "never used"])
    assert d.state.verified
    assert d.state.turns == 3 and len(d.state.attempts) == 2
    assert d.state.best is not None and d.state.best.n == 2
    assert kinds(d)[0] == "start" and kinds(d)[-1] == "verdict"


def test_feedback_tells_the_model_which_checks_failed_and_why() -> None:
    d = run([fenced(RAW_READER), fenced(FID_READER)])
    llm = d.llm
    assert isinstance(llm, ScriptedLLM)
    feedback = llm.calls[1][-1]["content"]
    assert "Checks matched: 0 of 4" in feedback
    assert "NOT MATCHED: point (2.002, 81617.75)" in feedback
    assert "Largest unread: 0x0-0x1800" in feedback


def test_a_reader_that_writes_check_values_into_its_code_is_refused() -> None:
    cheat = RAW_READER.replace("return {", "_ = 'Mustang ChemStation'\n    return {")
    d = run([fenced(cheat), fenced(FID_READER)])
    first = next(e for e in d.events if e["type"] == "attempt")
    assert first["copied"] == ["Mustang ChemStation"] and not first["ok"]
    assert d.state.verified


def test_a_failing_reader_sends_the_error_back() -> None:
    d = run([fenced("def read(data):\n    return data[10**9]\n"), fenced(FID_READER)])
    llm = d.llm
    assert isinstance(llm, ScriptedLLM)
    assert "IndexError" in llm.calls[1][-1]["content"]
    assert d.state.verified


def test_an_answer_without_blocks_gets_a_reminder() -> None:
    d = run(["I think it is a ChemStation file.", fenced(FID_READER)])
    llm = d.llm
    assert isinstance(llm, ScriptedLLM)
    assert "No block found" in llm.calls[1][-1]["content"]


def test_random_bytes_never_verify() -> None:
    d = run([fenced(FID_READER), fenced(RAW_READER)], path=NOISE, case="control-noise", budget=Budget(60, 2))
    assert not d.state.verified
    verdict = d.events[-1]
    assert verdict["type"] == "verdict" and verdict["verified"] is False


def test_the_turn_limit_ends_the_run_with_the_best_attempt() -> None:
    d = run([fenced(RAW_READER)] * 3, budget=Budget(60, 2))
    assert not d.state.verified and d.state.turns == 2
    assert "time budget spent" in d.state.reason


def test_the_time_budget_ends_the_run() -> None:
    ticks = iter(range(0, 10_000, 50))
    d = run([fenced(RAW_READER)] * 50, budget=Budget(120, 50), clock=lambda: float(next(ticks)))
    assert not d.state.verified and d.state.turns < 10


def test_a_model_error_ends_the_run_with_the_reason() -> None:
    d = run([PROBE])
    assert not d.state.verified and d.state.reason.startswith("model error")
    assert "error" in kinds(d)


def test_another_file_of_the_format_must_decode_too() -> None:
    broken_on_sibling = FID_READER.replace("def read(data):", "def read(data):\n    assert len(data) == 87720")
    d = run([fenced(broken_on_sibling), fenced(FID_READER)], extra_files=[FID_SIBLING])
    first = next(e for e in d.events if e["type"] == "attempt")
    assert first["report"]["verified"] is False
    assert "fails on the user's other file" in first["report"]["issues"][0]
    assert d.state.verified


def test_long_conversations_are_compacted_around_the_best_reader() -> None:
    d = run([fenced(FID_READER)])
    big = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    big += [{"role": r, "content": "x" * (MAX_CONTEXT_CHARS // 8)} for r in ["assistant", "user"] * 6]
    compact = d._compact(big)
    assert len(compact) == 8 and "best reader so far" in compact[3]["content"]
    assert [m["role"] for m in compact] == [
        "system",
        "user",
        "assistant",
        "user",
        "assistant",
        "user",
        "assistant",
        "user",
    ]


def test_served_models_and_tokens_are_counted() -> None:
    class Named(ScriptedLLM):
        def complete(self, messages, on_text=None, think=0):  # type: ignore[no-untyped-def]
            c = super().complete(messages, on_text, think)
            return Completion(
                c.text, "accounts/fireworks/models/deepseek-v4p1-flash", completion_tokens=100, ttft=0.1, seconds=0.2
            )

    checks, hints = case_checks("chemstation-fid-2019")
    d = DecodeRun("t", FID, checks, hints, Named([fenced(FID_READER)]), ksy_turns=0)
    st = d.run()
    assert st.served_models == {"accounts/fireworks/models/deepseek-v4p1-flash": 1}
    assert st.completion_tokens == 100
    model_event = next(e for e in d.events if e["type"] == "model")
    assert model_event["tps"] == 1000.0


def test_scripted_llm_raises_when_it_runs_out() -> None:
    with pytest.raises(LLMError):
        ScriptedLLM([]).complete([{"role": "user", "content": "x"}])


KSY = (ROOT / "tests" / "fid.ksy").read_text(encoding="utf-8")


def test_after_a_verified_reader_the_ksy_is_compiled_and_checked() -> None:
    broken = "meta:\n  id: x\nseq:\n  - id: a\n    type: u9\n"
    d = run([fenced(FID_READER), f"```yaml\n{broken}```", f"Fixed.\n```yaml\n{KSY}```"], ksy_turns=3)
    ksy_events = [e for e in d.events if e["type"] == "ksy"]
    assert [e["stage"] for e in ksy_events] == ["compile", "checked"]
    assert ksy_events[1]["agreement"] == 1.0
    assert any(s[2] == "method.text" for s in ksy_events[1]["spans"])
    assert d.state.ksy == KSY
    assert kinds(d)[-1] == "ksy_done"


def test_the_ksy_step_does_not_count_against_the_decode() -> None:
    d = run([fenced(FID_READER), "no spec", f"```yaml\n{KSY}```"], ksy_turns=3)
    verdict = next(e for e in d.events if e["type"] == "verdict")
    assert verdict["turns"] == 1 and d.state.ksy == KSY


def test_a_script_runs_on_the_bytes_and_its_output_comes_back() -> None:
    script = "```script\nimport struct\nprint(struct.unpack_from('<3d', data, 0x1800))\n```"
    d = run([script, fenced(FID_READER)])
    ev = next(e for e in d.events if e["type"] == "script")
    assert ev["ok"] and ev["output"].startswith("(108074.0, 108109.0, 108106.0)")
    llm = d.llm
    assert isinstance(llm, ScriptedLLM)
    assert "Script output:\n(108074.0" in llm.calls[1][-1]["content"]
    assert d.state.scripts == 1 and d.state.verified


def test_python_without_a_read_function_runs_as_a_script() -> None:
    d = run(["```python\nprint(len(data))\n```", fenced(FID_READER)])
    assert next(e for e in d.events if e["type"] == "script")["output"] == "87720"


def test_a_failing_script_reports_its_error() -> None:
    d = run(["```script\nprint(data[10**9])\n```", fenced(FID_READER)])
    ev = next(e for e in d.events if e["type"] == "script")
    assert not ev["ok"] and "IndexError" in ev["error"]


def test_a_repeated_probe_is_dropped_and_the_next_turn_thinks() -> None:
    d = run([PROBE, PROBE, fenced(FID_READER)], think_tokens=4000)
    assert sum(e["type"] == "probe" for e in d.events) == 1
    llm = d.llm
    assert isinstance(llm, ScriptedLLM)
    assert "You repeated an earlier step" in llm.calls[2][-1]["content"]
    assert PROBE not in [m["content"] for m in llm.calls[2] if m["role"] == "assistant"][1:]
    assert llm.thinks == [0, 4000, 4000]
    assert d.state.verified


def test_without_a_think_budget_no_turn_thinks() -> None:
    d = run([PROBE, fenced(RAW_READER), fenced(FID_READER)], think_tokens=0)
    llm = d.llm
    assert isinstance(llm, ScriptedLLM) and llm.thinks == [0, 0, 0]


def test_a_worse_reader_gets_the_best_reader_back() -> None:
    worse = "def read(data):\n    return {'tables': {'t': [[1, 2], [3, 4]]}}\n"
    partial = FID_READER.replace('"instrument": text(data, 0xC11)', '"instrument": "x"')
    d = run([fenced(partial), fenced(worse), fenced(FID_READER)])
    llm = d.llm
    assert isinstance(llm, ScriptedLLM)
    assert "This reader is worse than reader 1" in llm.calls[2][-1]["content"]
    assert d.state.verified


def test_decode_view_shows_typed_values_with_offsets() -> None:
    from app.agent import decode_view

    out = decode_view(FID.read_bytes(), ["0x1800", "f8le", 2])
    assert out.startswith("decode at 0x1800 as f8le, 2 values") and "0x1808: 108109" in out
    assert "give [offset, type, count]" in decode_view(b"", ["0", "f16", 2])


def test_a_solved_scale_is_traced_to_the_number_the_file_stores() -> None:
    unscaled = FID_READER.replace("v * scale", "v")
    d = run([fenced(unscaled), fenced(FID_READER)])
    llm = d.llm
    assert isinstance(llm, ScriptedLLM)
    note = llm.calls[1][-1]["content"]
    assert "same factor, 0.000130" in note
    assert "is stored as 0.00013020833 (f8be at 0x127c)" in note


def test_racing_lanes_stop_when_one_verifies_and_the_winner_writes_the_ksy() -> None:
    checks, hints = case_checks("chemstation-fid-2019")
    slow = ScriptedLLM([fenced(RAW_READER)] * 3, name="lane0")
    fast = ScriptedLLM([fenced(FID_READER), f"```yaml\n{KSY}```"], name="lane1")
    events: list[dict[str, object]] = []
    d = DecodeRun(
        "race",
        FID,
        checks,
        hints,
        slow,
        Budget(60, 10),
        emit=events.append,
        lanes=2,
        lane_llms=[slow, fast],
        ksy_turns=2,
        think_tokens=0,
    )
    st = d.run()
    verdict = next(e for e in events if e["type"] == "verdict")
    assert st.verified and verdict["winner_lane"] == 1 and verdict["lanes"] == 2
    attempts = [e for e in events if e["type"] == "attempt"]
    assert len({e["k"] for e in attempts}) == len(attempts)
    assert {e["lane"] for e in attempts} <= {0, 1}
    assert st.ksy == KSY and fast.answers == []


def test_a_race_with_no_winner_keeps_the_best_attempt_of_any_lane() -> None:
    checks, hints = case_checks("chemstation-fid-2019")
    partial = FID_READER.replace('"instrument": text(data, 0xC11)', '"instrument": "x"')
    a = ScriptedLLM([fenced(RAW_READER)], name="a")
    b = ScriptedLLM([fenced(partial)], name="b")
    d = DecodeRun("race", FID, checks, hints, a, Budget(60, 5), lanes=2, lane_llms=[a, b], ksy_turns=0, think_tokens=0)
    st = d.run()
    assert not st.verified and st.best is not None and st.best.report is not None
    assert st.best.report.matched == 3


def test_blind_mode_hides_the_file_name_and_the_hints() -> None:
    checks, hints = case_checks("chemstation-fid-2019")
    llm = ScriptedLLM([fenced(FID_READER)])
    DecodeRun("blind", FID, checks, hints, llm, Budget(60, 5), ksy_turns=0, think_tokens=0, blind=True).run()
    opening = llm.calls[0][1]["content"]
    assert "File: file" in opening and FID.name not in opening and hints[0] not in opening


def test_one_value_is_kept_back_and_the_model_never_sees_it() -> None:
    from app.agent import split_holdout

    checks, hints = case_checks("chemstation-fid-2019")
    visible, held = split_holdout(checks)
    assert len(held) == 1 and held[0].kind == "point" and held[0] not in visible
    llm = ScriptedLLM([fenced(FID_READER)])
    d = DecodeRun("t", FID, checks, hints, llm, Budget(60, 5), ksy_turns=0, think_tokens=0)
    assert d.run().verified
    opening = llm.calls[0][1]["content"]
    assert held[0].y not in opening and visible[-1].y in opening
    verdict = d.events[-1]
    assert verdict["matched"] == 5 and verdict["total"] == 5


def test_a_reader_that_fits_the_shown_values_fails_the_kept_back_one() -> None:
    checks, hints = case_checks("chemstation-fid-2019")
    _, held = __import__("app.agent", fromlist=["split_holdout"]).split_holdout(checks)
    # A reader that shifts every value after the last shown readout matches what the model saw, not the file.
    shifted = FID_READER.replace(
        "rows = [[(t0 + i * step) / 60000.0, v * scale] for i, v in enumerate(vals)]",
        "rows = [[(t0 + i * step) / 60000.0, v * scale + (1.0 if (t0 + i * step) / 60000.0 > 5 else 0)] "
        "for i, v in enumerate(vals)]",
    )
    llm = ScriptedLLM([fenced(shifted), fenced(FID_READER)])
    d = DecodeRun("t", FID, checks, hints, llm, Budget(60, 5), ksy_turns=0, think_tokens=0)
    st = d.run()
    first = next(e for e in d.events if e["type"] == "attempt")
    assert first["report"]["verified"] is True and first["held"] == {"count": 1, "ok": False}
    assert "kept back from you" in llm.calls[1][-1]["content"]
    assert st.verified and float(held[0].x) > 5


def test_a_spec_in_an_untagged_block_is_read() -> None:
    d = run([fenced(FID_READER), f"Here it is.\n```\n{KSY}```"], ksy_turns=1)
    assert d.state.ksy == KSY


def test_a_spec_that_runs_past_the_end_says_which_field_and_where() -> None:
    spec = (
        "meta:\n  id: t\n  endian: le\nseq:\n  - id: head\n    size: 0x1800\n"
        "  - id: samples\n    type: f8\n    repeat: expr\n    repeat-expr: 100000\n"
    )
    d = run([fenced(FID_READER), f"```yaml\n{spec}```"], ksy_turns=1)
    ev = next(e for e in d.events if e["type"] == "ksy")
    assert ev["stage"] == "parse"
    assert "field samples, which starts at 0x1800 in its stream, after 10197 items" in ev["error"]
    assert "The file is 87720 bytes" in ev["error"]


def test_a_spec_that_misses_the_samples_says_where_the_reader_reads_them() -> None:
    spec = KSY.replace(
        "pos: 0x1800\n    type: f8le\n    repeat: eos",
        "pos: 0x1800\n    type: f8le\n    repeat: expr\n    repeat-expr: 2000000",
    )
    d = run([fenced(FID_READER), f"```yaml\n{spec}```"], ksy_turns=1)
    ev = next(e for e in d.events if e["type"] == "ksy")
    assert ev["stage"] == "coverage"
    assert "The reader reads bytes" in ev["error"]
    assert "The largest part the .ksy does not describe: 0x1800-0x156a8" in ev["error"]
    assert "Instances that failed to read: samples:" in ev["error"]
