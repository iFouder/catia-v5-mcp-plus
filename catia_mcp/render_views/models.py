"""Shared data types for batch rendering."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class RenderOptions:
    fullscreen: bool = True
    width: int | None = None
    height: int | None = None
    show_all: bool = True
    contact_sheet: bool = True
    overwrite: bool = True


@dataclass
class ViewResult:
    key: str
    label: str
    filename: str
    path: str
    width: int
    height: int
    camera: str
    camera_label: str
    bytes: int
    content_bbox: tuple[int, int, int, int] | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "filename": self.filename,
            "path": self.path,
            "width": self.width,
            "height": self.height,
            "camera": self.camera,
            "camera_label": self.camera_label,
            "bytes": self.bytes,
            "content_bbox": self.content_bbox,
        }


@dataclass
class FileResult:
    source: str
    output_dir: str | None = None
    status: str = "ok"  # ok | error | skipped | planned
    views: list[ViewResult] = field(default_factory=list)
    contact_sheet: str | None = None
    show_all_count: int = 0
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    duration_s: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "output_dir": self.output_dir,
            "status": self.status,
            "views": [view.to_dict() for view in self.views],
            "contact_sheet": self.contact_sheet,
            "show_all_count": self.show_all_count,
            "warnings": self.warnings,
            "error": self.error,
            "duration_s": round(self.duration_s, 3),
        }
