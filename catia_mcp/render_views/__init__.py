"""Batch seven-view rendering for CATProduct/3DXML files in CATIA V5.

This package is the reusable renderer core used by the ``catia_render_views``
MCP tool.  It keeps the same behaviour as the standalone CLI: CATIA opens the
files, the renderer selects the seven cameras, writes PNGs/contact sheet and a
manifest/summary.
"""

from .batch import run_batch
from .catia_client import CATIAClient
from .models import FileResult, RenderOptions, ViewResult

__all__ = ["CATIAClient", "FileResult", "RenderOptions", "ViewResult", "run_batch"]
__version__ = "1.0.0"
