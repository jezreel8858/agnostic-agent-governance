"""The operator uses the CLI. Two independent clients use the bound stdio transport."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from test_parallel_scenario import binding, change, server, setup
from test_parallel_worktrees import git
from test_service import request as operation

from aag.adapters.evidence.filesystem import sha256

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="Git unavailable")


def checkout(root):
    return {
        "branch": git(root, "symbolic-ref", "--short", "HEAD"),
        "head": git(root, "rev-parse", "HEAD"),
        "status": git(root, "status", "--porcelain"),
        "hash": sha256((root / "answer.txt").read_bytes()),
    }


def operator(config, *args, error=None):
    result = subprocess.run(
        [sys.executable, "-B", "-m", "aag", "--config", str(config), "--ecosystem", "demo", *map(str, args)],
        cwd=config.parent, capture_output=True, timeout=60,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path), "PYTHONUTF8": "1"},
    )
    if error:
        assert result.returncode == 2 and json.loads(result.stderr)["error"]["code"] == error, result
        return
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_stdio_and_operator_cli_reject_a_tag_in_place_of_the_remote_ref(tmp_path):
    pytest.importorskip("mcp")
    runtime, refs, config = setup(tmp_path)
    origin = tmp_path / "A"
    name = "refs/remotes/origin/develop"
    git(origin, "update-ref", "-d", name)
    git(origin, "tag", name)
    before = git(origin, "show-ref")
    ref = refs["A"]
    selection = ("--window", "idea", "--project-ref", ref)

    async def verify():
        async with server(config, window="idea") as agent:
            async def work(action, **fields):
                return await agent("work_context", request={"schema_version": "1", "action": action, **fields})

            key = (await work("create", request_id="bug"))["work_id"]
            ready = await work("readiness", project_ref=ref)
            status = await work("status", project_ref=ref, work_id=key)
            cli = operator(config, "work", "readiness", *selection)
            operator(config, "worktree", "create", key, *selection, "--branch", "fix/bug", error="missing_develop")
            for report in (ready, status["readiness"], cli):
                assert report["git_base"] == "not_verified" and report["reason"] == "missing_develop"
                assert report["next"] == "operator_refresh"
            assert not (await work("status", work_id=key))["targets"]
            assert (await work("list"))["items"][0]["work_id"] == key
            assert not runtime.index.detail(runtime.windows.selected(), key)["trees"]

    asyncio.run(verify())
    assert git(origin, "show-ref") == before and not (tmp_path / "wt").exists()


def test_operator_cli_and_bound_stdio_from_inventory_to_release(tmp_path):
    pytest.importorskip("mcp")
    _, _, config = setup(tmp_path)
    main = tmp_path / "A"
    (main / "answer.txt").write_bytes(b"prior user edit\r\n")
    before = checkout(main)
    context_file = tmp_path / "session.json"
    task = {"task_id": "fix-answer", "proposal_revision": 1}

    async def journey():
        async with server(config, window="idea") as agent:
            async def work(action, error=None, **fields):
                return await agent("work_context", error, request={"schema_version": "1", "action": action, **fields})

            inventory = await agent("workspace_inventory", observe="auto")
            project, = [p for p in inventory["projects"] if p["project_id"] == "A"]
            ref = project["project_ref"]
            assert (await work("readiness", project_ref=ref))["base"] == before["head"]
            assert not (await work("list", reference="BUG-123"))["items"]
            await agent("task_prepare", "worktree_required", project_ref=ref,
                        work_context=project["context"], request=change("denied"))
            new = {"reference": "BUG-123", "request_id": "bug"}
            demand = await work("create", **new)
            assert await work("create", **new) == demand
            await work("create", "request_conflict", reference="OTHER", request_id="bug")
            key = demand["work_id"]
            join = {"work_id": key, "role": "implementation", "request_id": "owner"}
            session = await work("join", **join)
            assert await work("join", **join) == session
            await work("join", "request_conflict", **dict(join, role="review"))
            who = {"work_id": key, "project_ref": ref, "session_ref": session["session_ref"]}
            pending = await work("status", **who)
            assert not pending["targets"] and pending["readiness"]["next"] == "operator_prepare"
            selection = ("--window", inventory["window"], "--project-ref", ref)
            assert operator(config, "work", "readiness", *selection)["base"] == before["head"]
            tree = operator(config, "worktree", "create", key, *selection, "--branch", "fix/bug-123")
            root = Path(tree["path"])
            assert root != main and root.parent == tmp_path / "wt"
            assert checkout(root)["branch"] == "fix/bug-123"
            target, = (await work("status", **who))["targets"]
            assert target["next"] == "claim" and target["generation"] == 0 and target["head"] == tree["head"]
            claim = {**binding(target), "session_ref": who["session_ref"], "generation": target["generation"]}
            lease = await work("claim", **claim)
            context = lease["context"]
            assert context["generation"] == lease["generation"] == 1
            route = {"project_ref": ref, "work_context": context}
            snapshot = operator(config, "work", "status", key, *selection, "--session-ref",
                                who["session_ref"], "--context-only")
            assert snapshot == context
            context_file.write_text(json.dumps(snapshot), encoding="utf-8")
            local = ("--work-context", context_file, "task")
            args = (task["task_id"], "--revision", task["proposal_revision"])
            # A real check verifies the marker. An unrelated user file must survive cleanup.
            (root / "notes").write_bytes(b"keep")
            check = root / "check.py"
            check.write_bytes(b"from pathlib import Path\nassert Path('answer.txt').read_bytes() == b'fixed'\n"
                              + check.read_bytes())
            original = checkout(root)
            payload = dict(operation("read"), parameters={"metadata_only": True})
            run = (await agent("prepare", **route, request=payload))["result"]
            result = (await agent("execute", **route, run_id=run["run_id"]))["result"]
            evidence, = result["result"]["evidence"]
            assert evidence["sha256"] == original["hash"] != before["hash"] and "content" not in evidence
            proposal = change("fixed")
            for wrong in (None, before["hash"]):
                proposal["changes"][0]["before_sha256"] = wrong
                await agent("task_prepare", "preimage_mismatch", **route, request=proposal)
            proposal["changes"][0]["before_sha256"] = evidence["sha256"]
            await agent("task_prepare", "invalid_contract", **route, request=dict(proposal, approval=True))
            prepared = (await agent("task_prepare", **route, request=proposal))["result"]
            await agent("task_prepare", "idempotency_conflict", **route, request=change("other"))
            await agent("task_execute", "task_approval_required", **task, **route)
            await agent("task_approve", "unknown_tool", **route, **task)
            inspect = operator(config, *local, "inspect", *args)
            digest = prepared["proposal_digest"]
            assert inspect["proposal_digest"] == digest and not inspect["inputs_changed"]
            assert inspect["inputs"] == prepared["proposal"]["input_manifest"]
            operator(config, *local, "approve", *args, "--digest", "0"*64, error="approval_digest_mismatch")
            assert checkout(root) == original
            approved = operator(config, *local, "approve", *args, "--digest", digest)
            assert approved["approval"] and approved["proposal_digest"] == digest
            await agent("execute", "task_operation_managed", **route, run_id=approved["runs"][0]["run"]["run_id"])
            assert checkout(root) == original and not (root / "count").exists()
            # Discard the response. A replacement connection must recover by observation.
            await agent("task_execute", **route, **task)

        async with server(config, window="idea") as resumed, server(config, window="idea") as review:
            async def status(client, actor):
                return await client("work_context", request={"schema_version": "1", "action": "status",
                                                              **who, "session_ref": actor})

            same = await resumed("work_context", request={"schema_version": "1", "action": "join", **join})
            assert same == session
            current, = (await status(resumed, same["session_ref"]))["targets"]
            assert current["next"] == "continue" and current["context"] == context
            assert current["generation"] == 1 and current["expires"] == lease["expires"]
            assert current["task_id"] is None and binding(current) == binding(tree)
            # Resume directly with status, before testing any retries of the original request.
            route = {"project_ref": ref, "work_context": current["context"]}
            completed = (await resumed("task_status", **route, **task))["result"]
            assert completed["status"] == "completed" and completed["current_verification"]["valid"]
            assert completed["proposal_digest"] == digest and completed["completion"]
            expected = prepared["proposal"]["expected_manifest"]
            assert completed["current_verification"]["manifest"] == expected
            check_run = completed["runs"][1]["run"]
            assert check_run["result"]["evidence"][0]["exit_code"] == 0
            observed = check_run["result"]["verification"]["task_inputs"]
            assert observed["before"] == observed["after"] == expected
            assert observed["binding"]["proposal_digest"] == digest
            assert checkout(main) == before and (root / "count").read_bytes() == b"x"
            assert checkout(root)["hash"] == sha256(b"fixed")
            original_claim = {"schema_version": "1", "action": "claim", **claim}
            assert await resumed("work_context", request=original_claim) == lease
            await resumed("work_context", "reservation_stale",
                          request=dict(original_claim, generation=current["generation"]))
            assert (await status(resumed, same["session_ref"]))["targets"] == [current]
            reviewer = await review("work_context", request={"schema_version": "1", "action": "join",
                                                              "work_id": key, "role": "review", "request_id": "r"})
            view, = (await status(review, reviewer["session_ref"]))["targets"]
            reader = dict(route, work_context=view["context"])
            seen = (await review("task_status", **reader, **task))["result"]
            assert seen["completion"] == completed["completion"] and seen["current_verification"]["valid"]
            await review("task_execute", "writer_required", **reader, **task)
            linked = operator(config, "work", "link", key, *selection, "--worktree-ref", tree["worktree_ref"],
                              "--task-id", task["task_id"], "--proposal-revision", 1)
            assert linked["proposal_digest"] == digest
            released = await resumed("work_context", request={"schema_version": "1", "action": "release",
                                                               **claim, "generation": context["generation"]})
            assert not released["occupied"] and released["generation"] == context["generation"] + 1
            after = await status(review, reviewer["session_ref"])
            assert after["links"] == [linked]
            # Undo only known synthetic changes after checking their postimages.
            assert (root / "answer.txt").read_bytes() == b"fixed" and original["hash"] == sha256(b"before")
            (root / "answer.txt").write_bytes(b"before")
            assert (root / "count").read_bytes() == b"x"
            (root / "count").unlink()
            assert checkout(root) == original and (root / "notes").read_bytes() == b"keep"
            history = (await review("task_status", project_ref=ref,
                                    work_context=after["targets"][0]["context"], **task))["result"]
            assert history["completion"] == seen["completion"] and not history["current_verification"]["valid"]
            assert checkout(main) == before

    asyncio.run(journey())
