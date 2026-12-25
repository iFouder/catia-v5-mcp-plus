import json

import pytest

from catia_mcp.server import CATIAMCPServer
from catia_mcp.tools.activate_node import ActivateNodeTools


class _Products:
    def __init__(self, components):
        self._items = list(components)
        self.Count = len(self._items)

    def Item(self, key):
        if isinstance(key, int):
            return self._items[key - 1]
        for component in self._items:
            if component.Name == key:
                return component
        raise KeyError(key)


class _Node:
    def __init__(
        self,
        name,
        children=(),
        shape="Shape 1",
        fail=False,
        fail_deactivate=False,
    ):
        self.Name = name
        self.Products = _Products(list(children))
        self._shape = shape
        self.fail = fail
        self.fail_deactivate = fail_deactivate
        self.activate_count = 0
        self.deactivate_count = 0

    def ActivateDefaultShape(self):
        self.activate_count += 1
        if self.fail:
            raise RuntimeError("activate failed")

    def DesactivateDefaultShape(self):
        self.deactivate_count += 1
        if self.fail_deactivate:
            raise RuntimeError("deactivate failed")

    def GetActiveShapeName(self):
        return self._shape


class _Product:
    def __init__(self, components):
        self.Products = _Products(components)


class _Connection:
    def __init__(self, root, product_error=None):
        self.root = root
        self.product_error = product_error
        self.refreshed = 0

    def get_active_product(self):
        if self.product_error is not None:
            raise self.product_error
        return self.root

    def refresh_display(self):
        self.refreshed += 1


def _tools(root, **connection_kwargs):
    connection = _Connection(root, **connection_kwargs)
    return ActivateNodeTools(connection), connection


def _assembly():
    leaf = _Node("Part1.1.1", shape="")
    sub = _Node("Sub1.1", [leaf], shape="")
    top1 = _Node("Part1.1", [sub])
    top2 = _Node("Part2.1", shape="Body-2")
    return _Product([top1, top2]), top1, top2


def test_activate_all_recursively():
    root, _, _ = _assembly()
    tools, connection = _tools(root)
    result = json.loads(tools.execute("catia_activate_node", {}))

    assert [entry["name"] for entry in result] == [
        "Part1.1",
        "Part1.1/Sub1.1",
        "Part1.1/Sub1.1/Part1.1.1",
        "Part2.1",
    ]
    assert [entry["status"] for entry in result] == ["activated"] * 4
    assert [entry["active_shape"] for entry in result] == [
        "Shape 1",
        "",
        "",
        "Body-2",
    ]
    assert connection.refreshed == 1


def test_deactivate_all_recursively():
    root, _, _ = _assembly()
    tools, connection = _tools(root)
    result = json.loads(tools.execute("catia_deactivate_node", {}))

    assert [entry["status"] for entry in result] == ["deactivated"] * 4
    assert all(
        node.deactivate_count == 1
        for node in (
            root.Products.Item(1),
            root.Products.Item(1).Products.Item(1),
            root.Products.Item(1).Products.Item(1).Products.Item(1),
            root.Products.Item(2),
        )
    )
    assert connection.refreshed == 1


def test_activate_single_component_includes_descendants():
    root, top1, top2 = _assembly()
    tools, connection = _tools(root)
    result = json.loads(tools.execute("catia_activate_node", {"component_name": "Part1.1"}))

    assert [entry["name"] for entry in result] == [
        "Part1.1",
        "Part1.1/Sub1.1",
        "Part1.1/Sub1.1/Part1.1.1",
    ]
    assert top1.activate_count == 1
    assert top2.activate_count == 0
    assert connection.refreshed == 1


def test_deactivate_single_component():
    root, top1, top2 = _assembly()
    tools, _ = _tools(root)
    result = json.loads(tools.execute("catia_deactivate_node", {"component_name": "Part1.1"}))

    assert [entry["name"] for entry in result] == [
        "Part1.1",
        "Part1.1/Sub1.1",
        "Part1.1/Sub1.1/Part1.1.1",
    ]
    assert all(entry["status"] == "deactivated" for entry in result)
    assert top2.deactivate_count == 0


def test_idempotent_activation():
    root, _, _ = _assembly()
    tools, _ = _tools(root)
    first = json.loads(tools.execute("catia_activate_node", {}))
    second = json.loads(tools.execute("catia_activate_node", {}))

    assert all(entry["status"] == "activated" for entry in first + second)
    assert not any("error" in entry for entry in first + second)
    assert root.Products.Item(1).activate_count == 2


def test_missing_component_raises():
    root, _, _ = _assembly()
    tools, connection = _tools(root)
    with pytest.raises(ValueError, match="not found"):
        tools.execute("catia_activate_node", {"component_name": "Missing.1"})
    assert connection.refreshed == 0


def test_empty_assembly_returns_message():
    root = _Product([])
    tools, connection = _tools(root)
    assert tools.execute("catia_activate_node", {}) == "No components in the active assembly"
    assert connection.refreshed == 0


def test_non_product_document_raises():
    root, _, _ = _assembly()
    tools, _ = _tools(root, product_error=RuntimeError("Active document is not a Product document"))
    with pytest.raises(RuntimeError, match="not a Product"):
        tools.execute("catia_activate_node", {})


def test_per_node_errors_continue_and_read_shape():
    root, top1, top2 = _assembly()
    top1.fail = True
    tools, connection = _tools(root)
    result = json.loads(tools.execute("catia_activate_node", {}))

    assert result[0]["status"] == "error"
    assert "activate failed" in result[0]["error"]
    assert result[0]["active_shape"] == "Shape 1"
    assert result[1]["status"] == "activated"
    assert result[-1]["status"] == "activated"
    assert connection.refreshed == 1


def test_server_exposes_both_tools_and_keeps_them_out_of_read_only():
    full = CATIAMCPServer()
    assert len(full._tool_router) == 120
    assert "vehicle_layout_validate" in full._tool_router
    assert "catia_activate_node" in full._tool_router
    assert "catia_deactivate_node" in full._tool_router

    read_only = CATIAMCPServer(read_only=True)
    assert "catia_activate_node" not in read_only._tool_router
    assert "catia_deactivate_node" not in read_only._tool_router
