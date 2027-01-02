"""Operator goals, projection and independent observations of the active chat."""

import pytest
import test_onboarding

from aag.contracts.capabilities import GROUPS
from aag.domain.errors import GovernanceError
from aag.interfaces.mcp_recovery import recovery

session = test_onboarding.session


def test_intent_preview_is_bound_and_preserves_existing_configuration(session):
    run, apply, _, workspace, home = session
    opts = ("--intent", "parallel", "--check", "focused")
    query = run("plan", "--intent", "query")
    assert query["capabilities"] == ["parallel"]
    plan = run("plan", *opts)
    assert plan["capabilities"] == ["parallel", "collaboration", "tasks"]
    assert {"worktree_dir_missing", "tasks_missing", "focal_check_missing"} <= plan["remediation"].keys()
    assert plan["focal_check"] == {"name": "focused", "configured": False}
    assert not home.exists()
    assert apply(query, *opts, status=2) == "onboarding_changed"
    assert apply(query, "--intent", "query")["status"] == "applied"
    config = home / "config/config.toml"
    config.write_bytes(config.read_bytes() + b"\n# operator comment\n")
    assert not run("plan", "--intent", "query")["changes"]
    manifest = workspace / ".aag/project.yaml"
    import yaml
    data = yaml.safe_load(manifest.read_bytes())
    data["checks"] = {"focused": {"argv": ["must-not-run"]}}
    manifest.write_text(yaml.safe_dump(data), encoding="utf8")
    plan = run("plan", *opts)
    assert plan["focal_check"]["configured"] and "focal_check_missing" not in plan["diagnostics"]
    assert apply(plan, *opts)["status"] == "applied"
    assert b"# operator comment" in config.read_bytes()
    assert not run("plan", *opts)["changes"]
    assert run("plan", "--intent", "query")["capabilities"] == plan["capabilities"]


def test_catalog_evidence_is_per_source(session):
    run, apply, _, _, _ = session
    opts = ("--intent", "query")
    plan = run("plan", *opts)
    apply(plan, *opts)
    status = 0 if plan["environment"]["mcp"] else 1
    empty = run("verify", *opts, status=status)["catalog"]
    assert empty["comparison"] == "NOT_VERIFIED" and empty["client"] is empty["probed"] is None
    tools = GROUPS["parallel"]
    aligned = run("verify", *opts, "--client-tools", ",".join(tools), "--client-version", "A 1", status=status)
    assert aligned["catalog"]["comparison"] == "match" and aligned["catalog"]["client_version"] == "A 1"
    assert aligned["evidence"]["client_discovery"] == aligned["evidence"]["transport"] == "not_verified"
    report = run("verify", *opts, "--client-tools", "unrelated,workspace_inventory", status=1)
    assert report["catalog"]["unexpected"] == ["unrelated"]
    assert report["catalog"]["missing"] == sorted(set(tools) - {"workspace_inventory"})
    assert "client_catalog_mismatch" in report["remediation"]
    assert run("verify", *opts, "--client-tools", "", status=1)["catalog"]["missing"] == sorted(tools)
    assert run("verify", *opts, "--client-tools", "x,x", status=2) == "invalid_client_catalog"


@pytest.mark.parametrize("tool", ["workspace_inventory", "task_execute"])
def test_recovery_after_configuration_change_requires_read_and_no_replay(tool):
    error = recovery(GovernanceError("ecosystem_changed", "private"), "test", tool, {}, {tool}, bound=True)
    assert error["operator_action_required"] and not error["retryable"]
    assert error["message"] == error["remediation"]
    assert "Reconnect only" in error["message"] and "Never replay" in error["message"]
