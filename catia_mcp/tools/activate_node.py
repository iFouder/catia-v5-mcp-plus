"""catia_activate_node / catia_deactivate_node - CATIA V5 Terminal Node tools.

Equivalent of the CATIA V5 GUI commands:
  * Activate Terminal Node   (激活端节点)
  * Deactivate Terminal Node (取消激活端节点)

These make assembly components' geometry visible/visible again when CATIA is
configured with the Cache System (CGR) and "product visualization" is off.

CRITICAL API NOTE
-----------------
The correct COM methods are ``Product.ActivateDefaultShape()`` and
``Product.DesactivateDefaultShape()`` (note CATIA's own spelling "Desactivate"),
applied recursively over the product tree -- exactly what pycatia's
``Product.activate_terminal_node()`` does.  An earlier version of this tool
mistakenly used ``Product.Activate2()``; that method does NOT exist on CATIA V5
components (verified via GetTypeInfo on CATIA V5 B28: components expose only
ActivateDefaultShape / DesactivateDefaultShape / ActivateShape /
DesactivateShape / ChangeComponentState).  Both shape commands are idempotent
-- safe to call on already-active / already-inactive nodes.

Author: h0057 / WorkBuddy CATIA benchmark
License: MIT
"""

from __future__ import annotations

import json
from typing import Any

TOOL_NAME = "catia_activate_node"
DEACTIVATE_TOOL_NAME = "catia_deactivate_node"

ACTIVATE_DESCRIPTION = (
    "Activate Terminal Node (激活端节点): makes CGR assembly components' geometry "
    "visible. Required when CATIA's cache system (CGR) is enabled and 'product "
    "visualization' is off, so inserted components show only as faint wireframe or "
    "nothing until their terminal node is activated. Equivalent to the GUI "
    "'Activate Terminal Node' command: recursively calls Product.ActivateDefaultShape() "
    "on the target node and all its descendants. Idempotent. Call on all components "
    "when component_name is omitted."
)

DEACTIVATE_DESCRIPTION = (
    "Deactivate Terminal Node (取消激活端节点): exact inverse of catia_activate_node. "
    "Recursively calls Product.DesactivateDefaultShape() on the target node and all its "
    "descendants, hiding their loaded shape geometry (the GUI 'Deactivate Terminal Node' "
    "command). Idempotent. Call on all components when component_name is omitted."
)

_COMPONENT_PROP = {
    "component_name": {
        "type": "string",
        "description": (
            "Name of the component node (e.g. 'Part1.1'). If omitted, applies "
            "recursively to ALL components in the active assembly."
        ),
    },
}

TOOL_DEFINITION: dict[str, Any] = {
    "name": TOOL_NAME,
    "description": ACTIVATE_DESCRIPTION,
    "inputSchema": {"type": "object", "properties": dict(_COMPONENT_PROP)},
}

DEACTIVATE_TOOL_DEFINITION: dict[str, Any] = {
    "name": DEACTIVATE_TOOL_NAME,
    "description": DEACTIVATE_DESCRIPTION,
    "inputSchema": {"type": "object", "properties": dict(_COMPONENT_PROP)},
}


class ActivateNodeTools:
    """catia-mcp compatible tool module exposing both terminal-node commands."""

    def __init__(self, connection: Any) -> None:
        self.conn = connection

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        return [TOOL_DEFINITION, DEACTIVATE_TOOL_DEFINITION]

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> str:
        if tool_name == TOOL_NAME:
            return self.activate_node(arguments.get("component_name"))
        if tool_name == DEACTIVATE_TOOL_NAME:
            return self.deactivate_node(arguments.get("component_name"))
        raise ValueError(f"Unknown tool in ActivateNodeTools: {tool_name}")

    def terminal_node(self, component_name: str | None, activate: bool) -> str:
        """Activate/Deactivate Terminal Node, recursive over the product tree.

        Uses Product.ActivateDefaultShape() / DesactivateDefaultShape() -- the
        real API behind the GUI commands.  Both are idempotent, so re-calling on
        an already-active (or already-inactive) node is harmless.
        """
        method = "ActivateDefaultShape" if activate else "DesactivateDefaultShape"
        action = "activated" if activate else "deactivated"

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

        def walk(node: Any, path: str) -> None:
            entry: dict[str, Any] = {"name": path}
            try:
                getattr(node, method)()
                entry["status"] = action
            except Exception as error:
                entry["status"] = "error"
                entry["error"] = str(error)
            try:
                entry["active_shape"] = str(node.GetActiveShapeName())
            except Exception:
                pass
            results.append(entry)
            try:
                children = node.Products
                for index in range(1, children.Count + 1):
                    child = children.Item(index)
                    try:
                        child_name = child.Name
                    except Exception:
                        child_name = f"child{index}"
                    walk(child, f"{path}/{child_name}")
            except Exception:
                pass

        for name, comp in targets:
            walk(comp, name)

        try:
            self.conn.refresh_display()
        except Exception:
            pass
        return json.dumps(results, indent=2, ensure_ascii=False)

    def activate_node(self, component_name: str | None = None) -> str:
        """Activate Terminal Node (ActivateDefaultShape, recursive)."""
        return self.terminal_node(component_name, activate=True)

    def deactivate_node(self, component_name: str | None = None) -> str:
        """Deactivate Terminal Node (DesactivateDefaultShape, recursive)."""
        return self.terminal_node(component_name, activate=False)
