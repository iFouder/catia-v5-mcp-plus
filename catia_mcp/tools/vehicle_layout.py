"""Vehicle layout planning/clearance/report tools (pure Python, no CATIA COM).

These tools use the same AABB layout core as the standalone prototype. They are
read-only: they do not modify a CATIA document. Later write/apply tools should
wrap existing CATIA add/move/fix tools with dry-run/backup/audit.
"""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from catia_mcp.connection import CATIAConnection
from catia_mcp.results import operation_result
from catia_mcp.vehicle_layout_core import VehicleLayout


def _checks_payload(layout: VehicleLayout, min_clearance: float) -> dict[str, Any]:
    results = layout.check_all(min_clearance=min_clearance)
    return {
        "layout": layout.to_dict(),
        "checks": [result.to_dict() for result in results],
        "mass": layout.mass_properties(),
        "summary": {
            "total": len(results),
            "passed": sum(1 for result in results if result.status == "pass"),
            "failed": sum(1 for result in results if result.status == "fail"),
        },
    }


def _report_markdown(payload: dict[str, Any]) -> str:
    layout = payload["layout"]
    lines = [
        f"# Vehicle layout: {layout.get('vehicle_id', 'layout')}",
        "",
        f"- Units: `{layout.get('units', 'mm,kg')}`",
        f"- Markets: {', '.join(layout.get('market', [])) or '—'}",
        f"- Components: {len(layout.get('components', []))}",
        "",
        "| Component | Mass kg | AABB (mm) |",
        "|---|---:|---|",
    ]
    for component in layout.get("components", []):
        lines.append(
            f"| {component.get('label') or component.get('id')} | "
            f"{float(component.get('mass_kg', 0.0)):.3f} | "
            f"{component.get('aabb')} |"
        )
    lines += ["", "## Checks", "", "| A | B | min | distance | overlap | status |", "|---|---|---|---:|---:|---|"]
    for check in payload["checks"]:
        lines.append(
            f"| {check['a']} | {check['b']} | {check['min_clearance']:.3f} | "
            f"{check['distance']:.3f} | {str(check['overlap']).lower()} | {check['status']} |"
        )
    lines += ["", f"Summary: {payload['summary']['passed']}/{payload['summary']['total']} passed."]
    return "\n".join(lines) + "\n"


def _report_csv(payload: dict[str, Any]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["a", "b", "min_clearance_mm", "distance_mm", "overlap", "status"])
    for check in payload["checks"]:
        writer.writerow(
            [
                check["a"],
                check["b"],
                f"{check['min_clearance']:.6f}",
                f"{check['distance']:.6f}",
                str(check["overlap"]).lower(),
                check["status"],
            ]
        )
    return buffer.getvalue()


class VehicleLayoutTools:
    """Read-only layout validation/report tools; no CATIA document changes."""

    def __init__(self, connection: CATIAConnection | None = None) -> None:
        self.conn = connection

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "vehicle_layout_validate",
                "description": (
                    "Validate a vehicle layout JSON and check all AABB pairs against "
                    "a minimum clearance. Read-only; no CATIA changes."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "layout_json": {
                            "type": "string",
                            "description": "VehicleLayout JSON (vehicle_id, units, parameters, components with id/label/aabb/mass_kg/cog_mm)",
                        },
                        "min_clearance": {
                            "type": "number",
                            "description": "Minimum required clearance in layout units (default 0)",
                            "default": 0,
                        },
                    },
                    "required": ["layout_json"],
                    "additionalProperties": False,
                },
            },
            {
                "name": "vehicle_layout_report",
                "description": (
                    "Generate a JSON/CSV/Markdown vehicle layout report with checks, "
                    "mass and center of gravity. Read-only; no CATIA changes."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "layout_json": {
                            "type": "string",
                            "description": "VehicleLayout JSON",
                        },
                        "min_clearance": {
                            "type": "number",
                            "description": "Minimum required clearance in layout units (default 0)",
                            "default": 0,
                        },
                        "format": {
                            "type": "string",
                            "enum": ["json", "csv", "markdown"],
                            "description": "Report format (default json)",
                            "default": "json",
                        },
                    },
                    "required": ["layout_json"],
                    "additionalProperties": False,
                },
            },
        ]

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if tool_name == "vehicle_layout_validate":
            return self._validate(arguments)
        if tool_name == "vehicle_layout_report":
            return self._report(arguments)
        raise ValueError(f"Unknown vehicle layout tool: {tool_name}")

    def _parse(self, arguments: dict[str, Any]) -> tuple[VehicleLayout | None, dict[str, Any] | None]:
        try:
            layout = VehicleLayout.from_json(arguments["layout_json"])
            return layout, None
        except Exception as error:
            return None, {"error": str(error)}

    def _validate(self, arguments: dict[str, Any]) -> dict[str, Any]:
        layout, error = self._parse(arguments)
        if layout is None:
            return operation_result(
                tool="vehicle_layout_validate",
                ok=False,
                code="INVALID_LAYOUT",
                message=f"Invalid layout JSON: {error}",
                data={"error": error},
                modified=False,
            )
        min_clearance = float(arguments.get("min_clearance", 0.0))
        if min_clearance < 0:
            return operation_result(
                tool="vehicle_layout_validate",
                ok=False,
                code="INVALID_ARGUMENT",
                message="min_clearance must be >= 0",
                data={"min_clearance": min_clearance},
                modified=False,
            )
        payload = _checks_payload(layout, min_clearance)
        ok = payload["summary"]["failed"] == 0
        return operation_result(
            tool="vehicle_layout_validate",
            ok=ok,
            code="OK" if ok else "CLEARANCE_FAIL",
            message=(
                f"{payload['summary']['passed']}/{payload['summary']['total']} pair checks passed"
                if ok
                else f"{payload['summary']['failed']} pair check(s) failed"
            ),
            data=payload,
            modified=False,
        )

    def _report(self, arguments: dict[str, Any]) -> dict[str, Any]:
        layout, error = self._parse(arguments)
        if layout is None:
            return operation_result(
                tool="vehicle_layout_report",
                ok=False,
                code="INVALID_LAYOUT",
                message=f"Invalid layout JSON: {error}",
                data={"error": error},
                modified=False,
            )
        min_clearance = float(arguments.get("min_clearance", 0.0))
        if min_clearance < 0:
            return operation_result(
                tool="vehicle_layout_report",
                ok=False,
                code="INVALID_ARGUMENT",
                message="min_clearance must be >= 0",
                data={"min_clearance": min_clearance},
                modified=False,
            )
        format_name = str(arguments.get("format", "json"))
        payload = _checks_payload(layout, min_clearance)
        if format_name == "markdown":
            content = _report_markdown(payload)
        elif format_name == "csv":
            content = _report_csv(payload)
        else:
            content = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
        return operation_result(
            tool="vehicle_layout_report",
            ok=True,
            code="OK",
            message=f"Generated {format_name} report",
            data={"format": format_name, "content": content, **payload},
            modified=False,
        )
