"""Integration-style tests for catia_render_views with fake COM objects."""

from pathlib import Path

from PIL import Image, ImageDraw

from catia_mcp.render_views.views import VIEWS
from catia_mcp.server import READ_ONLY_TOOLS
from catia_mcp.tools.render_views import RenderViewsTools


class FakeViewpoint:
    def __init__(self, name: str = "current") -> None:
        self.name = name
        self.ProjectionMode = None


class FakeCamera:
    def __init__(self, name: str) -> None:
        self.name = name
        self.Viewpoint3D = FakeViewpoint(name)


class FakeCameras:
    def __init__(self) -> None:
        self.by_name = {
            "* iso": FakeCamera("* iso"),
            "* front": FakeCamera("* front"),
            "* back": FakeCamera("* back"),
            "* left": FakeCamera("* left"),
            "* right": FakeCamera("* right"),
            "* top": FakeCamera("* top"),
            "* bottom": FakeCamera("* bottom"),
        }
        self.list = list(self.by_name.values())

    def Item(self, key):
        if isinstance(key, int):
            return self.list[key - 1]
        if key in self.by_name:
            return self.by_name[key]
        raise KeyError(key)


class FakeSelection:
    def __init__(self) -> None:
        self.cleared = False

    def Clear(self) -> None:
        self.cleared = True


class FakeDoc:
    def __init__(self) -> None:
        self.Cameras = FakeCameras()
        self.Selection = FakeSelection()
        self.Product = None
        self.Part = None
        self.Saved = True
        self.closed = False

    def Close(self) -> None:
        self.closed = True


class FakeViewer:
    def __init__(self) -> None:
        self._viewpoint = FakeViewpoint("current")
        self.background = (0.2, 0.2, 0.2)
        self.FullScreen = False
        self.backgrounds: list[tuple[float, float, float]] = []
        self.viewpoints: list[str] = []

    def GetBackgroundColor(self, target: list) -> None:
        target.extend(self.background)

    def PutBackgroundColor(self, color) -> None:
        self.background = tuple(float(value) for value in color)

    @property
    def Viewpoint3D(self) -> FakeViewpoint:
        return self._viewpoint

    @Viewpoint3D.setter
    def Viewpoint3D(self, value) -> None:
        self._viewpoint = value
        self.viewpoints.append(value.name)

    def Reframe(self) -> None:
        pass

    def Update(self) -> None:
        pass

    def CaptureToFile(self, format: int, path: str) -> None:
        self.backgrounds.append(self.background)
        image = Image.new("RGB", (240, 160), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle([(40, 30), (200, 130)], fill=(30, 30, 30))
        image.save(path, format="BMP")


class FakeWindow:
    def __init__(self, viewer: FakeViewer) -> None:
        self.ActiveViewer = viewer
        self.Width = 800
        self.Height = 600


class FakeDocuments:
    def __init__(self) -> None:
        self.docs: dict[str, FakeDoc] = {}

    def Open(self, path: str) -> FakeDoc:
        doc = FakeDoc()
        self.docs[path] = doc
        return doc


class FakeApp:
    def __init__(self) -> None:
        self.viewer = FakeViewer()
        self.window = FakeWindow(self.viewer)
        self.original = FakeDoc()
        self._active = self.original
        self.Documents = FakeDocuments()
        self.Version = "Fake CATIA"
        self.Visible = True
        self.DisplayAlerts = True
        self.DisplayFileAlerts = True
        self.RefreshDisplay = False

    @property
    def ActiveDocument(self):
        return self._active

    @ActiveDocument.setter
    def ActiveDocument(self, doc) -> None:
        self._active = doc

    @property
    def ActiveWindow(self):
        return self.window


class FakeConnection:
    def __init__(self, app: FakeApp) -> None:
        self.app = app

    def ensure_connected(self) -> None:
        return None

    def disconnect(self) -> None:
        return None


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("dummy", encoding="utf-8")


def test_render_views_tool_batch_and_preserve_active_document(tmp_path: Path):
    input_dir = tmp_path / "in"
    output_dir = tmp_path / "out"
    _touch(input_dir / "a.CATProduct")
    _touch(input_dir / "b.3DXML")
    app = FakeApp()
    tools = RenderViewsTools(FakeConnection(app))  # type: ignore[arg-type]

    result = tools.execute(
        "catia_render_views",
        {
            "input_path": str(input_dir),
            "output_dir": str(output_dir),
            "recursive": False,
        },
    )

    assert result["ok"] is True
    assert result["code"] == "RENDER_COMPLETED"
    assert result["data"]["total"] == 2
    assert result["data"]["succeeded"] == 2
    assert app.original.closed is False
    assert app.ActiveDocument is app.original
    for path in input_dir.iterdir():
        target = app.Documents.docs[str(path)]
        assert target.closed is True
        for view in VIEWS:
            assert (output_dir / path.stem / view.filename).is_file()
    assert (output_dir / "_summary.json").is_file()


def test_render_views_tool_dry_run_without_cattia(tmp_path: Path):
    input_dir = tmp_path / "in"
    _touch(input_dir / "only.3DXML")

    class ExplodingConnection(FakeConnection):
        def ensure_connected(self) -> None:
            raise AssertionError("dry run must not connect")

    tools = RenderViewsTools(ExplodingConnection(FakeApp()))  # type: ignore[arg-type]
    result = tools.execute(
        "catia_render_views",
        {"input_path": str(input_dir), "output_dir": str(tmp_path / "out"), "dry_run": True},
    )

    assert result["ok"] is True
    assert result["code"] == "RENDER_DRY_RUN"
    assert result["data"]["total"] == 1
    assert not (tmp_path / "out").exists()


def test_render_views_tool_rejects_bad_arguments(tmp_path: Path):
    tools = RenderViewsTools(FakeConnection(FakeApp()))  # type: ignore[arg-type]

    missing = tools.execute("catia_render_views", {"input_path": str(tmp_path / "nope")})
    assert missing["ok"] is False and missing["code"] == "INVALID_ARGUMENT"

    bad_type = tools.execute(
        "catia_render_views",
        {"input_path": str(tmp_path / "x.txt")},
    )
    assert bad_type["ok"] is False and bad_type["code"] == "INVALID_ARGUMENT"

    one_size = tools.execute(
        "catia_render_views",
        {"input_path": str(tmp_path), "width": 800},
    )
    assert one_size["ok"] is False and one_size["code"] == "INVALID_ARGUMENT"


def test_render_views_is_not_read_only():
    assert "catia_render_views" not in READ_ONLY_TOOLS


def test_server_registers_render_views_tool():
    import asyncio

    from catia_mcp.server import CATIAMCPServer

    server = CATIAMCPServer()
    try:
        assert "catia_render_views" in server._tool_router
    finally:
        asyncio.run(server.close())


def test_server_call_tool_renders_with_fake_catia(tmp_path: Path):
    import asyncio

    from catia_mcp.server import CATIAMCPServer

    input_dir = tmp_path / "in"
    output_dir = tmp_path / "out"
    _touch(input_dir / "a.CATProduct")
    app = FakeApp()

    async def run():
        server = CATIAMCPServer()
        fake_conn = FakeConnection(app)
        server.connection = fake_conn  # type: ignore[assignment]
        server.render_views_tools.conn = fake_conn  # type: ignore[assignment]
        try:
            result = await server.call_tool(
                "catia_render_views",
                {"input_path": str(input_dir), "output_dir": str(output_dir)},
            )
            assert result.isError is False
            assert result.structuredContent["ok"] is True
            assert result.structuredContent["code"] == "RENDER_COMPLETED"
            assert (output_dir / "a" / "01_left.png").is_file()
        finally:
            await server.close()

    asyncio.run(run())
