"""Local document administration and explicitly enabled, read-only MCP retrieval."""

from pathlib import Path
from typing import Annotated, Any

from aag.domain.errors import GovernanceError

KINDS = {"memory": "memory", "spec": "specification"}


def add_commands(commands):
    for command, kind in KINDS.items():
        parser = commands.add_parser(command, help=f"Review local {kind} revisions")
        actions = parser.add_subparsers(dest="action", required=True)
        propose = actions.add_parser("propose")
        propose.add_argument("--file", type=Path, required=True)
        propose.add_argument("--expected-revision", type=int, default=0)
        query = actions.add_parser("query")
        query.add_argument("--id", dest="document_id")
        query.add_argument("--subject")
        query.add_argument("--scope")
        query.add_argument("--limit", type=int, default=10)
        query.add_argument("--offset", type=int, default=0)
        for action in ("inspect", "current", "export", "compare", "revalidate",
                       "review", "accept", "replace", "withdraw"):
            item = actions.add_parser(action)
            item.add_argument("document_id")
            if action == "compare":
                item.add_argument("--from", type=int, dest="before", required=True)
                item.add_argument("--to", type=int, dest="after", required=True)
            elif action in ("inspect", "export"):
                item.add_argument("--revision", type=int)
                if action == "export":
                    item.add_argument("--as", dest="representation", choices=("json", "markdown"), default="json")
            elif action != "current":
                item.add_argument("--revision", type=int, required=True)
                item.add_argument("--digest", required=True)
                if action != "revalidate":
                    item.add_argument("--note", required=action == "review", default="")


def dispatch(args, service, load):
    documents = service.documents
    kind = KINDS[args.command]
    if args.action == "propose":
        value = load(args.file)
        if value.get("kind") != kind:
            raise GovernanceError("invalid_document_kind", "The selected command and JSON kind differ")
        return documents.propose(value, args.expected_revision)
    if args.action == "query":
        return documents.query(kind, args.subject, args.scope, args.document_id, args.limit, args.offset)
    if args.action == "compare":
        return documents.compare(kind, args.document_id, args.before, args.after)
    if args.action == "current":
        return documents.current(kind, args.document_id)
    if args.action == "inspect":
        return documents.inspect(kind, args.document_id, args.revision)
    if args.action == "export":
        return documents.export(kind, args.document_id, args.revision, markdown=args.representation == "markdown")
    ref = {"schema_version": "1", "kind": kind, "id": args.document_id,
           "revision": args.revision, "digest": args.digest}
    if args.action == "revalidate":
        return documents.revalidate(ref)
    return documents.decide(ref, args.action, args.note)


def register_queries(project_tool, invoke, field):
    def query(kind, project_ref, subject, scope, document_id, limit, offset):
        def retrieve(service):
            if subject is scope is document_id is None:
                raise GovernanceError("invalid_document_query", "Select a subject, scope or document_id")
            return service.documents.query(kind, subject, scope, document_id, limit, offset)

        return invoke(project_ref, retrieve)

    @project_tool
    def memory_query(project_ref: str, subject: str | None = None, scope: str | None = None,
                     document_id: str | None = None,
                     limit: Annotated[int, field(strict=True, ge=1, le=20)] = 10,
                     offset: Annotated[int, field(strict=True, ge=0)] = 0) -> dict[str, Any]:
        """Find accepted memory by subject or scope. Pass document_id to read advisory data."""
        return query("memory", project_ref, subject, scope, document_id, limit, offset)

    @project_tool
    def specification_query(project_ref: str, subject: str | None = None, scope: str | None = None,
                            document_id: str | None = None,
                            limit: Annotated[int, field(strict=True, ge=1, le=20)] = 10,
                            offset: Annotated[int, field(strict=True, ge=0)] = 0) -> dict[str, Any]:
        """Find accepted specifications by subject or scope. Pass document_id for the declared criteria."""
        return query("specification", project_ref, subject, scope, document_id, limit, offset)
