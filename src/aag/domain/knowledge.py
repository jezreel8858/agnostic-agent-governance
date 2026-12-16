"""Pure scope rules for a consultation; remote identifiers are never file paths."""

from __future__ import annotations

from typing import Any

from .errors import GovernanceError

KNOWLEDGE_CAPABILITY = "knowledge.query"
KNOWLEDGE_EFFECT = "external_write"
KNOWLEDGE_CONTROLS = (
    "remote_scope", "source_provenance", "response_budget", "result_observation",
)
MAX_REMOTE_SOURCES = 256


def _identifier(value: Any, field: str, maximum: int) -> str:
    if (type(value) is not str or not 1 <= len(value) <= maximum
            or any(character.isspace() or ord(character) < 32 or ord(character) == 127
                   for character in value)):
        raise GovernanceError("invalid_remote_scope", f"Invalid remote identifier: {field}")
    return value


def normalize_remote_scope(value: Any) -> dict[str, Any]:
    """Return a detached, explicit scope; provider/config bindings belong to the caller."""
    if type(value) is not dict or set(value) != {"connection_id", "destination_id", "collection_ref", "source_ids"}:
        raise GovernanceError("invalid_remote_scope", "Expected connection, destination, collection and sources")
    connection = _identifier(value["connection_id"], "connection_id", 128)
    destination = _identifier(value["destination_id"], "destination_id", 512)
    collection = _identifier(value["collection_ref"], "collection_ref", 512)
    source_ids = value["source_ids"]
    if type(source_ids) not in (list, tuple) or not 1 <= len(source_ids) <= MAX_REMOTE_SOURCES:
        raise GovernanceError("invalid_remote_scope", "A consultation requires 1 to 256 explicit source IDs")
    sources = [_identifier(item, "source_ids", 512) for item in source_ids]
    if len(set(sources)) != len(sources):
        raise GovernanceError("invalid_remote_scope", "Remote source IDs must be unique")
    return {"connection_id": connection, "destination_id": destination,
            "collection_ref": collection, "source_ids": sources}
