"""A real Streamable HTTP MCP dialogue with a synthetic IDE, without vendor software."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from aag.adapters.discovery import discover, setup
from aag.adapters.discovery.jetbrains import query
from aag.application.project import initialize, load_project
from aag.domain.errors import GovernanceError


@pytest.mark.parametrize("format", ["structured", "relative", "text", "missing", "truncated"])
def test_jetbrains_negotiates_tools_uses_explicit_anchor_and_never_executes_vendor_actions(tmp_path, format):
    pytest.importorskip("mcp")
    anchor = tmp_path / "A"
    anchor.mkdir()
    setup(anchor)
    b = tmp_path / "B"
    b.mkdir()
    module = anchor / "module"
    module.mkdir()
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_error(405)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            method = body["method"]
            if method == "initialize":
                result = {"protocolVersion": body["params"]["protocolVersion"],
                          "capabilities": {"tools": {}}, "serverInfo": {"name": "local", "version": "1"}}
            elif method == "notifications/initialized":
                self.send_response(202)
                self.end_headers()
                return
            elif method == "tools/list":
                result = {"tools": [
                    {"name": tool, "inputSchema": {"type": "object",
                     "properties": {"projectPath": {"type": "string"}}}}
                    for tool in ("get_repositories", "get_project_modules", "run_configuration")
                ]}
            elif method == "tools/call":
                params = body["params"]
                calls.append((params["name"], params["arguments"]))
                if params["name"] == "get_repositories":
                    roots = {"roots": [{"pathRelativeToProject": "", "vcsName": "Git"},
                                       {"pathRelativeToProject": "../B", "vcsName": "Git"}]}
                    if format == "text":
                        result = {"content": [{"type": "text", "text": json.dumps(roots)}]}
                    elif format == "relative":
                        result = {"content": [], "structuredContent": {"result": roots}}
                    elif format == "truncated":
                        result = {"content": [], "structuredContent": {**roots, "truncated": True}}
                    elif format == "missing":
                        result = {"content": [], "structuredContent": {"roots": [{"name": str(anchor)}]}}
                    else:
                        result = {"content": [], "structuredContent": {
                            "repositories": [{"path": str(anchor)}, {"rootPath": str(b)}]}}
                else:
                    modules = {"modules": [{"name": "not-a-path", "type": "JAVA_MODULE"}]}
                    if format == "text":
                        modules = {"modules": [{"name": "not-a-path", "contentRoots": [
                            {"path": str(module)}, str(anchor)]}, {"name": "b", "path": str(b)}]}
                    result = {"content": [{"type": "text", "text": json.dumps(modules)}]}
            else:
                self.send_error(400)
                return
            payload = json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": result}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            config = {"url": f"http://127.0.0.1:{server.server_port}/stream"}
            result = discover(anchor, admitted={"B": b}, allowed=[], source="jetbrains",
                              jetbrains=config, initialize=initialize, load_project=load_project)
        finally:
            server.shutdown()
            thread.join(timeout=5)
    assert calls == [(name, {"projectPath": str(anchor)})
                     for name in ("get_repositories", "get_project_modules")]
    if format in ("missing", "truncated"):
        reason = "repositories_truncated" if format == "truncated" else "repositories_paths_missing"
        assert result["issues"] == ["anchor_not_reported", "modules_paths_missing", reason]
        assert not result["complete"] and not result["projects"]
        assert not (anchor / ".aag/project.yaml").exists()
        return
    if format == "text":
        assert result["complete"] and not result["issues"]
        assert next(row for row in result["projects"] if row["alias"] == "A")["modules"] == ["module"]
    else:
        assert result["issues"] == ["modules_paths_missing"] and not result["complete"]
    assert {item["alias"] for item in result["projects"] if item["status"] == "ready"} == {"A", "B"}
    assert not (anchor / "not-a-path").exists()


@pytest.mark.parametrize("config", [
    None, {"url": "http://user@localhost:9000"}, {"url": "http://127.0.0.1:9000/?secret=unsafe"},
    {"url": "http://example.invalid:9000"}, {"url": "file:///ide"}, {"command": "tool"},
])
def test_only_explicit_loopback_transport_without_credentials(tmp_path, config):
    with pytest.raises(GovernanceError) as err:
        query(tmp_path, config, 128)
    assert err.value.code in {"jetbrains_not_configured", "invalid_jetbrains_endpoint"}
