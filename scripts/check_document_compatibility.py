"""Exercise the actual pre-extension client against the same disposable SQLite v4."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path


def client(source: Path, stage: str):
    sys.path.insert(0, str(source))
    from aag.application.service import GovernanceService, initialize_project

    root = Path.cwd() / "consumer"
    if stage == "before":
        root.mkdir()
        initialize_project(root, "rollback")
    service = GovernanceService(root, config_file=Path.cwd() / "operator.toml")
    if stage == "before":
        shared = {"scope": ["price.txt"], "objective": "Price", "validation": ["Run test"],
                  "acceptance_criteria": ["Exact value"]}
        service.register_plan({
            "schema_version": "1", "plan_id": "sale", "plan_revision": 1, **shared,
            "baseline": {"repository": "shop", "revision": "one"}, "decisions": [],
            "tasks": [{"task_id": "price", "review_required": True, **shared}],
        })
    if stage == "extend":
        result = service.documents.propose({
            "schema_version": "1", "kind": "memory", "id": "price", "revision": 1,
            "scope": "shop", "subject": "Currency", "type": "decision",
            "provenance": "fixture", "references": [], "content": "Prices in cents",
            "rationale": "Exact values", "validity": "Single currency", "evidence": [],
        })
        service.documents.decide(result["reference"], "accept")
    with closing(sqlite3.connect(service.store.database.as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] != 4:
            raise RuntimeError("Unexpected SQLite version")
    if stage in ("before", "rollback"):
        return service.plan_status("sale")
    return service.documents.current("memory", "price")


def run():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from _compatibility import BASE, ROOT, extract_base

    if Path(tempfile.gettempdir()).resolve().is_relative_to(ROOT):
        raise RuntimeError("Choose a temporary directory outside the checkout")
    with tempfile.TemporaryDirectory(prefix="aag-docs-") as tmp:
        work = Path(tmp)
        prior = extract_base(work)
        (work / "operator.toml").write_text('runtime_dir="runtime"\n', encoding="utf-8")

        def invoke(stage):
            package = prior if stage in ("before", "rollback") else ROOT
            return json.loads(subprocess.check_output(
                [sys.executable, "-I", "-B", str(Path(__file__).resolve()), str(package / "src"), stage],
                cwd=work, env={k: v for k, v in os.environ.items() if not k.startswith("AAG_")},
                timeout=90,
            ))

        plan = invoke("before")
        accepted = invoke("extend")
        if plan != invoke("rollback") or accepted != invoke("reopen"):
            raise RuntimeError("Plan or accepted memory changed across versions")
        print(f"SQLite v4 client {BASE[:7]} reopened the extended database. Plan and memory preserved.")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        run()
    else:
        print(json.dumps(client(Path(sys.argv[1]), sys.argv[2])))
