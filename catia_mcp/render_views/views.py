"""The seven CATIA cameras and their output naming.

CATIA's first seven Camera3D objects are predefined (documentation and pycatia):
1 iso, 2 front, 3 back, 4 left, 5 right, 6 top, 7 bottom.  We prefer the
names and fall back to those indexes for older/localized documents.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .errors import CatiaError


@dataclass(frozen=True)
class View:
    key: str
    filename: str
    camera_name: str
    camera_index: int
    label: str
    order: int


VIEW_SPECS: tuple[View, ...] = (
    View("left", "01_left.png", "* left", 4, "Left", 1),
    View("right", "02_right.png", "* right", 5, "Right", 2),
    View("front", "03_front.png", "* front", 2, "Front", 3),
    View("back", "04_back.png", "* back", 3, "Back", 4),
    View("top", "05_top.png", "* top", 6, "Top", 5),
    View("bottom", "06_bottom.png", "* bottom", 7, "Bottom", 6),
    View("axis", "07_axis.png", "* iso", 1, "Axis (iso)", 7),
)

VIEWS = VIEW_SPECS


def resolve_camera(doc: Any, view: View) -> tuple[Any, str]:
    """Return (camera, label) for a view.

    CATIA documents normally have the seven built-in cameras.  If a name is
    unavailable, use the documented fixed index.  Never silently return the
    wrong camera: both paths are recorded in the report.
    """
    cameras = doc.Cameras
    try:
        camera = cameras.Item(view.camera_name)
        return camera, view.camera_name
    except Exception:
        pass
    try:
        camera = cameras.Item(view.camera_index)
        return camera, f"index:{view.camera_index}"
    except Exception as error:
        raise CatiaError(
            f"Cannot resolve CATIA camera {view.camera_name!r} "
            f"(index {view.camera_index}): {error}"
        ) from error
