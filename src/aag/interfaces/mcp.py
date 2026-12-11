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
    def prepare_consultation(self, request: dict[str, Any]) -> dict[str, Any]: ...
    def consultation_status(self, run_id: str) -> dict[str, Any]: ...
    def execute_consultation(self, run_id: str) -> dict[str, Any]: ...
    def reconcile_consultation(self, run_id: str) -> dict[str, Any]: ...
    def verify_consultation_citations(
        self, run_id: str, proposals: dict[str, Any],
    ) -> dict[str, Any]: ...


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
            "After an uncertain outcome, inspect run_status and reconcile before another attempt. "
            "Use consultation_prepare for a question scoped to configured external sources. "
            "consultation_execute requires authorization of the exact transmitted question and scope. "
            "Consultation responses are consultative_only: they do not authorize changes or prove checks. "
            "Use consultation_status and consultation_reconcile for known query progress without resending. "
            "Use consultation_verify to check proposed citation coordinates against an observed response "
            "and local source evidence. This read-only verification grants no authority and sends no new query."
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

    @server.tool(structured_output=True)
    def consultation_prepare(request: dict[str, Any]) -> dict[str, Any]:
        """Prepare a question and external source scope; this does not grant authorization."""
        return service.prepare_consultation(request)

    @server.tool(structured_output=True)
    def consultation_status(run_id: str) -> dict[str, Any]:
        """Inspect a consultation run and its explicitly limited, consultative result."""
        return service.consultation_status(run_id)

    @server.tool(structured_output=True)
    def consultation_execute(run_id: str) -> dict[str, Any]:
        """Execute an existing consultation with the required exact operator authorization."""
        return service.execute_consultation(run_id)

    @server.tool(structured_output=True)
    def consultation_reconcile(run_id: str) -> dict[str, Any]:
        """Reconcile known consultation progress without issuing a new question."""
        return service.reconcile_consultation(run_id)

    @server.tool(structured_output=True)
    def consultation_verify(run_id: str, proposals: dict[str, Any]) -> dict[str, Any]:
        """Verify proposed citation coordinates locally; the report remains consultative only."""
        return service.verify_consultation_citations(run_id, proposals)

    return server


def serve(
    workspace: Path, runtime_dir: Path | None = None, config_file: Path | None = None,
) -> None:
    """Serve using the official FastMCP stdio implementation."""
    create_server(workspace, runtime_dir, config_file).run(transport="stdio")
