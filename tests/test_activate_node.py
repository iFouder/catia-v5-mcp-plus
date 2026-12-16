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


class _Component:
    def __init__(self, name, fail=False):
        self.Name = name
        self.fail = fail
        self.activate_count = 0

    def Activate2(self):
        self.activate_count += 1
        if self.fail:
            raise RuntimeError("toggle: node already active")
        return None


class _Product:
    def __init__(self, components):
        self.Products = _Products(components)


class _Connection:
    def __init__(self, components, product_error=None):
        self.product = _Product(components)
        self.product_error = product_error
        self.refreshed = 0

    def get_active_product(self):
        if self.product_error is not None:
            raise self.product_error
        return self.product

    def refresh_display(self):
        self.refreshed += 1


def _tools(components, **connection_kwargs):
    connection = _Connection(components, **connection_kwargs)
    return ActivateNodeTools(connection), connection


def test_activates_all_components():
    tools, connection = _tools([_Component("Part1.1"), _Component("Part2.1")])
    result = json.loads(tools.execute("catia_activate_node", {}))

    assert [entry["name"] for entry in result] == ["Part1.1", "Part2.1"]
    assert [entry["status"] for entry in result] == ["activated", "activated"]
    assert connection.refreshed == 1


def test_activates_single_component_by_name():
    first = _Component("Part1.1")
    second = _Component("Part2.1")
    tools, connection = _tools([first, second])
    result = json.loads(tools.execute("catia_activate_node", {"component_name": "Part2.1"}))

    assert [entry["name"] for entry in result] == ["Part2.1"]
    assert second.activate_count == 1
    assert first.activate_count == 0
    assert connection.refreshed == 1


def test_missing_component_raises():
    tools, _ = _tools([_Component("Part1.1")])
    with pytest.raises(ValueError, match="not found"):
        tools.execute("catia_activate_node", {"component_name": "Missing.1"})


def test_toggle_error_is_reported_per_component():
    tools, connection = _tools([_Component("Part1.1"), _Component("Part2.1", fail=True)])
    result = json.loads(tools.execute("catia_activate_node", {}))

    assert result[0]["status"] == "activated"
    assert result[1]["status"] == "error"
    assert "toggle" in result[1]["error"]
    assert connection.refreshed == 1


def test_empty_assembly_returns_message():
    tools, connection = _tools([])
    assert tools.execute("catia_activate_node", {}) == "No components in the active assembly"
    assert connection.refreshed == 0


def test_non_product_document_raises():
    tools, _ = _tools([], product_error=RuntimeError("Active document is not a Product document"))
    with pytest.raises(RuntimeError, match="not a Product"):
        tools.execute("catia_activate_node", {})


def test_server_exposes_tool_and_keeps_it_out_of_read_only():
    full = CATIAMCPServer()
    assert len(full._tool_router) == 116
    assert "catia_activate_node" in full._tool_router

    read_only = CATIAMCPServer(read_only=True)
    assert "catia_activate_node" not in read_only._tool_router
