"""Hide/show tools for CATIA V5 bodies and assembly components.

Visibility is applied through CATIA's selection + VisProperties (the same
mechanism as the GUI "Hide"/"Show" commands), so the feature is not deleted
and the undo/history of the document is not involved.  Bodies are looked up
in the active Part; components in the active Product's top-level component
collection.

These are deliberately thin wrappers: if CATIA refuses a particular object
(or the document is not the expected type), the tool returns a structured
error instead of guessing.
"""

from __future__ import annotations

from typing import Any

from catia_mcp.connection import CATIAConnection
from catia_mcp.results import operation_result


def _find_by_name(collection: Any, name: str) -> Any | None:
    """Return the first item in a 1-based COM collection whose Name matches."""
    if collection is None:
        return None
    try:
        count = collection.Count
    except Exception:
        return None
    for idx in range(1, count + 1):
        try:
            item = collection.Item(idx)
            if getattr(item, "Name", None) == name:
                return item
        except Exception:
            # One unreadable item should not hide the rest of the tree.
            continue
    return None


def _names(collection: Any, limit: int = 30) -> list[str]:
    if collection is None:
        return []
    try:
        count = collection.Count
    except Exception:
        return []
    out: list[str] = []
    for idx in range(1, min(count, limit) + 1):
        try:
            out.append(str(collection.Item(idx).Name))
        except Exception:
            continue
    if count > limit:
        out.append(f"... ({count - limit} more)")
    return out


def _read_visible(obj: Any) -> bool | None:
    """Read CATIA's Visible property when it is exposed; otherwise None."""
    try:
        value = obj.Visible
        return bool(value)
    except Exception:
        return None


def _apply_visibility(conn: CATIAConnection, obj: Any, visible: bool) -> None:
    """Hide/show *obj* through the current selection."""
    selection = conn.hso
    selection.Clear()
    try:
        selection.Add(obj)
        # CatVisPropertyShowType: 0 = show, 1 = don't show.
        selection.VisProperties.SetShow(0 if visible else 1)
    finally:
        try:
            selection.Clear()
        except Exception:
            pass
    conn.refresh_display()


def _wrong_document(tool: str, expected: str, error: Exception) -> dict[str, Any]:
    return operation_result(
        tool=tool,
        ok=False,
        code="WRONG_DOCUMENT_TYPE",
        message=(
            f"This tool needs an active {expected}. The active document did not "
            f"provide one: {error}"
        ),
        data={},
        modified=False,
    )


class VisibilityTools:
    """Tools for showing/hiding Bodies (Part) and components (Assembly)."""

    def __init__(self, connection: CATIAConnection) -> None:
        self.conn = connection

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "catia_hide_show_body",
                "description": (
                    "Show or hide a Body in the active Part's 3D view. This does "
                    "not delete the body or change its features. The body is "
                    "found by Name in Part.Bodies (including the main body, "
                    "often named 'PartBody'). If CATIA does not expose a readable "
                    "Visible property, the call still reports that the command "
                    "was accepted; verify in the 3D view or with a screenshot."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "body_name": {
                            "type": "string",
                            "description": "Body name, e.g. 'Body.2' or 'PartBody'.",
                        },
                        "visible": {
                            "type": "boolean",
                            "description": "true = show, false = hide.",
                        },
                    },
                    "required": ["body_name", "visible"],
                },
            },
            {
                "name": "catia_hide_show_component",
                "description": (
                    "Show or hide a top-level component in the active Product "
                    "(assembly) 3D view. This does not delete the component. "
                    "Only top-level components are addressed; nested components "
                    "are not expanded in this version."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "component_name": {
                            "type": "string",
                            "description": "Top-level component name, e.g. 'Bracket' or 'Plate1'.",
                        },
                        "visible": {
                            "type": "boolean",
                            "description": "true = show, false = hide.",
                        },
                    },
                    "required": ["component_name", "visible"],
                },
            },
        ]

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if tool_name == "catia_hide_show_body":
            return self._hide_show_body(arguments)
        if tool_name == "catia_hide_show_component":
            return self._hide_show_component(arguments)
        raise ValueError(f"Unknown visibility tool: {tool_name}")

    # ── bodies ────────────────────────────────────────────────────────────
    def _hide_show_body(self, args: dict[str, Any]) -> dict[str, Any]:
        tool = "catia_hide_show_body"
        name = args["body_name"]
        visible = args["visible"]
        try:
            part = self.conn.get_active_part()
        except Exception as error:
            return _wrong_document(tool, "a Part document", error)

        body = _find_by_name(part.Bodies, name)
        if body is None:
            main = getattr(part, "MainBody", None)
            if main is not None and getattr(main, "Name", None) == name:
                body = main
        if body is None:
            available = _names(part.Bodies)
            return operation_result(
                tool=tool,
                ok=False,
                code="BODY_NOT_FOUND",
                message=(
                    f"Body '{name}' was not found in the active Part. "
                    f"Available bodies: {', '.join(available) or '(none)'}"
                ),
                data={"requested": name, "available": available},
                modified=False,
            )

        before = _read_visible(body)
        try:
            _apply_visibility(self.conn, body, visible)
        except Exception as error:
            return operation_result(
                tool=tool,
                ok=False,
                code="COM_ERROR",
                message=(
                    f"CATIA rejected the visibility change for Body "
                    f"'{getattr(body, 'Name', name)}': {error}"
                ),
                data={"body": getattr(body, "Name", name), "visible": visible},
                modified=None,
            )

        after = _read_visible(body)
        warnings: list[str] = []
        if before is not None and after is not None and before == after:
            warnings.append(
                "CATIA reported the same visibility before and after; "
                "verify in the 3D view."
            )
        if after is None:
            warnings.append(
                "CATIA did not expose a readable Visible property; the command "
                "was accepted. Verify in the 3D view or with a screenshot."
            )
        state = "shown" if visible else "hidden"
        return operation_result(
            tool=tool,
            ok=True,
            code="OK",
            message=f"Body '{getattr(body, 'Name', name)}' is now {state}.",
            data={
                "kind": "body",
                "name": getattr(body, "Name", name),
                "visible": visible,
                "visibility_before": before,
                "visibility_after": after,
            },
            modified=True,
            warnings=warnings,
        )

    # ── components ────────────────────────────────────────────────────────
    def _hide_show_component(self, args: dict[str, Any]) -> dict[str, Any]:
        tool = "catia_hide_show_component"
        name = args["component_name"]
        visible = args["visible"]
        try:
            product = self.conn.get_active_product()
        except Exception as error:
            return _wrong_document(tool, "a Product (assembly) document", error)

        component = _find_by_name(product.Components, name)
        if component is None:
            available = _names(product.Components)
            return operation_result(
                tool=tool,
                ok=False,
                code="COMPONENT_NOT_FOUND",
                message=(
                    f"Component '{name}' was not found among the top-level "
                    f"components of the active Product. "
                    f"Available: {', '.join(available) or '(none)'}"
                ),
                data={"requested": name, "available": available},
                modified=False,
            )

        before = _read_visible(component)
        try:
            _apply_visibility(self.conn, component, visible)
        except Exception as error:
            return operation_result(
                tool=tool,
                ok=False,
                code="COM_ERROR",
                message=(
                    f"CATIA rejected the visibility change for component "
                    f"'{getattr(component, 'Name', name)}': {error}"
                ),
                data={
                    "component": getattr(component, "Name", name),
                    "visible": visible,
                },
                modified=None,
            )

        after = _read_visible(component)
        warnings: list[str] = []
        if before is not None and after is not None and before == after:
            warnings.append(
                "CATIA reported the same visibility before and after; "
                "verify in the 3D view."
            )
        if after is None:
            warnings.append(
                "CATIA did not expose a readable Visible property; the command "
                "was accepted. Verify in the 3D view or with a screenshot."
            )
        state = "shown" if visible else "hidden"
        return operation_result(
            tool=tool,
            ok=True,
            code="OK",
            message=(
                f"Component '{getattr(component, 'Name', name)}' is now {state}."
            ),
            data={
                "kind": "component",
                "name": getattr(component, "Name", name),
                "visible": visible,
                "visibility_before": before,
                "visibility_after": after,
            },
            modified=True,
            warnings=warnings,
        )
