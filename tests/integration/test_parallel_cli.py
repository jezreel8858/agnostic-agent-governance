"""CLI selection survives fresh service composition, including a portable handoff."""

import json
import shutil
from pathlib import Path

import pytest
import test_parallel_worktrees
from test_plans import plan

from aag.interfaces.cli import main

root = test_parallel_worktrees.root


@pytest.mark.skipif(not shutil.which("git"), reason="Git integration disabled")
def test_cli_explicit_work_context_guidance_and_handoff(root, capsys):
    base = root.parent
    config = base / "operator.toml"
    config.write_text(f"[parallel]\nworktree_dir = '{(base / 'wt').as_posix()}'\n",
                      encoding="utf-8")

    def cli(*args, error=None):
        status = main(["--config", str(config), "--runtime-dir", str(base / "state"), *map(str, args)])
        out, err = capsys.readouterr()
        if error:
            assert status == 2 and not out, (out, err)
            if "human" in args:
                assert error in err
            else:
                assert json.loads(err)["error"]["code"] == error
            return
        assert status == 0, (out, err)
        return out if "human" in args else json.loads(out)

    def save(name, value):
        path = base / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    selection = ("--window", "alpha")
    cli("workspace", "setup", *selection, "--anchor", root)
    cli("workspace", "sync", *selection, "--dry-run")
    project = cli("workspace", "sync", *selection)["projects"][0]["project_ref"]
    assert cli("workspace", "status", *selection)["projects"][0]["project_ref"] == project
    scope = ["app/Main.java"]
    work_plan = plan(scope=scope, tasks=[{**plan()["tasks"][0], "scope": scope}])
    cli("--workspace", root, "plan", "register", "--file", save("portable.json", work_plan))
    new = ("work", "create", *selection, "--request-id", "bug", "--reference", "BUG-123")
    work_id = cli(*new)["work_id"]
    assert cli(*new)["work_id"] == work_id
    who = (work_id, *selection)
    actor = cli("work", "join", *who, "--role", "implementation")["session_ref"]
    origin = (*who, "--project-ref", project)
    tree = cli("worktree", "create", *origin, "--branch", "fix/cli")
    target = (*origin, "--worktree-ref", tree["worktree_ref"])
    fields = (*target, "--plan-id", "answer", "--revision", "1")
    imported = cli("work", "import", *fields)
    assert imported["destination"]["project_binding"] != imported["source"]["project_binding"]
    status = ("work", "status", *who, "--session-ref", actor)
    cli(*status, "--context-only", error="work_context_required")
    cli("work", "status", *origin, "--context-only", error="work_context_required")
    cli(*status, "--project-ref", project, "--context-only", "--format", "human", error="invalid_format")
    assert cli(*status, "--project-ref", project, "--context-only") == cli(*status)["targets"][0]["context"]
    assert not cli(*status)["targets"][0]["occupied"]
    claim = ("work", "claim", *fields, "--session-ref", actor, "--task-id", "fix",
             "--generation", "0", "--expected-version")
    cli(*claim, "1", error="revision_conflict")
    lease = cli(*claim, "0")
    assert cli(*status)["targets"][0]["context"] == lease["context"]
    display = cli(*status, "--format", "human")
    assert work_id in display and "fix/cli" in display and tree["worktree_ref"] in display
    context = ("--work-context", save("context.json", lease["context"]))
    assert cli(*context, "pending")["items"] == []
    assert cli(*context, "next", "answer")["selected_task_id"] == "fix"
    assert cli(*context, "explain", "answer", "--task-id", "fix")["available_task_ids"] == ["fix"]
    cli(*context, "--project", project, "pending", error="ambiguous_workspace")

    handoff = ("work", "handoff", *fields, "--task-id", "fix")
    ref = cli(*handoff)
    assert ref["authority"] == "guidance_only" and ref["branch"] == "fix/cli"
    previous = save("handoff.json", ref)
    # The original reference is authoritative for revision, task and documents.
    cli(*handoff, "--previous", previous, error="invalid_plan_selection")
    verify = ("work", "handoff", *target, "--plan-id", "answer", "--previous", previous)
    assert cli(*verify)["status"] == "current"
    (Path(tree["path"]) / scope[0]).write_bytes(b"local edit")
    assert "observations_changed" in cli(*verify)["changes"]
    assert (root / scope[0]).read_bytes() == b"original"
    cli("work", "release", *target, "--session-ref", actor, "--generation", "1")
    cli(*context, "plan", "register", "--file", base / "portable.json", error="reservation_stale")
