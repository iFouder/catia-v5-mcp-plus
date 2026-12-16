"""Tests for catia_batch: pre-validation, dry-run, stop/continue, no rollback."""

import pytest

from catia_mcp.batch import MAX_STEPS, run_batch


SCHEMAS = {
    "catia_new_part": {
        "type": "object",
        "properties": {"name": {"type": "string"}},
        "required": ["name"],
    },
    "catia_pad": {
        "type": "object",
        "properties": {"height": {"type": "number"}},
        "required": ["height"],
    },
    "catia_measure": {
        "type": "object",
        "properties": {"a": {"type": "string"}, "b": {"type": "string"}},
        "required": ["a", "b"],
    },
}


def make_dispatch(fail_on: set[str] | None = None):
    fail_on = fail_on or set()
    calls: list[tuple[str, dict]] = []

    def dispatch(tool: str, args: dict) -> dict:
        calls.append((tool, args))
        if tool in fail_on:
            return {
                "ok": False,
                "code": "COM_ERROR",
                "message": f"simulated failure in {tool}",
                "data": {},
                "effects": {"modified": True},
            }
        return {
            "ok": True,
            "code": "OK",
            "message": f"{tool} ok",
            "data": {"tool": tool},
            "effects": {"modified": True},
            "operation_id": f"op-{len(calls)}",
        }

    return dispatch, calls


def test_valid_batch_executes_in_order():
    dispatch, calls = make_dispatch()
    result = run_batch(
        [
            {"tool": "catia_new_part", "arguments": {"name": "Part1"}},
            {"tool": "catia_pad", "arguments": {"height": 10}},
        ],
        dispatch,
        SCHEMAS,
    )
    assert result["ok"] is True
    assert result["code"] == "BATCH_COMPLETED"
    assert [tool for tool, _ in calls] == ["catia_new_part", "catia_pad"]
    assert result["data"]["executed"] == 2
    assert result["data"]["remaining"] == 0
    assert result["data"]["steps"][0]["duration_ms"] >= 0


def test_dry_run_validates_but_does_not_execute():
    dispatch, calls = make_dispatch()
    result = run_batch(
        [{"tool": "catia_pad", "arguments": {"height": 5}}],
        dispatch,
        SCHEMAS,
        dry_run=True,
    )
    assert result["ok"] is True
    assert result["code"] == "BATCH_DRY_RUN"
    assert calls == []
    assert result["data"]["executed"] == 0
    assert result["data"]["steps"][0]["validated"] is True


def test_unknown_tool_rejects_before_any_execution():
    dispatch, calls = make_dispatch()
    result = run_batch(
        [
            {"tool": "catia_new_part", "arguments": {"name": "Part1"}},
            {"tool": "catia_paad", "arguments": {"height": 1}},
        ],
        dispatch,
        SCHEMAS,
    )
    assert result["ok"] is False
    assert result["code"] == "BATCH_INVALID_ARGUMENT"
    assert calls == []
    assert any("unknown tool" in p for p in result["data"]["problems"])
    assert any("did you mean" in p for p in result["data"]["problems"])


def test_missing_required_argument_rejects_before_execution():
    dispatch, calls = make_dispatch()
    result = run_batch(
        [{"tool": "catia_new_part", "arguments": {}}],
        dispatch,
        SCHEMAS,
    )
    assert result["ok"] is False
    assert result["code"] == "BATCH_INVALID_ARGUMENT"
    assert calls == []
    assert any("required" in p for p in result["data"]["problems"])


def test_unknown_argument_rejects_before_execution():
    dispatch, calls = make_dispatch()
    result = run_batch(
        [{"tool": "catia_pad", "arguments": {"height": 1, "hieght": 2}}],
        dispatch,
        SCHEMAS,
    )
    assert result["ok"] is False
    assert calls == []
    assert any("unknown argument 'hieght'" in p for p in result["data"]["problems"])
    assert any("did you mean 'height'" in p for p in result["data"]["problems"])


def test_wrong_type_rejects_before_execution():
    dispatch, calls = make_dispatch()
    result = run_batch(
        [{"tool": "catia_pad", "arguments": {"height": "10"}}],
        dispatch,
        SCHEMAS,
    )
    assert result["ok"] is False
    assert calls == []
    assert any("height" in p for p in result["data"]["problems"])


def test_stop_on_error_true_stops_and_reports_remaining():
    dispatch, calls = make_dispatch(fail_on={"catia_pad"})
    result = run_batch(
        [
            {"tool": "catia_new_part", "arguments": {"name": "Part1"}},
            {"tool": "catia_pad", "arguments": {"height": 10}},
            {"tool": "catia_measure", "arguments": {"a": "x", "b": "y"}},
        ],
        dispatch,
        SCHEMAS,
    )
    assert result["ok"] is False
    assert result["code"] == "BATCH_STEP_FAILED"
    assert [tool for tool, _ in calls] == ["catia_new_part", "catia_pad"]
    assert result["data"]["executed"] == 2
    assert result["data"]["remaining"] == 1
    assert result["data"]["stopped_early"] is True
    assert result["data"]["modified_any"] is True
    assert any("manual" in action for action in result["recovery"]["next_actions"])


def test_stop_on_error_false_continues_and_reports_all_failures():
    dispatch, calls = make_dispatch(fail_on={"catia_pad", "catia_measure"})
    result = run_batch(
        [
            {"tool": "catia_new_part", "arguments": {"name": "Part1"}},
            {"tool": "catia_pad", "arguments": {"height": 10}},
            {"tool": "catia_measure", "arguments": {"a": "x", "b": "y"}},
        ],
        dispatch,
        SCHEMAS,
        stop_on_error=False,
    )
    assert result["ok"] is False
    assert result["code"] == "BATCH_STEP_FAILED"
    assert len(calls) == 3
    assert result["data"]["executed"] == 3
    assert result["data"]["failed"] == 2
    assert result["data"]["stopped_early"] is False


def test_batch_cannot_contain_session_or_batch_tools():
    dispatch, calls = make_dispatch()
    for tool in ("catia_batch", "catia_connect", "catia_disconnect"):
        result = run_batch([{"tool": tool, "arguments": {}}], dispatch, SCHEMAS)
        assert result["ok"] is False
        assert result["code"] == "BATCH_INVALID_ARGUMENT"
        assert calls == []


def test_too_many_steps_rejected():
    dispatch, calls = make_dispatch()
    steps = [{"tool": "catia_new_part", "arguments": {"name": "P"}} for _ in range(3)]
    result = run_batch(steps, dispatch, SCHEMAS, max_steps=2)
    assert result["ok"] is False
    assert calls == []
    assert any("too many steps" in p for p in result["data"]["problems"])


def test_args_alias_and_dispatch_exception_are_contained():
    dispatch, calls = make_dispatch()

    def explode(tool: str, args: dict) -> dict:
        calls.append((tool, args))
        raise RuntimeError("COM exploded")

    result = run_batch(
        [{"tool": "catia_new_part", "args": {"name": "Part1"}}],
        explode,
        SCHEMAS,
        stop_on_error=False,
    )
    assert result["ok"] is False
    assert result["data"]["failed"] == 1
    assert result["data"]["steps"][0]["code"] == "COM_ERROR"


def test_max_steps_constant_is_public():
    assert MAX_STEPS == 200
