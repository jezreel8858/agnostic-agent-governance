"""Deterministic files in the upstream sync contracts; no remote publication."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures" / "knowledge"


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def identity(value) -> str:
    return sha(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def make_sync_fixture(tmp_path: Path) -> dict:
    """Concrete upstream shapes, without a remote account or extractor process."""
    notebook = "fixture-notebook"
    config = {"notebook_id": notebook, "state_file": str(tmp_path / "state.json"),
              "projects": {}, "catalog_file": str(tmp_path / "catalog.json"),
              "publication_file": str(tmp_path / "publication.json")}
    manifests, bodies, states, targets = {}, {}, {}, {}
    dependencies = []
    # The upstream uses the same part key for the first part of every project.
    key = identity(["projeto", 0])
    for index, alias in enumerate(("consumer", "orders")):
        raw = (FIXTURES / f"{alias}.js").read_bytes()
        checkout = tmp_path / "checkouts" / alias
        checkout.mkdir(parents=True)
        (checkout / f"{alias}.js").write_bytes(raw)
        directory = tmp_path / "artifacts" / alias
        directory.mkdir(parents=True)
        state_key = f"task:{identity(alias)}:{identity(notebook)[:16]}"
        repository = f"https://example.test/{alias}.git"
        commit = hashlib.sha1(f"synthetic-{alias}".encode()).hexdigest()
        snapshot = identity(["git-tree", hashlib.sha1(raw).hexdigest()])
        target = {"state_key": state_key, "manifest_file": str(directory / "manifest.json"),
                  "checkout_root": str(checkout), "repo_identity": repository}
        config["projects"][alias] = target
        targets[alias] = commit
        dependency = {"projectKey": state_key, "sourceName": alias, "repoIdentity": repository,
                      "snapshotId": snapshot, "commit": commit}
        dependencies.append(dependency)
        projection = {
            "schemaVersion": 1, "projectKey": state_key, "environment": "test",
            "settingsFingerprint": identity(["settings", alias]), "facts": [], "relations": [],
            "diagnostics": [], "filesAnalyzed": [f"{alias}.js"], "filesUnsupported": [],
            "dependencies": [dependency], "unavailableProjects": [],
        }
        projection["fingerprint"] = identity(projection)
        line_count = len(raw.decode().splitlines())
        meta = {
            "artifact_schema_version": 2, "producer": "notebooklm-codebase-sync@fixture",
            "repo_identity": repository, "branch": "develop", "snapshot_type": "git",
            "commit": commit, "tree": hashlib.sha1(raw).hexdigest(), "snapshot_id": snapshot,
            "profile": "fixture", "profile_fingerprint": identity("fixture"),
            "tools": {"repomix": "fixture"}, "generator": identity("fixture-generator"),
            "integration_fingerprint": projection["fingerprint"], "naming_policy": 2,
            "source": alias, "coverage_mode": "code_only",
            "packaging": {"policy": "consolidated", "maxBytes": 100000, "maxWords": 10000,
                          "moduleRoots": []},
        }
        meta["generation_id"] = identity(meta)
        block = {"id": identity([repository, snapshot, f"{alias}.js", 1, line_count, ""]),
                 "path": f"{alias}.js", "first": 1, "last": line_count, "artifactKey": key}
        body = f"# {alias}\n\nEvidência: {block['id']}\n\n".encode() + raw
        bodies[alias] = body
        manifests[alias] = {
            **meta, "coverage": {"code": {"enabled": True, "included": 1, "not_exported": 0},
                                "graph": {"enabled": False}, "transformations": "fixture"},
            "inventory": [{"path": f"{alias}.js", "mode": "100644", "raw_sha256": sha(raw),
                           "inclusion": "included", "encoding": "utf-8", "bom": False,
                           "newline": "LF", "terminal_newline": raw.endswith(b"\n"),
                           "line_count": line_count}],
            "artifacts": [{"artifactKey": key, "displayTitle": f"{alias}.md",
                           "localPath": f"{alias}.md", "digest": sha(body), "kind": "projeto",
                           "sections": ["codigo", "indice"], "uploadBytes": len(body),
                           "uploadWords": len(body.split())}],
            "evidence": [block], "integrations": projection,
        }
        states[state_key] = {
            "state_version": 2, "status": "OK", "generationId": meta["generation_id"],
            "snapshotId": snapshot, "notebookId": notebook, "commit": commit,
            "branch": "develop", "profile": "fixture",
            "fingerprint": identity([meta["generation_id"], notebook]),
            "active": {key: {
                "owner": identity(state_key)[:16], "operationId": f"00000000-0000-4000-8000-{index:012}",
                "artifactKey": key, "displayTitle": f"{alias}.md", "digest": sha(body),
                "snapshotId": snapshot, "generationId": meta["generation_id"],
                "phase": "confirmed", "sourceId": f"source-{alias}", "uploadedAt": 1,
                "remoteStatus": 2,
            }},
        }
    catalog = {
        "schemaVersion": 1, "notebookId": notebook, "environment": "test",
        "projects": dependencies, "relations": [], "unavailableProjects": [],
    }
    catalog["fingerprint"] = identity(catalog)
    receipt = {
        "fingerprint": catalog["fingerprint"], "complete": True, "status": "confirmed",
        "projects": [{**item, "status": "OK", "confirmed": True,
                      "generationId": states[item["projectKey"]]["generationId"]}
                     for item in dependencies],
    }

    def save():
        for alias, manifest in manifests.items():
            path = Path(config["projects"][alias]["manifest_file"])
            write_json(path, manifest)
            (path.parent / f"{alias}.md").write_bytes(bodies[alias])
        write_json(Path(config["state_file"]), states)
        if "catalog_file" in config:
            write_json(Path(config["catalog_file"]), catalog)
            write_json(Path(config["publication_file"]), receipt)

    save()
    return {"config": config, "manifests": manifests, "states": states, "targets": targets,
            "catalog": catalog, "receipt": receipt, "bodies": bodies, "save": save, "key": key}
