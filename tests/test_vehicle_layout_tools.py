from __future__ import annotations

import json
from pathlib import Path

from catia_mcp.tools.vehicle_layout import VehicleLayoutTools


LAYOUT = {
    "vehicle_id": "test",
    "market": ["CN"],
    "units": "mm,kg",
    "parameters": {"wheelbase_mm": 2800},
    "components": [
        {
            "id": "a",
            "label": "A",
            "aabb": [0, 0, 0, 100, 100, 100],
            "mass_kg": 10.0,
            "cog_mm": [50, 50, 50],
        },
        {
            "id": "b",
            "label": "B",
            "aabb": [150, 0, 0, 250, 100, 100],
            "mass_kg": 20.0,
            "cog_mm": [200, 50, 50],
        },
    ],
}


def _json() -> str:
    return json.dumps(LAYOUT, ensure_ascii=False)


def test_validate_pass() -> None:
    tools = VehicleLayoutTools(None)  # type: ignore[arg-type]
    result = tools.execute(
        "vehicle_layout_validate", {"layout_json": _json(), "min_clearance": 40}
    )
    assert result["ok"] is True
    assert result["code"] == "OK"
    assert result["data"]["summary"] == {"total": 1, "passed": 1, "failed": 0}


def test_validate_fail() -> None:
    tools = VehicleLayoutTools(None)  # type: ignore[arg-type]
    result = tools.execute(
        "vehicle_layout_validate", {"layout_json": _json(), "min_clearance": 60}
    )
    assert result["ok"] is False
    assert result["code"] == "CLEARANCE_FAIL"
    assert result["data"]["summary"]["failed"] == 1


def test_report_formats() -> None:
    tools = VehicleLayoutTools(None)  # type: ignore[arg-type]
    markdown = tools.execute(
        "vehicle_layout_report",
        {"layout_json": _json(), "format": "markdown", "min_clearance": 0},
    )
    assert markdown["ok"] is True
    assert "# Vehicle layout: test" in markdown["data"]["content"]
    assert "| A | B |" in markdown["data"]["content"]

    csv_result = tools.execute(
        "vehicle_layout_report", {"layout_json": _json(), "format": "csv"}
    )
    assert csv_result["ok"] is True
    assert csv_result["data"]["format"] == "csv"
    assert "distance_mm" in csv_result["data"]["content"]

    json_result = tools.execute(
        "vehicle_layout_report", {"layout_json": _json(), "format": "json"}
    )
    assert json_result["ok"] is True
    assert json.loads(json_result["data"]["content"])["summary"]["total"] == 1


def test_invalid_layout() -> None:
    tools = VehicleLayoutTools(None)  # type: ignore[arg-type]
    result = tools.execute("vehicle_layout_validate", {"layout_json": "{bad"})
    assert result["ok"] is False
    assert result["code"] == "INVALID_LAYOUT"


def test_negative_clearance() -> None:
    tools = VehicleLayoutTools(None)  # type: ignore[arg-type]
    result = tools.execute(
        "vehicle_layout_validate", {"layout_json": _json(), "min_clearance": -1}
    )
    assert result["ok"] is False
    assert result["code"] == "INVALID_ARGUMENT"
