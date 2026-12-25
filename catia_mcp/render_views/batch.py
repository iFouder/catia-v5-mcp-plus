"""Batch discovery/orchestration.  CATIA work is delegated to CATIAClient."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .catia_client import CATIAClient
from .models import FileResult, RenderOptions
from .views import VIEWS

INPUT_SUFFIXES = {".catproduct", ".3dxml"}


@dataclass
class BatchSummary:
    input_dir: str
    output_dir: str
    status: str  # ok | partial | no_inputs | fatal | cancelled | dry_run
    total: int = 0
    succeeded: int = 0
    failed: int = 0
    skipped: int = 0
    results: list[FileResult] = field(default_factory=list)
    options: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    started_at: str = ""
    finished_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": "catia-7view-renderer",
            "version": "1.0.0",
            "input_dir": self.input_dir,
            "output_dir": self.output_dir,
            "status": self.status,
            "total": self.total,
            "succeeded": self.succeeded,
            "failed": self.failed,
            "skipped": self.skipped,
            "options": self.options,
            "error": self.error,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "results": [result.to_dict() for result in self.results],
        }

    def exit_code(self) -> int:
        if self.status in ("ok", "dry_run"):
            return 0
        if self.status == "no_inputs":
            return 2
        if self.status == "fatal":
            return 3
        return 1


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def discover_inputs(input_path: Path, recursive: bool = False) -> list[Path]:
    input_path = Path(input_path)
    if input_path.is_file():
        return [input_path] if input_path.suffix.lower() in INPUT_SUFFIXES else []
    if not input_path.is_dir():
        raise FileNotFoundError(f"Input path is not a directory or file: {input_path}")

    iterator: Iterable[Path] = input_path.rglob("*") if recursive else input_path.glob("*")
    files: list[Path] = []
    for candidate in iterator:
        try:
            if not candidate.is_file():
                continue
            if candidate.suffix.lower() not in INPUT_SUFFIXES:
                continue
            # Never descend into the output tree if it lives under the input.
            if any(part.startswith(".") for part in candidate.relative_to(input_path).parts[:-1]):
                continue
            files.append(candidate)
        except OSError:
            continue
    files.sort(key=lambda path: str(path.relative_to(input_path)).lower())
    return files


def _output_root(input_root: Path, source: Path, output_root: Path) -> Path:
    try:
        relative = source.relative_to(input_root)
    except ValueError:
        relative = Path(source.name)
    return output_root / relative.parent / source.stem


def _outputs_complete(out_dir: Path, options: RenderOptions) -> bool:
    expected = [out_dir / view.filename for view in VIEWS]
    if options.contact_sheet:
        expected.append(out_dir / "_contact_sheet.png")
    return all(path.is_file() and path.stat().st_size > 0 for path in expected)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def run_batch(
    input_dir: Path,
    output_dir: Path,
    options: RenderOptions,
    *,
    recursive: bool = False,
    dry_run: bool = False,
    overwrite: bool = True,
    stop_on_error: bool = False,
    preserve_active_document: bool = True,
    client_factory: Callable[[], CATIAClient] | None = None,
    log: Callable[[str], None] = print,
    should_stop: Callable[[], bool] | None = None,
) -> BatchSummary:
    started = _now()
    input_dir = Path(input_dir)
    output_dir = Path(output_dir)
    files = discover_inputs(input_dir, recursive=recursive)
    base_options = {
        "fullscreen": options.fullscreen,
        "width": options.width,
        "height": options.height,
        "show_all": options.show_all,
        "contact_sheet": options.contact_sheet,
        "overwrite": overwrite,
        "recursive": recursive,
        "dry_run": dry_run,
    }

    if not files:
        summary = BatchSummary(
            input_dir=str(input_dir),
            output_dir=str(output_dir),
            status="no_inputs",
            total=0,
            options=base_options,
            started_at=started,
            finished_at=_now(),
        )
        if not dry_run:
            _write_json(output_dir / "_summary.json", summary.to_dict())
        return summary

    if dry_run:
        results = [
            FileResult(
                source=str(source),
                output_dir=str(_output_root(input_dir, source, output_dir)),
                status="planned",
            )
            for source in files
        ]
        return BatchSummary(
            input_dir=str(input_dir),
            output_dir=str(output_dir),
            status="dry_run",
            total=len(files),
            succeeded=len(files),
            results=results,
            options=base_options,
            started_at=started,
            finished_at=_now(),
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    results: list[FileResult] = []
    client: CATIAClient | None = None
    original_doc: Any | None = None
    fatal: str | None = None
    cancelled = False

    try:
        try:
            client = (client_factory or CATIAClient)()
        except Exception as error:
            fatal = f"Cannot start CATIA: {error}"
            summary = BatchSummary(
                input_dir=str(input_dir),
                output_dir=str(output_dir),
                status="fatal",
                total=len(files),
                results=[],
                options=base_options,
                error=fatal,
                started_at=started,
                finished_at=_now(),
            )
            _write_json(output_dir / "_summary.json", summary.to_dict())
            return summary

        if preserve_active_document:
            try:
                original_doc = client.app.ActiveDocument
            except Exception:
                original_doc = None
            if original_doc is not None:
                client.preserve_document = original_doc

        for index, source in enumerate(files, start=1):
            if should_stop and should_stop():
                cancelled = True
                break
            out_dir = _output_root(input_dir, source, output_dir)
            log(f"[{index}/{len(files)}] {source}")
            if not overwrite and _outputs_complete(out_dir, options):
                result = FileResult(
                    source=str(source),
                    output_dir=str(out_dir),
                    status="skipped",
                    warnings=["All expected outputs already exist; --overwrite was not set."],
                )
            else:
                try:
                    result = client.render_file(source, out_dir, options)
                    _write_json(out_dir / "_report.json", result.to_dict())
                    log(
                        f"  ok: {len(result.views)} views"
                        + (", contact sheet" if result.contact_sheet else "")
                        + (f", warnings: {len(result.warnings)}" if result.warnings else "")
                    )
                except Exception as error:
                    result = FileResult(
                        source=str(source),
                        output_dir=str(out_dir),
                        status="error",
                        error=f"{type(error).__name__}: {error}",
                        duration_s=0.0,
                    )
                    _write_json(out_dir / "_report.json", result.to_dict())
                    log(f"  ERROR: {result.error}")
                    if stop_on_error:
                        # Keep the remaining files as not-run entries in the summary.
                        for remaining in files[index:]:
                            results.append(
                                FileResult(
                                    source=str(remaining),
                                    output_dir=str(_output_root(input_dir, remaining, output_dir)),
                                    status="skipped",
                                    error="Stopped by --stop-on-error.",
                                )
                            )
                        break
            results.append(result)

        succeeded = sum(1 for result in results if result.status == "ok")
        failed = sum(1 for result in results if result.status == "error")
        skipped = sum(1 for result in results if result.status == "skipped")
        if cancelled:
            status = "cancelled"
        elif failed:
            status = "partial"
        else:
            status = "ok"

        summary = BatchSummary(
            input_dir=str(input_dir),
            output_dir=str(output_dir),
            status=status,
            total=len(files),
            succeeded=succeeded,
            failed=failed,
            skipped=skipped,
            results=results,
            options=base_options,
            started_at=started,
            finished_at=_now(),
        )
        _write_json(output_dir / "_summary.json", summary.to_dict())
        return summary
    finally:
        if client is not None:
            if preserve_active_document and original_doc is not None:
                if not client.restore_active_document(original_doc):
                    log("Warning: could not restore the pre-batch active document.")
            client.close()
