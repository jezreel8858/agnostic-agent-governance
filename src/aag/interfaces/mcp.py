"""Optional official MCP stdio transport over the shared application service.

Importing the package, CLI or domain does not require the MCP dependency. This
module does not implement the wire protocol or any independent policy decision.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from aag.domain.errors import GovernanceError


class Service(Protocol):
    def prepare(self, request: dict[str, Any]) -> dict[str, Any]: ...
    def status(self, run_id: str) -> dict[str, Any]: ...
    def execute(self, run_id: str) -> dict[str, Any]: ...
    def reconcile(self, run_id: str) -> dict[str, Any]: ...


def create_server(
    workspace: Path,
    runtime_dir: Path | None = None,
    config_file: Path | None = None,
    *,
    service: Service | None = None,
) -> Any:
    """Build FastMCP using its installed official API, with an injectable service."""
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise GovernanceError(
            "optional_dependency_missing",
            "Install agnostic-agent-governance[mcp] to use the MCP interface.",
        ) from exc
    if service is None:
        from aag.application.service import GovernanceService

        service = GovernanceService(workspace, runtime_dir=runtime_dir, config_file=config_file)
    server = FastMCP(
        "Agnostic Agent Governance",
        instructions=(
            "Use prepare for an explicit bounded operation and inspect the returned decision. "
            "Execute only an existing run with the required local operator authorization. "
            "This server has no approval tool and accepts no arbitrary shell command for execution. "
            "After an uncertain outcome, inspect run_status and reconcile before another attempt."
        ),
    )

    @server.tool(structured_output=True)
    def prepare(request: dict[str, Any]) -> dict[str, Any]:
        """Prepare an explicit operation; a prepared run does not imply authorization."""
        return service.prepare(request)

    @server.tool(structured_output=True)
    def run_status(run_id: str) -> dict[str, Any]:
        """Inspect a service-owned run and its observed lifecycle and evidence."""
        return service.status(run_id)

    @server.tool(structured_output=True)
    def execute(run_id: str) -> dict[str, Any]:
        """Execute an existing governed run; the shared service rechecks authorization."""
        return service.execute(run_id)

    @server.tool(structured_output=True)
    def reconcile(run_id: str) -> dict[str, Any]:
        """Ask the shared service to reconcile using observed evidence, without re-execution."""
        return service.reconcile(run_id)

    return server


def serve(
    workspace: Path, runtime_dir: Path | None = None, config_file: Path | None = None,
) -> None:
    """Serve using the official FastMCP stdio implementation."""
    create_server(workspace, runtime_dir, config_file).run(transport="stdio")
