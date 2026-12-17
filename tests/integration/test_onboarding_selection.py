"""Operator-reviewed selections through the CLI and isolated, in-process MCP clients."""

import asyncio
import json
from pathlib import Path

import pytest
from test_onboarding import roots
from test_onboarding import session as session
from test_workspace_discovery import inventory, repository

from aag.adapters import discovery
from aag.application.service import parallel_runtime
from aag.domain.serialization import canonical_digest
from aag.interfaces.mcp import create_server


@pytest.mark.parametrize("count", [1, 30, 64])
def test_complete_selection_counts_projects_once_and_respects_limit(session, monkeypatch, count):
    run, _, _, anchor, tools = session

    # Keep Git process startup out of the discovery deadline at scale.
    # The admission and MCP scenarios below use real temporary repositories.
    def checkout(root, *, include_dirty, guard):
        assert not include_dirty
        guard(root / ".git")
        identity = canonical_digest({"path": str(root)})
        return {"root": str(root), "workspace_id": identity, "repository_id": identity,
                "linked": False, "branch": "develop", "head": None}

    monkeypatch.setattr(discovery, "inspect_checkout", checkout)
    projects = [anchor, *(anchor.parent / f"app-{n}" for n in range(1, count))]
    for project in projects:
        (project / ".git").mkdir(parents=True)
    options = roots(*projects)
    plan = run("plan", *options)
    assert plan["source"] == "inventory" and not plan["issues"]
    assert {Path(row["path"]) for row in plan["projects"]} == set(projects)
    assert len(plan["projects"]) == count
    selection = plan["selection"]
    assert selection["coverage"] == "complete" and selection["pending"] == 0
    assert selection["recognized"] == selection["selected"] == selection["to_admit"] == count
    assert selection["anchor_windows"] == [] and not selection["window_bound"]
    if count == 64:
        extra = anchor.parent / "overflow"
        (extra / ".git").mkdir(parents=True)
        assert run("plan", *options, "--root", extra, status=2) == "discovery_limit"
    assert not tools.exists() and not any((p / ".aag").exists() for p in projects)


def test_all_except_two_groups_modules_without_alias_or_authorization_reuse(session):
    run, apply, _, anchor, tools = session
    candidates = [repository(anchor.parent / group / "service") for group in "abcd"]
    left, _, right, _ = candidates
    module = left / "mobile"
    module.mkdir()
    all_projects = run("plan", *roots(anchor, *candidates, module))
    assert all_projects["selection"]["selected"] == 5
    revised = roots(anchor, left, module, right)
    plan = run("plan", *revised)
    assert plan["selection"]["selected"] == 3
    rows = {Path(row["path"]): row for row in plan["projects"]}
    assert set(rows) == {anchor, left, right}
    assert rows[left]["modules"] == ["mobile"] and not rows[right]["modules"]
    assert rows[left]["alias"] != rows[right]["alias"]
    assert plan["admission_digest"] != all_projects["admission_digest"]
    assert apply(all_projects, *revised, status=2) == "onboarding_changed"
    assert not tools.exists() and not any((p / ".aag").exists() for p in candidates)
    assert apply(plan, *revised)["status"] == "applied"
    assert not any((p / ".aag").exists() for p in (module, *candidates[1::2]))
    assert len(list(tools.rglob("runs.sqlite3"))) == 3


def test_ten_additions_require_review_and_never_read_excluded_sibling(session, monkeypatch):
    run, apply, _, anchor, tools = session
    initial = roots(anchor)
    assert apply(run("plan", *initial), *initial)["status"] == "applied"
    window = parallel_runtime(config_file=tools / "config/config.toml", workspace=anchor).windows
    original = window.selected()
    additions = [repository(anchor.parent / f"service-{n}") for n in range(10)]
    excluded = repository(anchor.parent / "service-10")
    selected = [anchor, *additions]
    options = roots(*selected)

    def guard(method):
        def checked(path, *args, **kwargs):
            assert not path.is_relative_to(excluded)
            return method(path, *args, **kwargs)

        return checked

    with monkeypatch.context() as scoped:
        for operation in ("stat", "open", "resolve", "iterdir"):
            scoped.setattr(Path, operation, guard(getattr(Path, operation)))
        # Permission to inspect each folder cannot attest to IDE coverage or grant admission.
        allowed = [item for p in selected for item in ("--allow", p)]
        partial = ["--source", "roots", *options, *allowed]
        observed = run("plan", *partial, status=1)
        assert observed["issues"] == ["roots_coverage_unknown"]
        assert observed["selection"]["coverage"] == "unknown"
        assert observed["selection"]["recognized"] == 11 and not observed["selection"]["pending"]
        assert apply(observed, *partial, status=2) == "onboarding_blocked"
        inspection = run("inspect", *options)
        plan = run("plan", *options)
        assert plan["source"] == "inventory" and not plan["issues"]
        assert plan["projects"] == inspection["projects"] == observed["projects"]
        assert plan["selection"] == inspection["selection"]
        assert plan["selection"]["coverage"] == "complete"
        assert plan["selection"]["selected"] == 11 and plan["selection"]["to_admit"] == 10
        rows = {Path(row["path"]): row["status"] for row in plan["projects"]}
        assert rows == {anchor: "ready", **dict.fromkeys(additions, "needs_admission")}
        assert plan["admission_digest"] and plan["admission_digest"] != observed["admission_digest"]
        assert apply(observed, *options, status=2) == "onboarding_changed"
        assert run("apply", *options, "--authorize", "--plan-digest", plan["plan_digest"],
                   status=2) == "admission_required"
        assert window.selected() == original
        assert not any((p / ".aag").exists() for p in additions)
        assert apply(plan, *options)["status"] == "applied"
        current = window.selected()
        assert {Path(p["path"]) for p in current["projects"].values()} == set(selected)
        published = json.loads(Path(current["inventory"]).read_bytes())
        assert published["complete"] and len(published["folders"]) == 11
        assert {Path(row["path"]) for row in published["folders"]} == set(selected)
        again = run("inspect", *options)
        assert again["selection"]["to_admit"] == 0 and not again["changes"]
    assert not (excluded / ".aag").exists()


def test_partial_or_unavailable_selection_cannot_be_silently_completed(session):
    run, apply, _, anchor, tools = session
    extra = repository(anchor.parent / "visible")
    source = inventory(anchor.parent / "partial.json", anchor, extra, complete=False)
    args = ["--inventory", source, "--allow", extra]
    partial = run("plan", *args, status=1)
    assert partial["issues"] == ["inventory_partial"]
    assert partial["selection"]["coverage"] == "unknown"
    assert apply(partial, *args, status=2) == "onboarding_blocked"
    missing = anchor.parent / "missing"
    incomplete = roots(anchor, extra, missing)
    blocked = run("plan", *incomplete, status=1)
    assert blocked["selection"]["selected"] == 3 and blocked["selection"]["recognized"] == 2
    assert blocked["selection"]["pending"] == 1 and blocked["selection"]["coverage"] == "unknown"
    pending = [r for r in blocked["projects"] if r["status"] == "pending"]
    assert len(pending) == 1 and pending[0]["path"] == str(missing)
    assert pending[0]["reason"] == "discovery_path_missing"
    assert "inventory_incomplete" in blocked["conflicts"]
    assert apply(blocked, *incomplete, status=2) == "onboarding_blocked"
    omitted = run("plan", *roots(extra), status=1)
    assert "anchor_not_reported" in omitted["issues"]
    assert not tools.exists() and not any((p / ".aag").exists() for p in (anchor, extra))


def test_changed_inventory_with_same_size_and_inspection_limits_invalidates_plan(session):
    run, apply, _, anchor, tools = session
    original = repository(anchor.parent / "first")
    replacement = repository(anchor.parent / "second")
    source = inventory(anchor.parent / "reviewed.json", anchor, original)
    args = ["--inventory", source, "--allow", original, "--allow", replacement]
    before = run("plan", *args)
    inventory(source, anchor, replacement)
    assert apply(before, *args, status=2) == "onboarding_changed"
    revised = run("plan", *args)
    assert revised["admission_digest"] != before["admission_digest"]
    assert {Path(p["path"]) for p in revised["projects"]} == {anchor, replacement}
    assert not tools.exists()
    assert not any((p / ".aag").exists() for p in (anchor, original, replacement))


def test_named_windows_keep_profiles_and_project_context_separate(session):
    pytest.importorskip("mcp")
    from test_mcp_windows import call

    run, apply, home, anchor, tools = session
    config = tools / "config/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text("runtime_dir='../runtime'\n[mcp]\ncapabilities=['operations','parallel']\n",
                      encoding="utf-8")
    other = repository(anchor.parent / "other")
    left = ["--window", "team", *roots(anchor, other)]
    right = ["--window", "personal", "--profile", "local", *roots(anchor)]
    first = run("plan", *left)
    assert first["profile"] == "default" and first["window"] == "team"
    assert apply(first, *left)["status"] == "applied"
    second = run("plan", *right)
    assert second["profile"] == "local" and second["window"] == "personal"
    assert second["selection"]["anchor_windows"] == ["team"]
    assert not second["selection"]["window_bound"]
    assert apply(second, *right)["status"] == "applied"
    servers = json.loads((home / "mcp.json").read_bytes())["servers"]
    assert set(servers) == {"aag", "aag-local"}
    clients = []
    for flags, key in ((left, "aag"), (right, "aag-local")):
        inspection = run("inspect", *flags)
        assert not inspection["changes"] and not inspection["admission_required"]
        assert inspection["selection"]["anchor_windows"] == ["personal", "team"]
        assert inspection["selection"]["window_bound"]
        args = servers[key]["args"]
        window = args[args.index("--window") + 1]
        assert window == inspection["window"]
        clients.append(create_server(anchor, config_file=config, window=window))

    async def query():
        contexts = []
        request = {"schema_version": "1", "action": "list"}
        for client, name, count in zip(clients, ("team", "personal"), (2, 1), strict=True):
            result = await call(client, "workspace_inventory")
            assert result["window"] == name and len(result["projects"]) == count
            assert not result["suspended"]
            projects = {p["alias"]: p["context"] for p in result["projects"]}
            assert ("other" in projects) == (name == "team")
            context = projects["other"] if name == "team" else result["projects"][0]["context"]
            assert not (await call(client, "pending", work_context=context))["items"]
            assert not (await call(client, "work_context", request=request))["items"]
            contexts.append(context)
        await call(clients[1], "pending", "window_mismatch", work_context=contexts[0])
        await call(clients[0], "pending", "window_mismatch", work_context=contexts[1])

    asyncio.run(query())
