"""MCP tool: batch-render CATProduct/3DXML files with CATIA's seven cameras."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from catia_mcp.connection import CATIAConnection
from catia_mcp.render_views.batch import INPUT_SUFFIXES, run_batch
from catia_mcp.render_views.catia_client import CATIAClient
from catia_mcp.render_views.models import RenderOptions
from catia_mcp.results import operation_result


def _default_output(input_path: Path) -> Path:
    if input_path.is_dir():
        return input_path / "7views"
    return input_path.parent / f"{input_path.stem}_7views"


def _flatten_warnings(summary: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    for result in summary.get("results", []):
        source = Path(str(result.get("source", "<input>"))).name
        for warning in result.get("warnings", []):
            warnings.append(f"{source}: {warning}")
    return warnings


class RenderViewsTools:
    """``catia_render_views``: write seven PNG views per CATProduct/3DXML."""

    def __init__(self, connection: CATIAConnection) -> None:
        self.conn = connection

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "catia_render_views",
                "description": (
                    "Batch-render CATProduct/3DXML files in CATIA V5 to seven "
                    "white-background PNG views (left/right/front/back/top/bottom/axis=iso), "
                    "plus a contact sheet, per-file report and summary. This is a WRITE "
                    "operation: it opens documents in CATIA, optionally shows all "
                    "components/bodies, captures the seven views, and writes PNG/JSON files. "
                    "It does not measure or modify B-rep/parameters and does not save the "
                    "source documents. CATIA must be installed/licensed on this Windows "
                    "machine and be available to the server. Long-running: a folder is "
                    "processed sequentially; CATIA modal dialogs (import options, errors, "
                    "licence) can block the call. Test with one file/small folder first. "
                    "The pre-batch active document is preserved/left open; clean target "
                    "documents are closed without saving, dirty documents are left open. "
                    "Output defaults to <input>/7views for a folder or "
                    "<file parent>/<stem>_7views for one file."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "input_path": {
                            "type": "string",
                            "description": (
                                "A .CATProduct/.3DXML file, or a folder containing them. "
                                "Wildcards are not expanded; use a folder + recursive."
                            ),
                        },
                        "output_dir": {
                            "type": "string",
                            "description": (
                                "Optional output root. Defaults to <input>/7views for a "
                                "folder or <parent>/<stem>_7views for a file. Per-file "
                                "subfolders mirror the input path."
                            ),
                        },
                        "recursive": {
                            "type": "boolean",
                            "description": "Recurse into subfolders (default false).",
                        },
                        "fullscreen": {
                            "type": "boolean",
                            "description": (
                                "Use CATIA full screen for the largest native capture "
                                "(default true). False uses the current window size."
                            ),
                        },
                        "width": {
                            "type": "integer",
                            "minimum": 1,
                            "description": "CATIA window width; must be used with height.",
                        },
                        "height": {
                            "type": "integer",
                            "minimum": 1,
                            "description": "CATIA window height; must be used with width.",
                        },
                        "show_all": {
                            "type": "boolean",
                            "description": (
                                "Best-effort show all Product components/Part bodies "
                                "before capturing (default true). False keeps current visibility."
                            ),
                        },
                        "contact_sheet": {
                            "type": "boolean",
                            "description": "Write _contact_sheet.png (default true).",
                        },
                        "overwrite": {
                            "type": "boolean",
                            "description": (
                                "Overwrite existing per-file outputs (default true). "
                                "False skips files whose seven views + contact sheet exist."
                            ),
                        },
                        "stop_on_error": {
                            "type": "boolean",
                            "description": (
                                "Stop after the first failed file (default false; continue)."
                            ),
                        },
                        "dry_run": {
                            "type": "boolean",
                            "description": (
                                "Validate/list inputs and planned outputs without starting "
                                "CATIA or writing images (default false)."
                            ),
                        },
                    },
                    "required": ["input_path"],
                },
            }
        ]

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if tool_name != "catia_render_views":
            raise ValueError(f"Unknown render-views tool: {tool_name}")

        input_path = Path(str(arguments.get("input_path", ""))).expanduser()
        if not str(arguments.get("input_path", "")).strip():
            return operation_result(
                tool=tool_name,
                ok=False,
                code="INVALID_ARGUMENT",
                message="input_path is required.",
                data={},
                modified=False,
            )
        if not input_path.exists():
            return operation_result(
                tool=tool_name,
                ok=False,
                code="INVALID_ARGUMENT",
                message=f"input_path does not exist: {input_path}",
                data={"input_path": str(input_path)},
                modified=False,
            )
        if not input_path.is_dir() and input_path.suffix.lower() not in INPUT_SUFFIXES:
            return operation_result(
                tool=tool_name,
                ok=False,
                code="INVALID_ARGUMENT",
                message=(
                    f"Unsupported input type '{input_path.suffix}'; "
                    "expected a .CATProduct/.3DXML file or a folder."
                ),
                data={"input_path": str(input_path)},
                modified=False,
            )

        width = arguments.get("width")
        height = arguments.get("height")
        if (width is None) != (height is None):
            return operation_result(
                tool=tool_name,
                ok=False,
                code="INVALID_ARGUMENT",
                message="width and height must be provided together.",
                data={"width": width, "height": height},
                modified=False,
            )

        output_dir = (
            Path(str(arguments["output_dir"])).expanduser()
            if arguments.get("output_dir")
            else _default_output(input_path)
        )

        options = RenderOptions(
            fullscreen=bool(arguments.get("fullscreen", True)),
            width=int(width) if width is not None else None,
            height=int(height) if height is not None else None,
            show_all=bool(arguments.get("show_all", True)),
            contact_sheet=bool(arguments.get("contact_sheet", True)),
            overwrite=bool(arguments.get("overwrite", True)),
        )

        dry_run = bool(arguments.get("dry_run", False))
        if dry_run:
            summary = run_batch(
                input_path,
                output_dir,
                options,
                recursive=bool(arguments.get("recursive", False)),
                dry_run=True,
                overwrite=bool(arguments.get("overwrite", True)),
                stop_on_error=bool(arguments.get("stop_on_error", False)),
                preserve_active_document=False,
            )
            return operation_result(
                tool=tool_name,
                ok=True,
                code="RENDER_DRY_RUN",
                message=(
                    f"DRY RUN OK: {summary.total} file(s) planned; "
                    "CATIA was not started and no images were written."
                ),
                data={
                "summary": summary.to_dict(),
                "output_dir": str(output_dir),
                "total": summary.total,
                "succeeded": summary.succeeded,
                "failed": summary.failed,
                "skipped": summary.skipped,
            },
            modified=False,
        )

        try:
            self.conn.ensure_connected()
            app = self.conn.app
            if app is None:
                return operation_result(
                    tool=tool_name,
                    ok=False,
                    code="CATIA_UNAVAILABLE",
                    message="CATIA connection is unavailable.",
                    data={"input_path": str(input_path), "output_dir": str(output_dir)},
                    modified=False,
                )
            summary = run_batch(
                input_path,
                output_dir,
                options,
                recursive=bool(arguments.get("recursive", False)),
                dry_run=False,
                overwrite=bool(arguments.get("overwrite", True)),
                stop_on_error=bool(arguments.get("stop_on_error", False)),
                preserve_active_document=True,
                client_factory=lambda: CATIAClient(app=app),
            )
        except Exception as error:
            return operation_result(
                tool=tool_name,
                ok=False,
                code="COM_ERROR",
                message=f"Cannot run catia_render_views: {type(error).__name__}: {error}",
                data={"input_path": str(input_path), "output_dir": str(output_dir)},
                modified=False,
            )

        summary_dict = summary.to_dict()
        warnings = _flatten_warnings(summary_dict)
        if summary.status == "ok":
            ok = True
            code = "RENDER_COMPLETED"
            message = (
                f"Rendered {summary.succeeded}/{summary.total} file(s); "
                f"output: {output_dir}"
            )
            next_actions: list[str] | None = []
        elif summary.status == "dry_run":
            ok = True
            code = "RENDER_DRY_RUN"
            message = f"DRY RUN OK: {summary.total} file(s) planned; output: {output_dir}"
            next_actions = []
        elif summary.status == "no_inputs":
            ok = False
            code = "NO_INPUTS"
            message = (
                f"No .CATProduct/.3DXML files found under {input_path}; "
                f"output: {output_dir}"
            )
            next_actions = ["Check the input path/extensions and retry."]
        elif summary.status == "fatal":
            ok = False
            code = "CATIA_UNAVAILABLE"
            message = summary.error or "CATIA could not start/attach."
            next_actions = [
                "Check that CATIA V5 is installed, licensed and running on this Windows host.",
                "Run catia_check_environment / catia_diagnose for COM/licence details.",
            ]
        elif summary.status == "cancelled":
            ok = False
            code = "RENDER_CANCELLED"
            message = "Rendering was cancelled."
            next_actions = ["Inspect the output/report and rerun if needed."]
        else:  # partial
            ok = False
            code = "RENDER_PARTIAL"
            message = (
                f"Rendered {summary.succeeded}/{summary.total} file(s); "
                f"{summary.failed} failed, {summary.skipped} skipped; output: {output_dir}"
            )
            next_actions = [
                "Inspect _summary.json / per-file _report.json and the CATIA dialog/error.",
                "Fix the input/reference/licence issue and rerun; use stop_on_error=true to isolate.",
            ]

        return operation_result(
            tool=tool_name,
            ok=ok,
            code=code,
            message=message,
            data={
                "summary": summary_dict,
                "output_dir": str(output_dir),
                "total": summary.total,
                "succeeded": summary.succeeded,
                "failed": summary.failed,
                "skipped": summary.skipped,
            },
            modified=False,
            warnings=warnings,
            next_actions=next_actions,
        )
