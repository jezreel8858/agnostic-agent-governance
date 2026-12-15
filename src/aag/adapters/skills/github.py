"""Anonymous acquisition from the GitHub Git data API. Never follow links from content."""

import hashlib
import json
import re
import time
from contextlib import closing
from dataclasses import dataclass
from http.client import HTTPException, HTTPSConnection

from aag.domain.errors import GovernanceError
from aag.domain.skill_paths import MAX_RESOURCE_BYTES, SnapshotLimits, check_path, text_resource
from aag.domain.skills import Resource

_REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}")
_SHA = re.compile(r"[0-9a-f]{40}")
MAX_CALLS = 32
MAX_RESPONSE_BYTES = 1_048_576
MAX_NETWORK_BYTES = 8_388_608
MAX_SECONDS = 60
MAX_TREE_ENTRIES = 4_096  # Also bound non-selected siblings in ancestor listings.


def _invalid() -> GovernanceError:
    return GovernanceError("invalid_git_object", "Unexpected or inconsistent Git object.")


def _require(condition: bool) -> None:
    if not condition:
        raise _invalid()


class _GitObjects:
    """One budget per acquisition, shared by commit, nonrecursive trees and blobs."""

    def __init__(self, repository: str):
        self.repository = repository
        self.calls = MAX_CALLS
        self.remaining = MAX_NETWORK_BYTES
        self.deadline = time.monotonic() + MAX_SECONDS

    def _time_left(self) -> float:
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise GovernanceError("skill_network_limit", "GitHub time budget exhausted.")
        return remaining

    def _get(self, kind: str, oid: str) -> bytes:
        _require(isinstance(oid, str) and bool(_SHA.fullmatch(oid)))
        if not self.calls or self.remaining <= 0:
            raise GovernanceError("skill_network_limit", "GitHub request budget exhausted.")
        self.calls -= 1
        limit = min(self.remaining, MAX_RESPONSE_BYTES)
        media = "application/vnd.github.raw+json" if kind == "blobs" else "application/vnd.github+json"
        # Direct TLS, no redirects, proxies, credentials or URLs supplied by responses.
        with closing(HTTPSConnection("api.github.com", timeout=min(10, self._time_left()))) as conn:
            conn.request("GET", f"/repos/{self.repository}/git/{kind}/{oid}",
                         headers={"User-Agent": "aag", "Accept": media})
            with conn.getresponse() as response:
                if response.status != 200:
                    raise GovernanceError("skill_fetch_failed", f"GitHub HTTP {response.status}.")
                if response.length is not None and response.length > limit:
                    raise GovernanceError("skill_network_limit", "GitHub byte budget exhausted.")
                data = bytearray()
                while True:
                    self._time_left()
                    chunk = response.read1(min(65_536, limit + 1 - len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
                    if len(data) > limit:
                        raise GovernanceError("skill_network_limit", "GitHub byte budget exhausted.")
                self._time_left()
                _require(response.length in {None, 0})
                self.remaining -= len(data)
                return bytes(data)

    def _json(self, kind: str, oid: str) -> dict:
        result = json.loads(self._get(kind, oid).decode("utf-8"))
        _require(isinstance(result, dict) and result.get("sha") == oid)
        return result

    def tree(self, oid: str) -> dict[str, dict]:
        obj = self._json("trees", oid)
        _require(obj["truncated"] is False and isinstance(obj["tree"], list))
        _require(len(obj["tree"]) <= MAX_TREE_ENTRIES)
        result = {}
        names = set()
        for entry in obj["tree"]:
            name = entry["path"]
            _require(isinstance(name, str) and bool(name) and "/" not in name)
            _require(name.casefold() not in names and bool(_SHA.fullmatch(entry["sha"])))
            names.add(name.casefold())
            result[name] = entry
        return result

    def read(self, revision: str, path: str) -> list[Resource]:
        root = self.tree(self._json("commits", revision)["tree"]["sha"])
        selected = root
        for part in path.split("/"):
            child = selected[part]
            _require(child["type"] == "tree" and child["mode"] == "040000")
            selected = self.tree(child["sha"])

        limits = SnapshotLimits()
        resources = []

        def visit(name: str, item: dict) -> None:
            mode, oid = item["mode"], item["sha"]
            if mode == "040000" and item["type"] == "tree":
                limits.include(name)
                for key, nested in self.tree(oid).items():
                    visit(f"{name}/{key}", nested)
                return
            _require(mode in {"100644", "100755"} and item["type"] == "blob")
            size = item["size"]
            limits.include(name, size)
            if mode == "100755" or not text_resource(name):
                resources.append(Resource(name, None, size, oid, "excluded"))
                return
            if size > MAX_RESOURCE_BYTES:
                raise GovernanceError("skill_snapshot_limit", "Text resource exceeds 64 KiB.")
            data = self._get("blobs", oid)
            # SHA-1 here checks Git's object identifier. Admission binds the SHA-256 of bytes.
            blob = hashlib.sha1(f"blob {size}\0".encode() + data, usedforsecurity=False)
            _require(len(data) == size and blob.hexdigest() == oid)
            resources.append(Resource(name, data, size, oid))

        if "LICENSE" in root:
            _require(root["LICENSE"]["mode"] == "100644")
            visit("LICENSE", root["LICENSE"])
        for name, entry in selected.items():
            visit(name, entry)
        return sorted(resources, key=lambda item: item.path)


@dataclass(frozen=True)
class GitHubSource:
    repository: str
    revision: str
    path: str

    def resolve(self) -> dict:
        if (not isinstance(self.repository, str) or not _REPOSITORY.fullmatch(self.repository)
                or self.repository.lower().endswith((".", ".git"))
                or not isinstance(self.revision, str) or not _SHA.fullmatch(self.revision.lower())):
            raise GovernanceError("invalid_skill_source", "Expected owner/repo and full commit SHA.")
        check_path(self.path)
        return {"kind": "github", "origin": self.repository, "revision": self.revision.lower(),
                "path": self.path}

    def fetch(self, resolved: dict) -> list[Resource]:
        if resolved != self.resolve():
            raise GovernanceError("skill_source_changed", "GitHub origin changed.")
        try:
            return _GitObjects(self.repository).read(resolved["revision"], self.path)
        except GovernanceError:
            raise
        except (HTTPException, OSError) as exc:
            raise GovernanceError("skill_fetch_failed", "GitHub transport failed.") from exc
        except (KeyError, TypeError, ValueError, RecursionError) as exc:
            raise _invalid() from exc
