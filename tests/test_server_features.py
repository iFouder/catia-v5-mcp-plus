"""End-to-end tests for catia_batch through the real server dispatcher (no CATIA)."""

import asyncio

from catia_mcp.server import CATIAMCPServer


def test_batch_through_server_executes_and_reports(monkeypatch):
    server = CATIAMCPServer()
    monkeypatch.setattr(server.connection, "ensure_connected", lambda: None)

    def fake_new_part(name, arguments):
        return {
            "ok": True,
            "code": "OK",
            "message": f"Part {arguments['name']} created",
            "data": {"name": arguments["name"]},
            "effects": {"modified": True},
        }

    def fake_measure(name, arguments):
        return {
            "ok": True,
            "code": "OK",
            "message": "distance 42 mm",
            "data": {"distance_mm": 42},
            "effects": {"modified": False},
        }

    monkeypatch.setattr(server.document_tools, "execute", fake_new_part)
    monkeypatch.setattr(server.measurement_tools, "execute", fake_measure)
    try:
        result = asyncio.run(
            server.call_tool(
                "catia_batch",
                {
                    "steps": [
                        {"tool": "catia_new_part", "arguments": {"name": "Part1"}},
                        {
                            "tool": "catia_measure_distance",
                            "arguments": {"element1": "a", "element2": "b"},
                        },
                    ]
                },
            )
        )
        assert not result.isError
        assert result.structuredContent["ok"] is True
        assert result.structuredContent["code"] == "BATCH_COMPLETED"
        data = result.structuredContent["data"]
        assert data["executed"] == 2
        assert data["succeeded"] == 2
        assert data["steps"][0]["output"] == "Part Part1 created"
    finally:
        asyncio.run(server.close())


def test_batch_invalid_step_returns_error_without_execution(monkeypatch):
    server = CATIAMCPServer()
    monkeypatch.setattr(server.connection, "ensure_connected", lambda: None)
    calls = []

    def exploding(name, arguments):
        calls.append(name)
        return {"ok": True, "code": "OK", "message": "should not run", "data": {}, "effects": {"modified": True}}

    monkeypatch.setattr(server.document_tools, "execute", exploding)
    try:
        result = asyncio.run(
            server.call_tool(
                "catia_batch",
                {"steps": [{"tool": "catia_new_part", "arguments": {"name": "P"}},
                           {"tool": "catia_paad", "arguments": {"height": 1}}]},
            )
        )
        assert result.isError
        assert result.structuredContent["code"] == "BATCH_INVALID_ARGUMENT"
        assert calls == []
    finally:
        asyncio.run(server.close())


def test_batch_stop_on_error_reports_remaining_steps(monkeypatch):
    server = CATIAMCPServer()
    monkeypatch.setattr(server.connection, "ensure_connected", lambda: None)

    def fake_new_part(name, arguments):
        return {
            "ok": True,
            "code": "OK",
            "message": "part created",
            "data": {},
            "effects": {"modified": True},
        }

    def failing(name, arguments):
        return {
            "ok": False,
            "code": "COM_ERROR",
            "message": f"boom in {name}",
            "data": {},
            "effects": {"modified": True},
        }

    monkeypatch.setattr(server.document_tools, "execute", fake_new_part)
    monkeypatch.setattr(server.measurement_tools, "execute", failing)
    try:
        result = asyncio.run(
            server.call_tool(
                "catia_batch",
                {
                    "steps": [
                        {"tool": "catia_new_part", "arguments": {"name": "P"}},
                        {"tool": "catia_measure_distance", "arguments": {"element1": "a", "element2": "b"}},
                        {"tool": "catia_get_parameters", "arguments": {}},
                    ],
                    "stop_on_error": True,
                },
            )
        )
        assert result.isError
        assert result.structuredContent["code"] == "BATCH_STEP_FAILED"
        data = result.structuredContent["data"]
        assert data["executed"] == 2
        assert data["remaining"] == 1
        assert data["stopped_early"] is True
        assert data["failed"] == 1
    finally:
        asyncio.run(server.close())
