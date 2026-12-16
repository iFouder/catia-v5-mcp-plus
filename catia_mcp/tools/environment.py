"""Read-only environment diagnostic: ``catia_check_environment``.

This tool wraps the existing ``catia_diagnose`` probes (Python/COM/CATIA
versions, workbenches, ShapeFactory/HybridShapeFactory/Measurable method
resolution) and adds the context needed by a human or a script:

* host/OS/Python/MCP-server info (no COM required),
* the active document (or null),
* normalized capability objects with exposed/missing method lists,
* a per-check list and an overall ``status`` (``ok``/``degraded``/``error``).

It does not create, save or modify any document. Like ``catia_diagnose`` it
attaches to a running CATIA (or, with the existing connection behavior, may
launch one); no document is created for probing.
"""

from __future__ import annotations

import getpass
import json
import platform
import re
import socket
import sys
from datetime import datetime
from typing import Any, Callable

from catia_mcp.tools.diagnostics import DiagnosticsTools


def _host_info() -> dict[str, str]:
    return {
        "hostname": socket.gethostname(),
        "os": platform.system() or "unknown",
        "os_version": platform.release() or "unknown",
        "user": getpass.getuser(),
        "python": sys.version.split()[0],
    }


def _active_document(doc: Any) -> dict[str, str] | None:
    if doc is None:
        return None
    try:
        name = str(doc.Name)
    except Exception:
        return None
    try:
        path = str(doc.FullName)
    except Exception:
        path = ""
    if not path or path.lower() in {"", "unsaved"}:
        path = name

    doc_type = "Unknown"
    try:
        doc.Part
        doc_type = "CATPart"
    except Exception:
        try:
            doc.Product
            doc_type = "CATProduct"
        except Exception:
            pass
    return {"name": name, "type": doc_type, "path": path}


def _capability(
    factories: dict[str, Any], key: str, status_key: str
) -> dict[str, Any]:
    probe = factories.get(key)
    if not isinstance(probe, dict) or "skipped" in probe:
        out: dict[str, Any] = {
            status_key: "skipped",
            "exposed_methods": [],
            "missing_methods": [],
        }
        if isinstance(probe, dict) and probe.get("skipped"):
            out["reason"] = probe["skipped"]
        return out

    out = {
        status_key: probe.get(status_key, "unknown"),
        "exposed_methods": list(probe.get("exposed_methods") or []),
        "missing_methods": list(probe.get("missing_methods") or []),
    }
    if probe.get("errored_methods"):
        out["errored_methods"] = probe["errored_methods"]
    return out


def _method_check(name: str, cap: dict[str, Any], status_key: str) -> dict[str, Any]:
    status = cap.get(status_key, "unknown")
    exposed = cap.get("exposed_methods") or []
    missing = cap.get("missing_methods") or []
    total = len(exposed) + len(missing)
    if status == "skipped":
        return {
            "name": name,
            "ok": False,
            "detail": f"skipped: {cap.get('reason', 'no active Part document')}",
        }
    ok = status == "available" and not missing
    detail = f"{len(exposed)}/{total} methods exposed"
    if missing:
        detail += "; missing: " + ", ".join(missing)
    if status != "available":
        detail = f"{status}: {detail}"
    return {"name": name, "ok": ok, "detail": detail}


class EnvironmentTools:
    """``catia_check_environment``: a stable, read-only environment contract."""

    def __init__(
        self,
        connection: Any,
        mcp_info: Callable[[], dict[str, Any]],
        diagnostics: Any | None = None,
    ) -> None:
        self.conn = connection
        self._mcp_info = mcp_info
        self.diagnostics = diagnostics or DiagnosticsTools(connection)

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "catia_check_environment",
                "description": (
                    "Return a read-only environment/status contract for the running "
                    "CATIA V5 + MCP server: host/OS/Python, CATIA release, COM/pywin32 "
                    "details, workbench and factory/Measurable capability probes, the "
                    "active document (or null), MCP transport/tool count, per-check "
                    "results and an overall status (ok/degraded/error). Reuses "
                    "catia_diagnose's probes; it does not create or modify documents. "
                    "With no active Part, factory probes are skipped, active_document "
                    "is null and status is degraded; if CATIA/COM is unavailable, "
                    "status is error."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            }
        ]

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> str:
        if tool_name != "catia_check_environment":
            raise ValueError(f"Unknown environment tool: {tool_name}")
        return json.dumps(self._check(), indent=2, ensure_ascii=False, default=str)

    # ── report assembly ───────────────────────────────────────────────────
    def _check(self) -> dict[str, Any]:
        timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
        host = _host_info()
        mcp = self._mcp_info()

        try:
            report = self.diagnostics.collect(full_workbenches=True)
        except Exception as error:
            return {
                "status": "error",
                "timestamp": timestamp,
                "host": host,
                "catia": None,
                "com": {
                    "binding": "unknown",
                    "pywin32_build": "unknown",
                    "gen_py_cache": None,
                    "gen_py_entries": 0,
                },
                "workbenches": {},
                "capabilities": {},
                "active_document": None,
                "mcp_server": mcp,
                "checks": [
                    {
                        "name": "catia_running",
                        "ok": False,
                        "detail": "CATIA application not available",
                    },
                    {
                        "name": "com_connection",
                        "ok": False,
                        "detail": str(error),
                    },
                ],
                "notes": [f"CATIA/COM unavailable: {error}"],
            }

        python_info = report.get("python") or {}
        com = {
            "binding": python_info.get("com_binding", "unknown"),
            "pywin32_build": python_info.get("pywin32_build", "unknown"),
            "gen_py_cache": python_info.get("gen_py_cache"),
            "gen_py_entries": int(python_info.get("gen_py_entries") or 0),
        }
        catia = report.get("catia") or {}
        factories = report.get("factories") or {}
        capabilities = {
            "shape_factory": _capability(factories, "shape_factory", "factory"),
            "hybrid_shape_factory": _capability(
                factories, "hybrid_shape_factory", "factory"
            ),
            "measurable": _capability(factories, "measurable", "measurable"),
        }

        try:
            active = _active_document(self.conn.active_document)
        except Exception:
            active = None

        workbenches = report.get("workbenches") or {}
        if "skipped" in workbenches:
            workbenches_out: dict[str, Any] = {"skipped": workbenches["skipped"]}
        else:
            workbenches_out = dict(workbenches)

        checks: list[dict[str, Any]] = []

        full_name = str(catia.get("full_name") or "")
        match = re.search(r"\\B(\d+)\\", full_name)
        # collect() returning means the COM connection was established; an
        # empty catia object only means SystemConfiguration metadata was
        # unavailable, not that CATIA is absent.
        if catia:
            detail = "CATIA application object available"
            if match:
                detail = f"CNEXT.exe detected at B{match.group(1)}"
            elif full_name:
                detail = f"CNEXT.exe detected: {full_name}"
        else:
            detail = "CATIA connected; SystemConfiguration metadata unavailable"
        checks.append({"name": "catia_running", "ok": True, "detail": detail})

        binding = com.get("binding")
        com_ok = binding not in {None, "", "unknown", "unavailable"}
        checks.append(
            {
                "name": "com_connection",
                "ok": com_ok,
                "detail": "CDispatch connected" if com_ok else "COM connection failed",
            }
        )

        checks.append(
            {
                "name": "python_com_binding",
                "ok": binding not in {None, "", "unknown", "unavailable"},
                "detail": (
                    f"Python {host['python']}, gen_py entries: "
                    f"{com.get('gen_py_entries', 0)}"
                ),
            }
        )

        checks.append(_method_check("shape_factory", capabilities["shape_factory"], "factory"))
        checks.append(
            _method_check(
                "hybrid_shape_factory",
                capabilities["hybrid_shape_factory"],
                "factory",
            )
        )
        checks.append(_method_check("measurable", capabilities["measurable"], "measurable"))
        checks.append(
            {
                "name": "active_document",
                "ok": active is not None,
                "detail": active["name"] if active else "No active document",
            }
        )

        critical = {
            "catia_running",
            "com_connection",
            "shape_factory",
            "hybrid_shape_factory",
            "measurable",
            "active_document",
        }
        if not all(check["ok"] for check in checks if check["name"] in {"catia_running", "com_connection"}):
            status = "error"
        elif all(check["ok"] for check in checks if check["name"] in critical):
            status = "ok"
        else:
            status = "degraded"

        notes = list(report.get("notes") or [])
        if status == "degraded":
            failed = [f"{check['name']}: {check['detail']}" for check in checks if not check["ok"]]
            notes.append("Degraded checks — " + "; ".join(failed) + ".")
        if active is None:
            notes.append(
                "No active document; active_document is null and factory/workbench "
                "probes were skipped."
            )
        if status == "error":
            notes.insert(0, "CATIA/COM is unavailable; diagnostic results are incomplete.")
        # De-dupe while preserving order.
        seen: set[str] = set()
        unique_notes: list[str] = []
        for note in notes:
            if note and note not in seen:
                seen.add(note)
                unique_notes.append(note)
        if not unique_notes:
            unique_notes.append("No compatibility concern detected by the probes.")

        # GetWorkbench("PartDesign") is not a valid id on every release, even
        # though Part Design is available through Part.ShapeFactory. If the
        # probe fails but the factory is complete, report the workbench as
        # available and keep the raw probe error visible in the note.
        for name, cap in (
            ("PartDesign", capabilities["shape_factory"]),
            ("GenerativeShapeDesign", capabilities["hybrid_shape_factory"]),
        ):
            raw = workbenches_out.get(name)
            if (
                isinstance(raw, str)
                and raw.startswith("unavailable:")
                and cap.get("factory") == "available"
                and not cap.get("missing_methods")
            ):
                workbenches_out[name] = "available"
                unique_notes.append(
                    f"GetWorkbench({name}) failed ({raw}), but the corresponding "
                    "factory is available."
                )

        return {
            "status": status,
            "timestamp": timestamp,
            "host": host,
            "catia": catia or None,
            "com": com,
            "workbenches": workbenches_out,
            "capabilities": capabilities,
            "active_document": active,
            "mcp_server": mcp,
            "checks": checks,
            "notes": unique_notes,
        }
