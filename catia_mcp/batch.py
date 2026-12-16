"""Batch execution: many CATIA tool calls in one MCP round trip.

Design rules (deliberately conservative):

* Every step is schema-validated **before** the first step runs.  A typo in
  step 31 cannot leave the model half-modified because of a typo in step 31.
* Steps run sequentially on the caller's single-CATIA thread; this module does
  not open its own COM connection or spawn threads.
* ``catia_batch`` is not nestable, and connect/disconnect are not allowed
  inside a batch (the session lifecycle belongs to the client).
* No rollback is claimed.  If a step fails, later steps are skipped (by
  default) and the report says exactly which steps ran; the caller must decide
  about manual recovery.  This matches the rest of the server, whose result
  envelope exposes ``recovery.rollback_supported: false``.

The pure functions in this module are unit-tested without CATIA.
"""

from __future__ import annotations

import difflib
import json
import time
from typing import Any, Callable

from catia_mcp.results import operation_result

MAX_STEPS = 200
NOT_BATCHABLE = frozenset({"catia_batch", "catia_connect", "catia_disconnect"})


def _short(text: str, limit: int = 1200) -> str:
    text = str(text)
    return text if len(text) <= limit else text[:limit] + f"... [+{len(text) - limit} chars]"


def _output_summary(result: dict[str, Any]) -> str:
    message = result.get("message")
    if isinstance(message, str) and message:
        return _short(message)
    try:
        return _short(json.dumps(result, ensure_ascii=False, default=str))
    except Exception:
        return _short(str(result))


def _validate_step(
    tool: str,
    args: dict[str, Any],
    schemas: dict[str, dict[str, Any]],
) -> list[str]:
    from jsonschema import Draft202012Validator, ValidationError

    schema = schemas.get(tool)
    if schema is None:
        close = difflib.get_close_matches(tool, list(schemas), n=3)
        hint = f" (did you mean {', '.join(close)}?)" if close else ""
        return [f"unknown tool '{tool}'{hint}"]

    problems: list[str] = []
    try:
        Draft202012Validator(schema).validate(args)
    except ValidationError as error:
        where = ".".join(str(p) for p in error.absolute_path) or "(arguments)"
        problems.append(f"{where}: {error.message}")

    # jsonschema allows unknown keys unless additionalProperties=false.  Flag
    # them anyway, with a "did you mean" hint, because agents often typo a
    # parameter and the server would otherwise silently ignore it.
    properties = schema.get("properties", {})
    if properties and schema.get("additionalProperties") is not False:
        for key in args:
            if key in properties:
                continue
            close = difflib.get_close_matches(key, list(properties), n=1)
            hint = f" (did you mean '{close[0]}'?)" if close else ""
            problems.append(f"unknown argument '{key}'{hint}")
    return problems


def _normalize_steps(
    raw: Any,
    max_steps: int = MAX_STEPS,
) -> tuple[list[tuple[int, str, dict[str, Any]]], list[str]]:
    problems: list[str] = []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError as error:
            return [], [f"'steps' is a string that is not valid JSON: {error}"]

    if not isinstance(raw, list):
        return [], ["'steps' must be an array"]
    if not raw:
        return [], ["'steps' must contain at least one step"]
    if len(raw) > max_steps:
        return [], [f"too many steps ({len(raw)} > {max_steps}); split the batch"]

    steps: list[tuple[int, str, dict[str, Any]]] = []
    for index, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            problems.append(f"step {index}: expected an object with a 'tool' name")
            continue
        tool = item.get("tool")
        args = item["arguments"] if "arguments" in item else item.get("args", {})
        if not isinstance(tool, str) or not tool:
            problems.append(f"step {index}: 'tool' must be a non-empty string")
            continue
        if not isinstance(args, dict):
            problems.append(f"step {index}: 'arguments' must be an object")
            continue
        if tool in NOT_BATCHABLE:
            problems.append(
                f"step {index}: '{tool}' cannot be nested in a batch "
                "(start/stop the session outside a batch)"
            )
            continue
        steps.append((index, tool, args))
    return steps, problems


def run_batch(
    raw_steps: Any,
    dispatch: Callable[[str, dict[str, Any]], dict[str, Any]],
    schemas: dict[str, dict[str, Any]],
    *,
    stop_on_error: bool = True,
    dry_run: bool = False,
    max_steps: int = MAX_STEPS,
) -> dict[str, Any]:
    """Validate and optionally run *raw_steps*.

    ``dispatch`` must execute one tool and return the same structured dict the
    rest of the server uses (``ok``/``code``/``data``/``effects``).
    """
    steps, problems = _normalize_steps(raw_steps, max_steps=max_steps)

    # Validate every non-malformed step before running anything.
    for index, tool, args in steps:
        for problem in _validate_step(tool, args, schemas):
            problems.append(f"step {index} {tool}: {problem}")

    if problems:
        return operation_result(
            tool="catia_batch",
            ok=False,
            code="BATCH_INVALID_ARGUMENT",
            message=(
                f"Batch rejected before running anything: {len(problems)} "
                "validation problem(s). CATIA was not touched."
            ),
            data={"dry_run": dry_run, "problems": problems, "total": len(raw_steps) if isinstance(raw_steps, list) else 0},
            modified=False,
            next_actions=[
                "Fix the listed steps (unknown tool, missing/unknown argument, wrong type or enum) and re-send; use dry_run=true to check first.",
            ],
        )

    total = len(steps)
    if dry_run:
        return operation_result(
            tool="catia_batch",
            ok=True,
            code="BATCH_DRY_RUN",
            message=f"DRY RUN OK: {total} step(s) validated against the tool schemas; nothing executed.",
            data={
                "dry_run": True,
                "total": total,
                "executed": 0,
                "succeeded": 0,
                "failed": 0,
                "stopped_early": False,
                "steps": [
                    {"index": index, "tool": tool, "ok": True, "validated": True}
                    for index, tool, _ in steps
                ],
            },
            modified=False,
        )

    outcomes: list[dict[str, Any]] = []
    stopped_early = False
    for index, tool, args in steps:
        started = time.perf_counter()
        try:
            result = dispatch(tool, args)
            if not isinstance(result, dict):
                result = {
                    "ok": False,
                    "code": "BAD_RESULT",
                    "message": "Tool returned a non-structured result.",
                    "data": {},
                    "effects": {"modified": None},
                }
        except Exception as error:
            result = {
                "ok": False,
                "code": "COM_ERROR",
                "message": str(error),
                "data": {},
                "effects": {"modified": None},
            }
        duration_ms = int((time.perf_counter() - started) * 1000)
        effects = result.get("effects")
        if not isinstance(effects, dict):
            effects = {}
        outcomes.append(
            {
                "index": index,
                "tool": tool,
                "ok": bool(result.get("ok")),
                "code": result.get("code"),
                "operation_id": result.get("operation_id"),
                "duration_ms": duration_ms,
                "modified": effects.get("modified"),
                "output": _output_summary(result),
            }
        )
        if not result.get("ok") and stop_on_error:
            stopped_early = True
            break

    executed = len(outcomes)
    failures = [item for item in outcomes if not item["ok"]]
    ok = not failures
    modified_any = any(item.get("modified") is True for item in outcomes)

    if ok:
        message = f"Batch completed: {executed}/{total} step(s) OK."
        code = "BATCH_COMPLETED"
        next_actions = []
    else:
        last = failures[-1]
        if stopped_early:
            message = (
                f"Batch stopped at step {last['index']}/{total}: "
                f"{last['tool']} failed ({last['code']}). "
                f"{total - executed} step(s) were not run."
            )
        else:
            message = (
                f"Batch finished with {len(failures)} failure(s) out of {executed} "
                f"executed step(s) out of {total}."
            )
        code = "BATCH_STEP_FAILED"
        next_actions = [
            f"Inspect the failed step at index {last['index']} ({last['tool']}, code {last['code']}).",
            "Recovery is manual: this batch does not roll back earlier steps.",
        ]
        if not stopped_early:
            next_actions.append(
                "Fix the failing step(s) and re-run; steps after a failure with stop_on_error=false may also have run."
            )

    return operation_result(
        tool="catia_batch",
        ok=ok,
        code=code,
        message=message,
        data={
            "dry_run": False,
            "total": total,
            "executed": executed,
            "succeeded": executed - len(failures),
            "failed": len(failures),
            "remaining": total - executed,
            "stopped_early": stopped_early,
            "modified_any": modified_any,
            "steps": outcomes,
        },
        modified=True if modified_any else None,
        next_actions=next_actions,
    )


class BatchTools:
    """MCP tool definition + dispatch for catia_batch."""

    def __init__(
        self,
        connection: Any,
        dispatch: Callable[[str, dict[str, Any]], dict[str, Any]],
        schemas: dict[str, dict[str, Any]],
    ) -> None:
        self.conn = connection
        self._dispatch = dispatch
        self._schemas = schemas

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "catia_batch",
                "description": (
                    "Run many catia_* tool calls in one round trip. All steps are "
                    "validated against their tool schemas BEFORE anything runs "
                    "(unknown tool, missing/unknown argument, wrong type or enum "
                    "value): a mistake is reported up front and CATIA is left "
                    "untouched. Steps then run in order and stop at the first "
                    "failure when stop_on_error=true (default). Use dry_run=true "
                    "to validate only. Each step is {\"tool\": \"catia_pad\", "
                    "\"arguments\": {...}} ('args' is accepted as an alias). "
                    "No rollback: earlier successful steps are not undone. "
                    "Not nestable; connect/disconnect are not allowed inside a batch."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "steps": {
                            "type": "array",
                            "maxItems": MAX_STEPS,
                            "description": "Ordered tool calls.",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "tool": {"type": "string"},
                                    "arguments": {"type": "object"},
                                },
                                "required": ["tool"],
                            },
                        },
                        "stop_on_error": {
                            "type": "boolean",
                            "description": "Stop at the first failing step (default true).",
                        },
                        "dry_run": {
                            "type": "boolean",
                            "description": "Only validate every step; execute nothing (default false).",
                        },
                    },
                    "required": ["steps"],
                },
            }
        ]

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if tool_name != "catia_batch":
            raise ValueError(f"Unknown batch tool: {tool_name}")
        return run_batch(
            arguments.get("steps"),
            self._dispatch,
            self._schemas,
            stop_on_error=bool(arguments.get("stop_on_error", True)),
            dry_run=bool(arguments.get("dry_run", False)),
        )
