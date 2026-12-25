"""CATIA V5 COM automation for the seven-view renderer.

CATIA does the opening, assembly resolution, visibility and rendering.  This
module only:

* attaches to / starts CATIA;
* opens each document (read-only where possible, no saves);
* selects the seven built-in cameras and sets parallel projection;
* puts a white background, clears the selection, reframes and captures BMP;
* converts BMP to PNG and builds the contact sheet.

CATIA's ``CaptureToFile`` captures the current viewer size, so resolution is the
full screen (default) or the explicit CATIA window size.  It cannot upscale.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from .errors import CatiaError, RenderError
from .image import convert_bmp_to_png, make_contact_sheet, nonwhite_bbox
from .models import FileResult, RenderOptions, ViewResult
from .views import VIEWS, resolve_camera

# CATIA enum values (CATIA V5 typelib).  The BMP capture format is 4.
CAT_CAPTURE_FORMAT_BMP = 4
CAT_PROJECTION_CYLINDRIC = 2  # parallel / orthographic


def _get(obj: Any, name: str, default: Any = None) -> Any:
    try:
        return getattr(obj, name)
    except Exception:
        return default


def _set(obj: Any, name: str, value: Any) -> bool:
    try:
        setattr(obj, name, value)
        return True
    except Exception:
        return False


def _background_tuple(viewer: Any) -> tuple[float, float, float] | None:
    """Read the viewer background; CATIA uses an output SAFEARRAY."""
    target: list[Any] = []
    try:
        viewer.GetBackgroundColor(target)
    except TypeError:
        # Some bindings return the array instead of filling a supplied one.
        value = viewer.GetBackgroundColor()
        if isinstance(value, (tuple, list)) and len(value) >= 3:
            return tuple(float(value[i]) for i in range(3))
        return None
    except Exception:
        return None
    if isinstance(target, (tuple, list)) and len(target) >= 3:
        try:
            return tuple(float(target[i]) for i in range(3))
        except (TypeError, ValueError):
            return None
    return None


def _set_background(viewer: Any, color: tuple[float, float, float]) -> bool:
    try:
        viewer.PutBackgroundColor((float(color[0]), float(color[1]), float(color[2])))
        return True
    except Exception:
        return False


def _set_parallel(viewpoint: Any) -> bool:
    return _set(viewpoint, "ProjectionMode", CAT_PROJECTION_CYLINDRIC)


def _set_product_visible(product: Any, show: bool = True) -> int:
    """Best-effort recursive show/hide for a Product's components."""
    count = 0
    try:
        components = product.Components
    except Exception:
        return 0
    try:
        total = int(components.Count)
    except Exception:
        return 0
    for index in range(1, total + 1):
        try:
            component = components.Item(index)
        except Exception:
            continue
        try:
            component.VisProperties.SetShow(1 if show else 0)
            count += 1
        except Exception:
            pass
        # Recurse into child products; a part's Products access fails harmlessly.
        try:
            children = component.Products
            child_total = int(children.Count)
        except Exception:
            continue
        for child_index in range(1, child_total + 1):
            try:
                count += _set_product_visible(children.Item(child_index), show)
            except Exception:
                pass
    return count


def _set_part_visible(part: Any, show: bool = True) -> int:
    count = 0
    try:
        bodies = part.Bodies
        total = int(bodies.Count)
    except Exception:
        return 0
    for index in range(1, total + 1):
        try:
            body = bodies.Item(index)
            body.VisProperties.SetShow(1 if show else 0)
            count += 1
        except Exception:
            pass
    return count


def _show_all(doc: Any, show: bool = True) -> int:
    count = 0
    product = _get(doc, "Product")
    if product is not None:
        count += _set_product_visible(product, show)
    part = _get(doc, "Part")
    if part is not None:
        count += _set_part_visible(part, show)
    return count


class CATIAClient:
    """Drive one CATIA automation session for a batch."""

    def __init__(
        self,
        app: Any | None = None,
        *,
        visible: bool = True,
        display_alerts: bool = False,
        display_file_alerts: bool = False,
    ) -> None:
        if app is None:
            try:
                import win32com.client  # type: ignore
            except ImportError as error:
                raise CatiaError(
                    "pywin32 is required on Windows; install it with "
                    "`pip install pywin32` or use the packaged Windows build."
                ) from error
            try:
                app = win32com.client.Dispatch("CATIA.Application")
            except Exception as error:
                raise CatiaError(
                    "Cannot start/attach to CATIA.Application. "
                    "Check that CATIA V5 is installed and licensed on this Windows machine."
                ) from error
        self.app = app
        self._owns_app = app is not None  # never Quit a user's CATIA session
        self.preserve_document: Any | None = None
        self.version = str(_get(app, "Version", "") or "")
        _set(app, "Visible", bool(visible))
        _set(app, "DisplayAlerts", bool(display_alerts))
        _set(app, "DisplayFileAlerts", bool(display_file_alerts))

    # -- document handling -------------------------------------------------

    def open_document(self, path: Path) -> Any:
        try:
            return self.app.Documents.Open(str(path))
        except Exception as error:
            raise CatiaError(f"Cannot open {path}: {error}") from error

    def _close_document(self, doc: Any) -> None:
        try:
            doc.Close()
        except Exception:
            # The images are already written; do not turn a successful render
            # into a failure just because cleanup/prompt handling failed.
            pass

    def close(self) -> None:
        # Do not Quit CATIA: the user may have other documents/windows open.
        return None

    def restore_active_document(self, doc: Any) -> bool:
        """Best-effort restore of the document that was active before a batch."""
        if doc is None:
            return False
        try:
            self.app.ActiveDocument = doc
            return True
        except Exception:
            pass
        try:
            doc.Activate()
            return True
        except Exception:
            return False

    # -- rendering ----------------------------------------------------------

    def render_file(self, source: Path, out_dir: Path, options: RenderOptions) -> FileResult:
        out_dir.mkdir(parents=True, exist_ok=True)
        doc = None
        window = None
        viewer = None
        old_background: tuple[float, float, float] | None = None
        old_fullscreen: bool | None = None
        old_width: int | None = None
        old_height: int | None = None
        window_resized = False
        projection_ok = True
        warnings: list[str] = []
        result_show_count = 0
        pre_saved = True
        started = time.monotonic()
        result: FileResult | None = None
        views: list[ViewResult] = []

        try:
            doc = self.open_document(source)
            is_preserved = doc is self.preserve_document
            # If the document was already dirty, closing it after our camera
            # changes could discard the user's unsaved edits.  Leave it open in
            # that rare case and report it.
            pre_saved = bool(_get(doc, "Saved", True))
            if options.show_all:
                result_show_count = _show_all(doc, True)
                if result_show_count == 0:
                    warnings.append(
                        "show_all: no component/body visibility was applied "
                        "(not a Product/Part, or visibility is not exposed)"
                    )

            window = self.app.ActiveWindow
            viewer = window.ActiveViewer

            old_background = _background_tuple(viewer)
            old_fullscreen = _get(viewer, "FullScreen", None)
            old_width = _get(window, "Width", None)
            old_height = _get(window, "Height", None)

            if options.width and options.height:
                if not _set(window, "Width", int(options.width)):
                    warnings.append("Could not set CATIA window width; using current size.")
                if not _set(window, "Height", int(options.height)):
                    warnings.append("Could not set CATIA window height; using current size.")
                window_resized = True
                _set(viewer, "FullScreen", False)
            else:
                _set(viewer, "FullScreen", True)

            if not _set_background(viewer, (1.0, 1.0, 1.0)):
                warnings.append("Could not set a white background; CATIA kept its current background.")

            try:
                doc.Selection.Clear()
            except Exception:
                pass

            for view in VIEWS:
                camera, camera_label = resolve_camera(doc, view)
                viewer.Viewpoint3D = camera.Viewpoint3D
                if not _set_parallel(viewer.Viewpoint3D):
                    projection_ok = False
                viewer.Reframe()
                try:
                    self.app.RefreshDisplay = True
                except Exception:
                    pass
                viewer.Update()
                time.sleep(0.05)

                bmp = out_dir / f".{view.key}.tmp.bmp"
                png = out_dir / view.filename
                try:
                    viewer.CaptureToFile(CAT_CAPTURE_FORMAT_BMP, str(bmp))
                    convert_bmp_to_png(bmp, png)
                    bbox = nonwhite_bbox(png)
                    if bbox is None:
                        raise RenderError(
                            f"{view.label}: capture is blank/white; "
                            "the model may be hidden, empty, or outside the view"
                        )
                    from PIL import Image

                    with Image.open(png) as image:
                        width, height = image.size
                    views.append(
                        ViewResult(
                            key=view.key,
                            label=view.label,
                            filename=view.filename,
                            path=str(png),
                            width=width,
                            height=height,
                            camera=view.camera_name,
                            camera_label=camera_label,
                            bytes=png.stat().st_size,
                            content_bbox=bbox,
                        )
                    )
                finally:
                    bmp.unlink(missing_ok=True)

            if not projection_ok:
                warnings.append(
                    "Could not force parallel projection for every view; "
                    "at least one image may be perspective."
                )

            contact = None
            if options.contact_sheet:
                contact = make_contact_sheet(
                    [view.to_dict() for view in views],
                    out_dir / "_contact_sheet.png",
                    title=source.stem,
                )

            result = FileResult(
                source=str(source),
                output_dir=str(out_dir),
                status="ok",
                views=views,
                contact_sheet=str(contact) if contact else None,
                show_all_count=result_show_count,
                warnings=warnings,
                duration_s=time.monotonic() - started,
            )
        except Exception as error:
            result = FileResult(
                source=str(source),
                output_dir=str(out_dir),
                status="error",
                views=views,
                show_all_count=result_show_count,
                warnings=warnings,
                error=f"{type(error).__name__}: {error}",
                duration_s=time.monotonic() - started,
            )
        finally:
            if viewer is not None:
                if old_background is not None:
                    _set_background(viewer, old_background)
                if isinstance(old_fullscreen, bool):
                    _set(viewer, "FullScreen", old_fullscreen)
                if window_resized and window is not None:
                    if old_width is not None:
                        _set(window, "Width", int(old_width))
                    if old_height is not None:
                        _set(window, "Height", int(old_height))
            if doc is not None and not is_preserved:
                if pre_saved:
                    try:
                        doc.Close()
                    except Exception:
                        if result is not None:
                            result.warnings.append("Could not close the CATIA document cleanly.")
                elif result is not None:
                    result.warnings.append(
                        "Document was already dirty; left open to avoid discarding unsaved changes."
                    )
            elif doc is self.preserve_document and result is not None:
                result.warnings.append("Active document preserved open.")

        if result is None:
            # Should be unreachable: every path now produces a result.
            result = FileResult(
                source=str(source),
                output_dir=str(out_dir),
                status="error",
                error="Rendering stopped before producing a result",
                duration_s=time.monotonic() - started,
            )
        return result
