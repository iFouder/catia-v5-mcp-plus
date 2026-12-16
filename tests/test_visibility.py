"""Offline tests for hide/show bodies and components (no CATIA/Windows needed)."""

from catia_mcp.tools.visibility import VisibilityTools


class Collection:
    def __init__(self, items):
        self._items = list(items)
        self.Count = len(self._items)

    def Item(self, index):
        return self._items[index - 1]


class Obj:
    def __init__(self, name, visible=True):
        self.Name = name
        self.Visible = visible


class Selection:
    def __init__(self):
        self.added = []
        self.shown = None
        self.last_show = None

    def Clear(self):
        self.added.clear()

    def Add(self, obj):
        self.added.append(obj)

    @property
    def VisProperties(self):
        return self

    def SetShow(self, value):
        self.shown = value
        self.last_show = value
        if self.added:
            self.added[-1].Visible = value == 0


class Connection:
    def __init__(self, part=None, product=None):
        self.part = part
        self.product = product
        self.hso = Selection()
        self.refreshes = 0

    def refresh_display(self):
        self.refreshes += 1

    def get_active_part(self):
        if self.part is None:
            raise RuntimeError("Active document is not a Part document.")
        return self.part

    def get_active_product(self):
        if self.product is None:
            raise RuntimeError("Active document is not a Product document.")
        return self.product


class Part:
    def __init__(self, bodies):
        self.Bodies = Collection(bodies)
        self.MainBody = bodies[0]


class Product:
    def __init__(self, components):
        self.Components = Collection(components)


def test_hide_body_sets_show_1_and_refreshes():
    body = Obj("Body.2")
    conn = Connection(part=Part([Obj("PartBody"), body]))
    result = VisibilityTools(conn).execute(
        "catia_hide_show_body", {"body_name": "Body.2", "visible": False}
    )
    assert result["ok"] is True
    assert result["data"]["visibility_before"] is True
    assert result["data"]["visibility_after"] is False
    assert conn.hso.last_show == 1
    assert conn.refreshes == 1


def test_show_body_sets_show_0():
    body = Obj("Body.2", visible=False)
    conn = Connection(part=Part([Obj("PartBody"), body]))
    result = VisibilityTools(conn).execute(
        "catia_hide_show_body", {"body_name": "Body.2", "visible": True}
    )
    assert result["ok"] is True
    assert result["data"]["visibility_after"] is True
    assert conn.hso.last_show == 0


def test_missing_body_lists_available_names():
    conn = Connection(part=Part([Obj("PartBody"), Obj("Body.2")]))
    result = VisibilityTools(conn).execute(
        "catia_hide_show_body", {"body_name": "Body.9", "visible": False}
    )
    assert result["ok"] is False
    assert result["code"] == "BODY_NOT_FOUND"
    assert result["effects"]["modified"] is False
    assert "Body.2" in result["data"]["available"]
    assert "Body.9" in result["data"]["requested"]


def test_body_tool_on_product_returns_wrong_document_type():
    conn = Connection(product=Product([Obj("Plate1")]))
    result = VisibilityTools(conn).execute(
        "catia_hide_show_body", {"body_name": "Plate1", "visible": False}
    )
    assert result["ok"] is False
    assert result["code"] == "WRONG_DOCUMENT_TYPE"


def test_hide_component_sets_show_1():
    component = Obj("Bracket")
    conn = Connection(product=Product([Obj("Assembly"), component]))
    result = VisibilityTools(conn).execute(
        "catia_hide_show_component",
        {"component_name": "Bracket", "visible": False},
    )
    assert result["ok"] is True
    assert result["data"]["kind"] == "component"
    assert result["data"]["visibility_after"] is False
    assert conn.hso.last_show == 1


def test_missing_component_lists_available_names():
    conn = Connection(product=Product([Obj("Assembly"), Obj("Plate1")]))
    result = VisibilityTools(conn).execute(
        "catia_hide_show_component",
        {"component_name": "Missing", "visible": True},
    )
    assert result["ok"] is False
    assert result["code"] == "COMPONENT_NOT_FOUND"
    assert "Plate1" in result["data"]["available"]


def test_component_tool_on_part_returns_wrong_document_type():
    conn = Connection(part=Part([Obj("PartBody")]))
    result = VisibilityTools(conn).execute(
        "catia_hide_show_component", {"component_name": "PartBody", "visible": True}
    )
    assert result["ok"] is False
    assert result["code"] == "WRONG_DOCUMENT_TYPE"


def test_tool_definitions_are_exposed():
    definitions = VisibilityTools(Connection()).get_tool_definitions()
    names = {definition["name"] for definition in definitions}
    assert names == {"catia_hide_show_body", "catia_hide_show_component"}
