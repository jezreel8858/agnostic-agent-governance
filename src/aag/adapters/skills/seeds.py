"""Pinned data shipped outside host discovery. No external source required."""

import json
from importlib.resources import files

from aag.domain.errors import GovernanceError
from aag.domain.skills import Resource

SEEDS = (
    "mattpocock-tdd", "mattpocock-domain-modeling", "mattpocock-improve-codebase-architecture",
    "superpowers-systematic-debugging", "superpowers-verification-before-completion",
    "superpowers-receiving-code-review",
)


def load_seed(skill_id: str) -> dict:
    if skill_id not in SEEDS:
        raise GovernanceError("unknown_skill_seed", "Choose a packaged candidate")
    try:
        content = files("aag.adapters.skills").joinpath("seeds", skill_id + ".json").read_bytes()
        seed = json.loads(content)
        if (set(seed) != {"digest", "manifest", "original", "curated"}
                or seed["manifest"]["skill_id"] != skill_id):
            raise ValueError
        return seed
    except (ValueError, KeyError, TypeError, OSError, RecursionError) as exc:
        raise GovernanceError("invalid_skill_seed", "Invalid packaged candidate") from exc


class SeedSource:
    def __init__(self, seed: dict):
        self.manifest = seed["manifest"]
        self.original = seed["original"]

    def resolve(self) -> dict:
        return {**self.manifest["source"], "revision": self.manifest["source_revision"]}

    def fetch(self, resolved: dict) -> list[Resource]:
        rows = self.manifest["source_resources"]
        if set(self.original) != {r["path"] for r in rows if r["kind"] == "text"}:
            raise GovernanceError("skill_integrity", "Unexpected snapshot resources")
        return [
            Resource(r["path"], self.original[r["path"]].encode() if r["kind"] == "text" else None,
                     r["size"], r["oid"], r["kind"]) for r in rows
        ]
