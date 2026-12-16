"""One CLI for preview, application, diagnostics and partial recovery on local files."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from aag.adapters.storage.onboarding import OnboardingFiles
from aag.application.service import import_seeds, parallel_runtime, skill_library
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest
from aag.interfaces.cli import main
from aag.packs import load_manifest


@pytest.fixture
def session(tmp_path, capsys, monkeypatch):
    for key in ("AAG_CONFIG_FILE", "AAG_RUNTIME_DIR"):
        monkeypatch.delenv(key, raising=False)
    root = tmp_path.resolve()
    workspace = root / "API café"
    workspace.mkdir()
    home = root / "user"
    home.mkdir()
    cli = ["--workspace", workspace]
    options = ["--home", root / "tools", "--user-home", home, "--host", "copilot-jetbrains",
               "--mcp-file", home / "mcp.json", "--instructions-file", home / "guide.md"]

    def run(action, *args, status=0, prefix=cli, flags=options):
        result = main(list(map(str, [*prefix, "onboard", action, *flags, *args])))
        streams = capsys.readouterr()
        assert result == status, (streams.err, streams.out[-700:])
        return json.loads(streams.err)["error"]["code"] if status == 2 else json.loads(streams.out)

    def apply(plan, *args, **kwargs):
        return run("apply", *args, "--authorize", "--admit", "--plan-digest", plan["plan_digest"], **kwargs)

    return run, apply, home, workspace, root / "tools"


def test_first_run_is_bound_and_idempotent(session):
    run, apply, home, workspace, tools = session
    other = home / ".copilot/skills/independent/SKILL.md"
    other.parent.mkdir(parents=True)
    other.write_bytes(b"independent")
    guide = home / "guide.md"
    initial = b"\xef\xbb\xbf# Company\r\nPolicy\r\n"
    guide.write_bytes(initial)
    config = home / "mcp.json"
    private = b'{"servers":{"legacy":{"command":"internal","env":{"TOKEN":"secret-canary"}}}}'
    config.write_bytes(private)
    inspection = run("inspect")
    assert "configuration_missing" in inspection["diagnostics"]
    plan = run("plan")
    assert not tools.exists() and not list(workspace.iterdir()) and config.read_bytes() == private
    assert plan["plan_digest"] == canonical_digest({k: v for k, v in plan.items() if k != "plan_digest"})
    assert "secret-canary" not in json.dumps(plan)
    assert plan["projects"][0]["status"] == "would_initialize"
    assert run("apply", "--plan-digest", plan["plan_digest"], status=2) == "operator_authorization_required"
    assert run("apply", "--plan-digest", plan["plan_digest"], "--authorize", status=2) == "admission_required"
    assert apply(dict(plan, plan_digest="0" * 64), status=2) == "onboarding_changed"
    assert not tools.exists()
    result = apply(plan)
    assert result["status"] == "applied" and result["generation"] == 2
    assert guide.read_bytes().startswith(initial)
    assert set(json.loads(config.read_bytes())["servers"]) == {"legacy", "aag"}
    assert set(plan["skills"]) == {entry["id"] for entry in load_manifest()["skills"]}
    assert other.read_bytes() == b"independent"
    assert not (workspace / ".github").exists()
    before = {p: p.stat().st_mtime_ns for p in map(Path, result["changed"])}
    again = run("plan")
    assert again["changes"] == [] and not again["admission_required"]
    assert apply(again)["status"] == "unchanged"
    assert all(p.stat().st_mtime_ns == value for p, value in before.items())
    evidence = run("verify", status=0 if plan["environment"]["mcp"] else 1)["evidence"]
    assert evidence["inventory"] and evidence["skills"] == "verified"
    assert evidence["load_observed"] == evidence["transport"] == evidence["host_call"] == "not_verified"
    with pytest.raises(GovernanceError):
        validate("onboarding_plan", dict(plan, unexpected=True))
    with pytest.raises(GovernanceError):
        validate("onboarding_verification", {"schema_version": "1"})
    db = next((tools / "runtime").rglob("runs.sqlite3"))
    old_id = db.stat().st_ino
    guide.write_bytes(guide.read_bytes() + b"\r\nPersonal notes")
    rollback = run("rollback", "--run-id", result["run_id"], "--authorize", status=1)
    assert rollback["conflicts"] == [str(guide)]
    assert db.stat().st_ino == old_id and guide.read_bytes().endswith(b"Personal notes")
    assert other.exists() and config.read_bytes() == private


def test_query_readiness_is_independent_of_worktree_configuration(session):
    run, apply, _, project, home = session
    plan = run("plan")
    assert "worktree_dir_missing" in plan["remediation"]
    suggestion = Path(plan["readiness"]["worktree_suggestion"])
    assert not suggestion.exists() and not suggestion.is_relative_to(project)
    apply(plan)
    config = home / "config/config.toml"
    original = config.read_bytes()
    db = home / "runtime/state/coordination.sqlite3"
    before = db.read_bytes()
    for value, expected in ((None, "missing"), (project / "trees", "invalid"),
                            (config, "invalid"), (suggestion, "configured")):
        selected = original + (f"\n[parallel]\nworktree_dir='{value}'\n".encode() if value else b"")
        config.write_bytes(selected)
        report = run("verify", status=0 if plan["environment"]["mcp"] else 1)
        state = report["readiness"]
        assert state["initialization"] == state["project_selection"] == "verified"
        assert state["mcp"] == "not_verified"
        assert state["planning"] == state["parallel_coordination"] == "configured"
        assert state["worktree_dir"] == expected
        if expected == "configured":
            assert "worktree_suggestion" not in state
            assert state["worktree_implementation"] == ("configured" if state["git_available"] else "blocked")
        else:
            assert state["worktree_implementation"] == "blocked"
            assert "worktree_dir_" + expected in report["remediation"]
        assert db.read_bytes() == before and not suggestion.exists() and config.read_bytes() == selected


def test_partial_recovery_and_changed_file(session, monkeypatch):
    run, apply, home, workspace, tools = session
    plan = run("plan")
    guide = home / "guide.md"
    guide.write_bytes(b"local")
    assert apply(plan, status=2) == "onboarding_changed"
    assert not tools.exists()
    original = OnboardingFiles.write

    def interrupt(self, change):
        if change["kind"] == "instructions":
            guide.write_bytes(b"concurrent")
        original(self, change)

    plan = run("plan")
    with monkeypatch.context() as context:
        context.setattr(OnboardingFiles, "write", interrupt)
        partial = apply(plan, status=1)
    assert partial["status"] == "incomplete" and partial["conflicts"] == ["onboarding_changed"]
    assert guide.read_bytes() == b"concurrent" and not (workspace / ".aag/project.yaml").exists()
    restored = run("rollback", "--run-id", partial["run_id"], "--authorize", status=1)
    assert restored["conflicts"] == [str(guide)]
    assert restored["changed"] and guide.read_bytes() == b"concurrent"
    assert not list(home.rglob("SKILL.md"))
    assert apply(run("plan"))["status"] == "applied"


def test_assisted_inventory_focal_repair_and_stale_selection(session):
    run, apply, home, workspace, tools = session
    extra = workspace.parent / "other"
    excluded = workspace.parent / "excluded"
    for path in (extra, excluded):
        subprocess.run(["git", "init", "-q", str(path)], check=True)
    opts = ["--root", workspace, "--root", extra, "--alias", f"other={extra}"]
    plan = run("plan", *opts)
    assert plan["admission_digest"] and {row["path"] for row in plan["projects"]} == {str(workspace), str(extra)}
    assert apply(plan, *opts, "--root", excluded, status=2) == "onboarding_changed"
    assert not tools.exists()
    result = apply(plan, *opts)
    assert result["generation"] == 2 and not (excluded / ".aag").exists()
    snapshot = parallel_runtime("default", config_file=tools / "config/config.toml").windows.selected()
    assert len(snapshot["projects"]) == 2
    reference = next(home.rglob("plan-contract.md"))
    original = reference.read_bytes()
    reference.unlink()
    repair = run("plan")
    assert len(repair["changes"]) == 1 and not repair["admission_required"]
    assert apply(repair)["changed"] == [str(reference)]
    assert reference.read_bytes() == original
    reference.write_bytes(b"private edit")
    assert run("plan", status=1)["conflicts"]
    assert reference.read_bytes() == b"private edit"


def test_pending_never_admitted_and_mcp_is_optional(session, monkeypatch):
    run, apply, home, workspace, tools = session
    missing = home / "missing"
    opts = ["--root", workspace, "--root", missing]
    pending = run("plan", *opts, status=1)
    assert "inventory_incomplete" in pending["conflicts"]
    assert apply(pending, *opts, status=2) == "onboarding_blocked"
    assert not tools.exists()
    monkeypatch.setattr("aag.adapters.onboarding.importlib.util.find_spec", lambda _: None)
    monkeypatch.setenv("PATH", "")
    plan = run("plan")
    assert {"shell_path_differs", "mcp_extra_missing"} <= set(plan["diagnostics"])
    assert not plan["environment"]["tools"]
    assert apply(plan)["status"] == "applied"
    assert run("verify", "--probe", status=1)["evidence"]["transport"] == "not_verified"


def test_rejects_linked_host_file(session):
    run, _, home, _, tools = session
    source = home / "existing"
    source.write_text("personal", encoding="utf-8")
    os.link(source, home / "guide.md")
    assert run("plan", status=2) == "discovery_link_rejected"
    assert source.read_bytes() == b"personal" and not tools.exists()


@pytest.mark.parametrize("target", ["home", "mcp", "env", "toml", "gitfile", "manifest", "descriptor"])
def test_private_destinations_outside_every_checkout(session, monkeypatch, target):
    run, _, user, workspace, home = session
    other = workspace.parent / "Outro café"
    other.mkdir()
    for folder in (workspace, other):
        subprocess.run(["git", "init", "-q", str(folder)], check=True)
    if target == "gitfile":
        (other / ".git").rename(other.parent / "git-data")
        (other / ".git").write_text("gitdir: ../git-data\n", encoding="ascii")
    elif target in {"manifest", "descriptor"}:
        (other / ".git").rename(other.parent / "git-data")
        (other / ".aag").mkdir()
        (other / ".aag" / ("project.yaml" if target == "manifest" else "workspace.yaml")).touch()
    private = other / "private"
    (user / "mcp.json").write_bytes(b'{"servers":{"personal":{"env":{"TOKEN":"never-log-this"}}}}')
    flags, prefix = ["--home", private], ["--workspace", workspace]
    if target == "mcp":
        flags = ["--mcp-file", private / "mcp.json"]
    elif target == "env":
        monkeypatch.setenv("AAG_RUNTIME_DIR", str(private))
        flags = []
    elif target == "toml":
        cfg = user / "config.toml"
        cfg.write_text("runtime_dir = '../Outro café/private'\n", encoding="utf8")
        prefix.extend(["--config", cfg])
        flags = []
    assert run("plan", *flags, prefix=prefix, status=2) == "private_path_in_workspace"
    assert not private.exists() and not home.exists() and not (workspace / ".aag").exists()
    if (other / ".git").exists():
        assert not subprocess.check_output(["git", "-C", str(other), "ls-files", "--others"])


def test_checkout_created_between_plan_and_apply_leaves_no_receipt_or_backup(session):
    run, apply, user, _, home = session
    (user / "mcp.json").write_bytes(b'{"servers":{"other":{"env":{"TOKEN":"never-log-this"}}}}')
    preview = run("plan")
    assert "never-log-this" not in json.dumps(preview)
    subprocess.run(["git", "init", "-q", str(home)], check=True)
    assert apply(preview, status=2) == "private_path_in_workspace"
    assert list(home.iterdir()) == [home / ".git"]
    assert not subprocess.check_output(["git", "-C", str(home), "ls-files", "--others"])


def test_existing_config_and_registered_ecosystem(session):
    run, apply, home, workspace, tools = session
    config = home / "operator.toml"
    config.write_text(f"runtime_dir = 'runtime'\n[ecosystems.team.projects]\n"
                      f"api = '{workspace.as_posix()}'\n[mcp]\ncapabilities = ['ecosystem'] # retained\n",
                      encoding="utf-8-sig")
    prefix = ["--ecosystem", "team", "--config", config]
    extra = ["--anchor", workspace]
    before = config.read_bytes()
    plan = run("plan", *extra, prefix=prefix)
    assert config.read_bytes() == before
    result = apply(plan, *extra, prefix=prefix)
    assert result["status"] == "applied" and b"# retained" in config.read_bytes()
    assert run("plan", *extra, prefix=prefix)["changes"] == []
    if plan["environment"]["mcp"]:
        verified = run("verify", *extra, "--probe", prefix=prefix)
        assert verified["status"] == "verified" and verified["evidence"]["calls"] == 4
    run("rollback", *extra, "--run-id", result["run_id"], "--authorize", prefix=prefix)
    assert config.read_bytes() == before


def test_external_skills_require_current_exact_selection(session):
    run, apply, home, workspace, tools = session
    name = "mattpocock-tdd"
    library = skill_library(tools / "runtime", workspace=workspace)
    digest = import_seeds(library, name)["versions"][0]["digest"]
    flags = ["--home", tools, "--user-home", home, "--host", "codex", "--scope", "project"]
    selector = ["--skill", name + "@" + digest]
    assert run("plan", *selector, flags=flags, status=2) == "skill_not_approved"
    library.approve(name, digest, reviewed=True, accept_risks=True)
    plan = run("plan", *selector, flags=flags)
    assert not plan["conflicts"]
    result = apply(plan, *selector, flags=flags)
    path = workspace / ".agents/skills" / name / "SKILL.md"
    assert path.is_file()
    library.revoke(name, digest, "withdrawn")
    assert run("verify", flags=flags, status=2) == "skill_revoked"
    assert run("plan", "--skill", name + "@" + "0" * 64, flags=flags, status=2) == "skill_selection_changed"
    run("rollback", "--authorize", "--run-id", result["run_id"], flags=flags)
    assert not path.exists()


def test_distinct_profiles_share_unchanged_files_and_restore_in_order(session):
    run, apply, home, _, _ = session
    first = apply(run("plan"))
    raw = (home / "mcp.json").read_bytes()
    flags = ["--window", "second", "--profile", "second"]
    plan = run("plan", *flags)
    assert not any(c["kind"] == "skill" for c in plan["changes"])
    second = apply(plan, *flags)
    assert set(json.loads((home / "mcp.json").read_bytes())["servers"]) == {"aag", "aag-second"}
    run("rollback", *flags, "--run-id", second["run_id"], "--authorize")
    assert (home / "mcp.json").read_bytes() == raw and not run("plan")["changes"]
    run("rollback", "--run-id", first["run_id"], "--authorize")
    assert not (home / "mcp.json").exists()


def test_same_content_replacement_is_preserved(session):
    run, apply, home, _, _ = session
    result = apply(run("plan"))
    path = home / "guide.md"
    replacement = home / "replacement.md"
    replacement.write_bytes(path.read_bytes())
    replacement.replace(path)
    restored = run("rollback", "--authorize", "--run-id", result["run_id"], status=1)
    assert str(path) in restored["conflicts"] and path.exists()
