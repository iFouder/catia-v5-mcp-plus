import copy
import json

from catia_mcp.server import CATIAMCPServer
from catia_mcp.tools.diagnostics import DiagnosticsTools
from catia_mcp.tools.environment import EnvironmentTools


def _report(shape_missing=None, factories=None, workbenches=None):
    shape_missing = set(shape_missing or [])
    factories = factories or {
        "shape_factory": {
            "factory": "available",
            "exposed_methods": ["AddNewPad", "AddNewPocket"],
            "missing_methods": [],
        },
        "hybrid_shape_factory": {
            "factory": "available",
            "exposed_methods": ["AddNewExtrude"],
            "missing_methods": [],
        },
        "measurable": {
            "measurable": "available",
            "exposed_methods": ["GetCOG", "GetMinimumDistance"],
            "missing_methods": [],
        },
    }
    if shape_missing:
        factories = copy.deepcopy(factories)
        factories["shape_factory"]["exposed_methods"] = [
            m for m in factories["shape_factory"]["exposed_methods"]
            if m not in shape_missing
        ]
        factories["shape_factory"]["missing_methods"] = sorted(shape_missing)
    return {
        "python": {
            "python_version": "3.13.15",
            "com_binding": "CDispatch",
            "pywin32_build": "unknown",
            "gen_py_cache": None,
            "gen_py_entries": 2,
        },
        "catia": {
            "caption": "CATIA V5",
            "version": 5,
            "release": 28,
            "service_pack": 6,
            "full_name": r"C:\Program Files\Dassault Systemes\B28\win_b64\code\bin\CNEXT.exe",
        },
        "workbenches": workbenches or {"SPAWorkbench": "available"},
        "factories": factories,
        "notes": ["No compatibility concern detected by the probes."],
    }


class _PartDoc:
    Name = "Part7.CATPart"
    FullName = "Part7.CATPart"

    class Part:
        pass


class _NoDoc:
    pass


class _Conn:
    def __init__(self, doc):
        self._doc = doc

    @property
    def active_document(self):
        return self._doc


class _Diag:
    def __init__(self, report, error=None):
        self.report = report
        self.error = error

    def collect(self, *, full_workbenches=False):
        if self.error is not None:
            raise self.error
        result = copy.deepcopy(self.report)
        if full_workbenches:
            for name, value in (
                ("PartDesign", "available"),
                ("GenerativeShapeDesign", "available"),
                ("Sketcher", "available"),
            ):
                result["workbenches"].setdefault(name, value)
        return result


def _tools(report, doc=_PartDoc(), error=None):
    return EnvironmentTools(
        _Conn(doc),
        lambda: {
            "transport": "streamable-http",
            "endpoint": "http://192.168.112.66:8766/mcp",
            "tool_count": 120,
        },
        _Diag(report, error),
    )


def test_check_environment_ok_contract():
    out = json.loads(_tools(_report()).execute("catia_check_environment", {}))

    assert out["status"] == "ok"
    assert out["catia"]["version"] == 5
    assert out["com"]["binding"] == "CDispatch"
    assert out["active_document"]["type"] == "CATPart"
    assert out["active_document"]["name"] == "Part7.CATPart"
    assert out["mcp_server"]["tool_count"] == 120
    assert set(out["workbenches"]) == {
        "SPAWorkbench",
        "PartDesign",
        "GenerativeShapeDesign",
        "Sketcher",
    }
    assert out["capabilities"]["shape_factory"]["exposed_methods"] == [
        "AddNewPad",
        "AddNewPocket",
    ]
    assert out["capabilities"]["measurable"]["missing_methods"] == []
    names = {check["name"]: check["ok"] for check in out["checks"]}
    assert names == {
        "catia_running": True,
        "com_connection": True,
        "python_com_binding": True,
        "shape_factory": True,
        "hybrid_shape_factory": True,
        "measurable": True,
        "active_document": True,
    }
    assert any("No compatibility concern" in note for note in out["notes"])


def test_missing_methods_degrade_status_and_detail():
    report = _report(shape_missing={"AddNewPad"})
    out = json.loads(_tools(report).execute("catia_check_environment", {}))

    assert out["status"] == "degraded"
    shape_check = next(c for c in out["checks"] if c["name"] == "shape_factory")
    assert shape_check["ok"] is False
    assert "missing: AddNewPad" in shape_check["detail"]
    assert out["capabilities"]["shape_factory"]["missing_methods"] == ["AddNewPad"]
    assert any("AddNewPad" in note for note in out["notes"])


def test_no_active_document_degrades_and_skips_factories():
    report = _report(
        factories={
            "shape_factory": {"skipped": "No active document"},
            "hybrid_shape_factory": {"skipped": "No active document"},
            "measurable": {"skipped": "No active document"},
        }
    )
    out = json.loads(_tools(report, doc=_NoDoc()).execute("catia_check_environment", {}))

    assert out["status"] == "degraded"
    assert out["active_document"] is None
    assert out["capabilities"]["shape_factory"]["factory"] == "skipped"
    assert out["capabilities"]["shape_factory"]["reason"] == "No active document"
    active_check = next(c for c in out["checks"] if c["name"] == "active_document")
    assert active_check["ok"] is False
    assert "No active document" in active_check["detail"]
    assert any("No active document" in note for note in out["notes"])


def test_com_failure_returns_error_envelope():
    out = json.loads(
        _tools(_report(), error=RuntimeError("COM unavailable")).execute(
            "catia_check_environment", {}
        )
    )

    assert out["status"] == "error"
    assert out["catia"] is None
    assert out["active_document"] is None
    checks = {check["name"]: check["ok"] for check in out["checks"]}
    assert checks["catia_running"] is False
    assert checks["com_connection"] is False
    assert any("CATIA/COM unavailable" in note for note in out["notes"])


def test_server_exposes_new_tool_in_read_only_mode():
    server = CATIAMCPServer(read_only=True)
    assert len(server._tool_router) == 24
    assert "vehicle_layout_report" in server._tool_router
    assert "catia_check_environment" in server._tool_router
    assert "catia_batch" not in server._tool_router


def test_workbench_probe_full_ids_keeps_raw_error():
    class _WB:
        def GetWorkbench(self, wb):
            if wb == "PartDesign":
                raise RuntimeError("invalid id")
            return object()

    class _ConnWB:
        @property
        def active_document(self):
            return _WB()

    diag = DiagnosticsTools(_ConnWB())
    full = diag._workbench_probe(full=True)
    assert set(full) == {
        "SPAWorkbench",
        "PartDesign",
        "GenerativeShapeDesign",
        "Sketcher",
    }
    assert full["SPAWorkbench"] == "available"
    assert full["PartDesign"].startswith("unavailable:")
    assert full["GenerativeShapeDesign"] == "available"

    assert list(diag._workbench_probe()) == ["SPAWorkbench"]


def test_diagnostics_collect_full_workbenches_and_factories():
    class _Factory:
        def __init__(self, methods):
            for method in methods:
                setattr(self, method, lambda: None)

    class _Measurable:
        def GetCOG(self):
            return None

        def GetMinimumDistance(self, *args):
            return 0.0

    class _SPA:
        def GetMeasurable(self, reference):
            return _Measurable()

    class _Part:
        def __init__(self):
            self.ShapeFactory = _Factory(["AddNewPad", "AddNewPocket"])
            self.HybridShapeFactory = _Factory(["AddNewExtrude"])

        class Bodies:
            @staticmethod
            def Item(index):
                return object()

        def CreateReferenceFromObject(self, body):
            return object()

        @property
        def Part(self):
            return self

    class _Doc:
        Name = "Part7.CATPart"
        FullName = "Part7.CATPart"

        def __init__(self):
            self._part = _Part()

        @property
        def Part(self):
            return self._part

        def GetWorkbench(self, wb):
            if wb == "PartDesign":
                raise RuntimeError("invalid id")
            return _SPA()

    class _App:
        Caption = "CATIA V5"
        FullName = r"C:\Program Files\Dassault Systemes\B28\win_b64\code\bin\CNEXT.exe"

        class SystemConfiguration:
            Version = 5
            Release = 28
            ServicePack = 6

    class _Conn:
        def __init__(self):
            self._doc = _Doc()

        @property
        def app(self):
            return _App()

        @property
        def active_document(self):
            return self._doc

        def ensure_connected(self):
            return None

    diag = DiagnosticsTools(_Conn())
    report = diag.collect(full_workbenches=True)

    assert set(report["workbenches"]) == {
        "SPAWorkbench",
        "PartDesign",
        "GenerativeShapeDesign",
        "Sketcher",
    }
    assert report["workbenches"]["SPAWorkbench"] == "available"
    assert report["workbenches"]["PartDesign"].startswith("unavailable:")
    assert report["factories"]["shape_factory"]["factory"] == "available"
    assert "AddNewPad" in report["factories"]["shape_factory"]["exposed_methods"]
    assert report["factories"]["measurable"]["measurable"] == "available"
    assert set(report["factories"]["measurable"]["exposed_methods"]) == {
        "GetCOG",
        "GetMinimumDistance",
    }
    json.dumps(report)  # JSON-serializable

    plain = json.loads(diag._diagnose())
    assert set(plain["workbenches"]) == {"SPAWorkbench"}


def test_workbench_probe_error_falls_back_to_factory():
    report = _report(
        workbenches={
            "SPAWorkbench": "available",
            "PartDesign": "unavailable: invalid id",
            "GenerativeShapeDesign": "unavailable: invalid id",
            "Sketcher": "available",
        }
    )
    out = json.loads(_tools(report).execute("catia_check_environment", {}))

    assert out["workbenches"]["PartDesign"] == "available"
    assert out["workbenches"]["GenerativeShapeDesign"] == "available"
    assert any("GetWorkbench(PartDesign)" in note for note in out["notes"])
