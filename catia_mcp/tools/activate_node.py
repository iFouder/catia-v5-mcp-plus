"""Activate CATIA V5 CGR assembly nodes.

This is the automation equivalent of the GUI "Activate Node" context-menu
command.  When CATIA is configured with the Cache System (CGR) and product
visualization is off, components inserted with ``AddComponentsFromFiles`` can
remain deactivated (wireframe or invisible).  Calling ``Activate2()`` on each
top-level component makes its geometry visible.

Key points:

* Use ``Activate2()``, not ``Activate()``; on the CATIA build this tool was
  written against, only ``Activate2()`` is available.
* ``Activate2()`` is a toggle.  Calling it on an already-active node raises;
  that error is reported per component and usually means the node was already
  visible, so it is not necessarily a failure.
* Material licenses are not required for activation; this works with MD2-class
  seats.  Early-bound pywin32 ``gen_py`` caches can hide dynamic CATIA
  properties, so use the project's normal late-bound connection (or clear the
  cache) if ``Product``/``Activate2`` do not resolve.

Author: h0057 / WorkBuddy CATIA benchmark
License: MIT
"""

from __future__ import annotations

import json
from typing import Any

TOOL_NAME = "catia_activate_node"

TOOL_DEFINITION: dict[str, Any] = {
    "name": TOOL_NAME,
    "description": (
        "Activate CGR assembly nodes so their geometry becomes visible. "
        "Required when the CATIA cache system (CGR) is enabled and 'product "
        "visualization' is off: inserted components show only as faint wireframe "
        "or nothing until their node is activated. This is the API equivalent of "
        "the 'Activate Node' context-menu command. IMPORTANT: Activate2() toggles "
        "state, so call it only on nodes that are currently deactivated. Call on "
        "all components when component_name is omitted."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "component_name": {
                "type": "string",
                "description": (
                    "Name of the component node to activate (e.g. 'Part1.1'). "
                    "If omitted, activates all components in the active assembly."
                ),
            },
        },
    },
}


class ActivateNodeTools:
    """catia-mcp compatible tool module exposing ``catia_activate_node``."""

    def __init__(self, connection: Any) -> None:
        self.conn = connection

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        return [TOOL_DEFINITION]

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> str:
        if tool_name == TOOL_NAME:
            return self.activate_node(arguments.get("component_name"))
        raise ValueError(f"Unknown tool in ActivateNodeTools: {tool_name}")

    def activate_node(self, component_name: str | None = None) -> str:
        """Activate one component (by name) or all components in the assembly.

        Uses ``Product.Activate2()`` (not ``Activate()``, which is unavailable
        in CATIA V5 B28).  ``Activate2()`` is a *toggle*: a second call on an
        already-active node raises an error, which is reported per-component.
        """
        product = self.conn.get_active_product()
        products = product.Products

        if component_name:
            try:
                comp = products.Item(component_name)
            except Exception as error:
                raise ValueError(
                    f"Component '{component_name}' not found in active assembly: {error}"
                ) from error
            targets: list[tuple[str, Any]] = [(component_name, comp)]
        else:
            targets = []
            for index in range(1, products.Count + 1):
                comp = products.Item(index)
                targets.append((comp.Name, comp))

        if not targets:
            return "No components in the active assembly"

        results: list[dict[str, Any]] = []
        for name, comp in targets:
            entry: dict[str, Any] = {"name": name}
            try:
                comp.Activate2()
                entry["status"] = "activated"
            except Exception as error:
                # Toggle semantics: an error usually means the node was already
                # active (or cannot be activated).  Report it verbatim.
                entry["status"] = "error"
                entry["error"] = str(error)
            results.append(entry)

        try:
            self.conn.refresh_display()
        except Exception:
            pass
        return json.dumps(results, indent=2, ensure_ascii=False)
