"""Publication and recovery on real disposable checkouts and private runtimes."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from test_modules import FLOW, REVIEWER, apply, private_manifest
from test_onboarding import session as session
from test_parallel_scenario import binding, create, participant, request, reserved, setup
from test_parallel_worktrees import git

from aag.adapters import worktrees
from aag.adapters.storage import onboarding
from aag.adapters.storage.onboarding import OnboardingFiles
from aag.application.service import Ecosystem, GovernanceService, initialize_project
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.interfaces.cli import main


def cli(capsys, args, status=0):
    code = main(list(map(str, args)))
    streams = capsys.readouterr()
    assert code == status, (streams.err, streams.out[-600:])
    return json.loads(streams.err)["error"]["code"] if code == 2 else json.loads(streams.out)


@pytest.mark.parametrize("manifest", [False, True])
def test_reserved_checkout_includes_versioned_module(tmp_path, capsys, manifest):
    runtime, refs, config = setup(tmp_path)
    repo = tmp_path.resolve() / "A"
    api = repo / "api"
    api.mkdir()
    (api / "file").write_bytes(b"tracked")
    if manifest:
        initialize_project(api, "internal")
    git(repo, "add", "api")
    git(repo, "commit", "-m", "track module")
    git(repo, "update-ref", "refs/remotes/origin/develop", "HEAD")
    tree, = create(runtime, "module", refs["A"])
    actor = runtime.request(participant(tree, "editor"))["session_ref"]
    claim = runtime.request(request("claim", **binding(tree), session_ref=actor, generation=0))
    writer = runtime.route(claim["context"])
    target = writer.workspace / "api"
    assert (target / "file").read_bytes() == b"tracked"
    assert (target / ".aag/project.yaml").exists() == manifest
    assert worktrees.inspect_checkout(target)["workspace_id"] == worktrees.inspect_checkout(
        writer.workspace)["workspace_id"]
    local = GovernanceService(target, config_file=config)
    assert local.paths == writer.paths
    flags = ["--config", config, "--workspace", target, "modules", "enable", "--scope", "project",
             "--host", "codex", REVIEWER]
    plan = cli(capsys, flags)
    assert cli(capsys, [*flags, "--confirm", plan["plan_digest"]], 2) == "work_context_required"
    assert not (target / ".codex").exists()
    assert local.modules().read()["source"] == "default"
    assert not git(writer.workspace, "status", "--porcelain")
    # A similar textual prefix confers no relationship to this checkout.
    other = writer.workspace.with_name(writer.workspace.name + "-2") / "api"
    other.mkdir(parents=True)
    separate = GovernanceService(other, config_file=config)
    installed = apply(separate, "enable", host=["codex"], selectors=[REVIEWER])
    apply(separate, "rollback", run_id=installed["run_id"])
    apply(writer, "enable", host=["codex"], selectors=[REVIEWER])
    assert not (target / ".codex").exists()


def test_expiration_keeps_original_receipt_across_restart(tmp_path, capsys, monkeypatch):
    from aag.interfaces import parallel

    runtime, config, claim = reserved(tmp_path)
    ctx = claim["context"]
    writer = runtime.route(ctx)
    context = tmp_path / "ctx.json"
    context.write_bytes(json.dumps(ctx).encode())
    flags = ["--config", config, "--ecosystem", "demo", "--work-context", context, "modules",
             "enable", "--scope", "project", "--module-profile", "specialists", "--host", "codex"]
    plan = cli(capsys, flags)
    original = OnboardingFiles.write

    def expire(files, change):
        original(files, change)
        if change["kind"] == "agent":
            runtime.clock = lambda: claim["expires"]

    with monkeypatch.context() as patch:
        patch.setattr(parallel, "runtime", lambda *args: runtime)
        patch.setattr(OnboardingFiles, "write", expire)
        result = cli(capsys, [*flags, "--confirm", plan["plan_digest"]], 1)
    assert result["status"] == "incomplete" and result["error"] == "reservation_expired"
    run_id = result["run_id"]
    assert result["recovery"]["run_id"] == run_id
    folder = writer.workspace / ".codex/agents"
    agent, = folder.iterdir()
    assert agent.name == "aag-architect.toml"
    raw = agent.read_bytes()
    diagnostics = ["--config", config, "--workspace", writer.workspace, "modules", "doctor"]
    report = cli(capsys, diagnostics, 1)
    assert report["status"] == "incomplete" and report["pending"][0]["run_id"] == run_id
    assert report["pending"][0]["action"] == "modules rollback"
    restarted = Ecosystem("demo", config_file=config).parallel("idea")
    restarted.clock = lambda: claim["expires"] + 1
    second = restarted.request(participant(ctx, "next"))["session_ref"]
    recovered = restarted.request(request("recover", **binding(ctx), session_ref=second, generation=1))
    owner = restarted.route(recovered["context"])
    observer = restarted.request(participant(ctx, "audit", "review"))["session_ref"]
    view = restarted.request(request("status", work_id=ctx["work_id"], session_ref=observer))
    reviewer = restarted.route(view["targets"][0]["context"])
    for service, error in ((writer, "reservation_stale"), (reviewer, "writer_required")):
        with pytest.raises(GovernanceError) as denied:
            apply(service, "rollback", run_id=run_id)
        assert denied.value.code == error
    blocked = owner.modules("project").change("enable", profile="specialists", host=["codex"])
    assert "module_recovery_required" in blocked["conflicts"]
    assert blocked["pending"][0]["run_id"] == run_id
    with pytest.raises(GovernanceError):
        owner.modules("project").change("enable", profile="specialists", host=["codex"],
                                        confirm=blocked["plan_digest"])
    assert list(folder.iterdir()) == [agent] and agent.read_bytes() == raw
    assert owner.modules().read()["source"] == "default"
    assert apply(owner, "rollback", run_id=run_id)["restored"] == [str(agent)]
    assert not list(folder.iterdir())
    assert not apply(owner, "rollback", run_id=run_id)["restored"]
    assert not cli(capsys, diagnostics).get("pending")
    complete = apply(owner, "enable", profile="specialists", host=["codex"])
    assert len(list(folder.iterdir())) == 10
    apply(owner, "rollback", run_id=complete["run_id"])
    assert not list(folder.iterdir()) and owner.modules().read()["source"] == "default"


def test_existing_module_and_adoption_use_the_same_root_lock(tmp_path):
    runtime, refs, config = setup(tmp_path)
    source = worktrees.inspect_checkout(tmp_path.resolve() / "A")
    checkout = tmp_path.resolve() / "wt" / "existing"
    worktrees.create_worktree(source, checkout, "feat/existing", authorized=True,
                              base=worktrees.base_commit(source))
    internal = checkout / "api"
    internal.mkdir()
    local = GovernanceService(internal, config_file=config)
    root = GovernanceService(checkout, config_file=config)
    options = dict(host=["codex"], selectors=[REVIEWER])
    with root.workspace_lock, pytest.raises(GovernanceError) as busy:
        apply(local, "enable", **options)
    assert busy.value.code == "workspace_busy"
    assert not (internal / ".codex").exists()
    installed = apply(local, "enable", **options)
    agent = Path(installed["hosts"][0]["path"])
    raw = agent.read_bytes()
    actions = [("disable", dict(selectors=[REVIEWER])), ("enable", dict(host=["claude"])),
               ("rollback", dict(run_id=installed["run_id"]))]
    plans = [local.modules("project").change(action, **args) for action, args in actions]
    work = runtime.request(request("create", reference="existing", request_id="existing"))
    tree = runtime.worktree("adopt", work["work_id"], refs["A"], path=checkout, allow_dirty=True)
    session = runtime.request(participant(tree, "editor"))["session_ref"]
    runtime.request(request("claim", **binding(tree), session_ref=session, generation=0))
    for (action, args), plan in zip(actions, plans):
        with pytest.raises(GovernanceError) as denied:
            local.modules("project").change(action, confirm=plan["plan_digest"], **args)
        assert denied.value.code == "work_context_required"
        assert agent.read_bytes() == raw and not (internal / ".claude").exists()
    # Even under another spelling the index also recognizes the physical identity.
    with pytest.raises(GovernanceError) as denied:
        runtime.index.require_unmanaged(tmp_path / "alias",
                                        physical=worktrees.inspect_checkout(internal)["workspace_id"])
    assert denied.value.code == "work_context_required"


@pytest.mark.parametrize("mode", ["removal", "rollback", "crash"])
def test_interrupted_withdrawal_reconciles_with_current_writer(tmp_path, monkeypatch, mode):
    runtime, config, claim = reserved(tmp_path)
    ctx = claim["context"]
    writer = runtime.route(ctx)
    installed = apply(writer, "enable", profile="specialists", host=["codex"])
    originals = {Path(row["path"]): Path(row["path"]).read_bytes() for row in installed["hosts"]}
    selection = writer.modules("project").paths["project"]
    previous = selection.read_bytes()
    original = Path.unlink
    removed = []

    def interrupt(path, *args, **kwargs):
        original(path, *args, **kwargs)
        if path in originals:
            removed.append(path)
            if mode == "crash":
                raise KeyboardInterrupt
            runtime.clock = lambda: claim["expires"]

    action = "enable" if mode == "removal" else "rollback"
    kwargs = {"profile": "essential"} if mode == "removal" else {"run_id": installed["run_id"]}
    plan = writer.modules("project").change(action, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", interrupt)
        if mode == "crash":
            with pytest.raises(KeyboardInterrupt):
                writer.modules("project").change(action, confirm=plan["plan_digest"], **kwargs)
            run_id = installed["run_id"]
        else:
            result = writer.modules("project").change(action, confirm=plan["plan_digest"], **kwargs)
            assert result["status"] == "incomplete" and result["error"] == "reservation_expired"
            run_id = result["run_id"]
    gone, = removed
    assert not gone.exists() and selection.read_bytes() == previous
    second = Ecosystem("demo", config_file=config).parallel("idea")
    second.clock = lambda: claim["expires"]
    actor = second.request(participant(ctx, "substitute"))["session_ref"]
    recovered = second.request(request("recover", **binding(ctx), session_ref=actor, generation=1))
    owner = second.route(recovered["context"])
    pending, = owner.modules().read(doctor=True)["pending"]
    assert pending["run_id"] == run_id
    assert owner.modules().read("aag-reviewer")["reference"] == REVIEWER
    blocked = owner.modules("project").change("enable", profile="specialists", host=["codex"])
    assert "module_recovery_required" in blocked["conflicts"]
    with pytest.raises(GovernanceError) as stale:
        apply(writer, "rollback", run_id=run_id)
    assert stale.value.code == "reservation_stale"
    apply(owner, "rollback", run_id=run_id)
    assert not owner.modules().read(doctor=True).get("pending")
    assert not apply(owner, "rollback", run_id=run_id)["restored"]
    if mode == "removal":
        assert selection.read_bytes() == previous
        assert all(path.read_bytes() == contents for path, contents in originals.items())
        assert all(owner.modules().files.owned(path, kind="agent") for path in originals)
        apply(owner, "rollback", run_id=installed["run_id"])
    assert all(not path.exists() for path in originals)
    assert not selection.exists() and owner.modules().read()["source"] == "default"


def test_partial_does_not_own_external_edits_or_another_project(tmp_path, monkeypatch):
    runtime, config, claim = reserved(tmp_path)
    owner = runtime.route(claim["context"])
    original = OnboardingFiles.write

    def interrupt(files, change):
        original(files, change)
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(OnboardingFiles, "write", interrupt)
        with pytest.raises(KeyboardInterrupt):
            apply(owner, "enable", profile="specialists", host=["codex"])
    pending, = owner.modules().read(doctor=True)["pending"]
    run_id = pending["run_id"]
    path, = (owner.workspace / ".codex/agents").iterdir()
    independent = GovernanceService(tmp_path.resolve() / "A", config_file=config)
    assert not independent.modules().read(doctor=True).get("pending")
    separate = apply(independent, "enable", selectors=[REVIEWER], host=["codex"])
    apply(owner, "enable", selectors=["aag-workflows/feature"])
    assert owner.modules().read("feature")["body"]["kind"] == "workflow"
    replacement = path.with_suffix(".other")
    replacement.write_bytes(path.read_bytes())
    replacement.replace(path)
    for data in (path.read_bytes(), b"external"):
        path.write_bytes(data)
        preview = owner.modules("project").change("rollback", run_id=run_id)
        assert str(path) in preview["conflicts"]
        with pytest.raises(GovernanceError):
            owner.modules("project").change("rollback", run_id=run_id, confirm=preview["plan_digest"])
        assert path.read_bytes() == data
    assert Path(separate["hosts"][0]["path"]).exists()
    assert owner.modules().read(doctor=True)["pending"] == [pending]


def test_onboarding_incomplete_discovered_from_modules_and_rolled_back(session, monkeypatch):
    run, publish, home, workspace, tools = session
    opts = dict(flags=["--home", tools, "--user-home", home, "--host", "codex", "--scope", "project"])
    publish(run("plan", **opts), **opts)
    local = GovernanceService(workspace, config_file=tools / "config/config.toml")
    installed = apply(local, "enable", selectors=[REVIEWER], host=["codex"])
    target = Path(installed["hosts"][0]["path"])
    original = target.read_bytes()
    write = OnboardingFiles.write

    def interrupted(files, change):
        write(files, change)
        if change["kind"] == "agent":
            raise OSError("interrupted after removal")

    flags = ["--module-profile", "essential"]
    plan = run("plan", *flags, **opts)
    with monkeypatch.context() as patch:
        patch.setattr(OnboardingFiles, "write", interrupted)
        result = publish(plan, *flags, status=1, **opts)
    assert not target.exists() and result["status"] == "incomplete"
    pending, = local.modules().read(doctor=True)["pending"]
    assert pending == result["recovery"] and pending["action"] == "onboard rollback"
    assert pending["host"] == "codex" and pending["run_id"] == result["run_id"]
    assert "module_recovery_required" in run("plan", *flags, status=1, **opts)["conflicts"]
    assert "module_recovery_required" in local.modules("project").change(
        "enable", profile="essential")["conflicts"]
    undo = ["--authorize", "--run-id", result["run_id"]]
    assert run("rollback", *undo, **opts)["status"] == "rolled_back"
    assert not run("rollback", *undo, **opts)["changed"]
    assert target.read_bytes() == original and not local.modules().read(doctor=True).get("pending")
    apply(local, "rollback", run_id=installed["run_id"])
    assert not target.exists()


def test_onboarding_revalidates_personal_selection_before_undo(session, tmp_path):
    run, publish, home, workspace, tools = session
    opts = dict(flags=["--home", tools, "--user-home", home, "--host", "codex", "--scope", "project"])
    publish(run("plan", **opts), **opts)
    local = GovernanceService(workspace, config_file=tools / "config/config.toml")
    source = private_manifest(tmp_path)
    imported = apply(local, "import", scope="user", source=source)
    apply(local, "approve", scope="user", module="team-java", digest=imported["inspection"]["digest"])
    apply(local, "enable", scope="user", selectors=["team-java/hotfix"])
    flags = ["--module-profile", "essential"]
    operation = publish(run("plan", *flags, **opts), *flags, **opts)
    undo = ["--authorize", "--run-id", operation["run_id"]]
    path = source / "hotfix.json"
    data = path.read_bytes()
    path.write_bytes(b"{}")
    assert run("rollback", *undo, status=2, **opts) == "module_changed"
    assert local.modules().read()["profile"] == "essential"
    path.write_bytes(data)
    assert run("rollback", *undo, **opts)["status"] == "rolled_back"
    assert local.modules().read("hotfix")["source"] == "user"


def test_adopted_onboarding_batch_needs_authorized_checkout(tmp_path, session, monkeypatch):
    runtime, refs, config = setup(tmp_path)
    run, publish, home, _, _ = session
    source = worktrees.inspect_checkout(tmp_path.resolve() / "A")
    checkout = tmp_path.resolve() / "wt" / "migrate"
    worktrees.create_worktree(source, checkout, "feat/migrate", authorized=True, base=worktrees.base_commit(source))
    prefix = ["--config", config, "--workspace", checkout]
    flags = ["--user-home", home, "--host", "codex", "--scope", "project", "--window", "earlier"]
    opts = dict(prefix=prefix, flags=flags)
    publish(run("plan", **opts), **opts)
    local = GovernanceService(checkout, config_file=config)
    installed = apply(local, "enable", selectors=[REVIEWER], host=["codex"])
    target = Path(installed["hosts"][0]["path"])
    raw = target.read_bytes()
    original = OnboardingFiles.write

    def interrupt(files, change):
        original(files, change)
        if change["kind"] == "agent":
            raise OSError("interrupted")

    profile = ["--module-profile", "essential"]
    plan = run("plan", *profile, **opts)
    with monkeypatch.context() as patch:
        patch.setattr(OnboardingFiles, "write", interrupt)
        result = publish(plan, *profile, status=1, **opts)
    assert not target.exists()
    work = runtime.request(request("create", reference="migrate", request_id="migrate"))
    tree = runtime.worktree("adopt", work["work_id"], refs["A"], path=checkout, allow_dirty=True)
    owner = runtime.request(participant(tree, "editor"))["session_ref"]
    claimed = runtime.request(request("claim", **binding(tree), session_ref=owner, generation=0))
    reader = runtime.request(participant(tree, "view", "review"))["session_ref"]
    view = runtime.request(request("status", work_id=tree["work_id"], session_ref=reader))
    undo = ["--authorize", "--run-id", result["run_id"]]
    assert run("rollback", *undo, status=2, **opts) == "work_context_required"
    context = tmp_path / "route.json"
    routed = dict(prefix=["--config", config, "--ecosystem", "demo", "--work-context", context], flags=flags)
    context.write_bytes(json.dumps(view["targets"][0]["context"]).encode())
    assert run("rollback", *undo, status=2, **routed) == "writer_required"
    assert not target.exists()
    context.write_bytes(json.dumps(claimed["context"]).encode())
    assert run("rollback", *undo, **routed)["status"] == "rolled_back"
    assert target.read_bytes() == raw
    assert not local.modules().read(doctor=True).get("pending")


def test_expiration_before_first_agent_leaves_no_debt(tmp_path, monkeypatch):
    runtime, _, claim = reserved(tmp_path)
    owner = runtime.route(claim["context"])
    options = dict(profile="specialists", host=["codex"])
    start = OnboardingFiles.start

    def expire(files, plan_digest):
        run = start(files, plan_digest)
        runtime.clock = lambda: claim["expires"]
        return run

    monkeypatch.setattr(OnboardingFiles, "start", expire)
    plan = owner.modules("project").change("enable", **options)
    result = owner.modules("project").change("enable", confirm=plan["plan_digest"], **options)
    assert result["status"] == "incomplete" and result["error"] == "reservation_expired"
    assert not result["restored"] and not (owner.workspace / ".codex").exists()
    doctor = owner.modules().read(doctor=True)
    assert not doctor.get("pending") and doctor["source"] == "default"


def test_undo_after_io_failure_reuses_ownership_and_original_run(tmp_path, monkeypatch):
    workspace = tmp_path.resolve() / "local"
    workspace.mkdir()
    local = GovernanceService(workspace, tmp_path / "runtime")
    installed = apply(local, "enable", selectors=[REVIEWER], host=["codex"])
    target = Path(installed["hosts"][0]["path"])
    original = target.read_bytes()
    original_unlink = Path.unlink

    def interrupted(path, *args, **kwargs):
        if path == target:
            raise PermissionError("file in use")
        return original_unlink(path, *args, **kwargs)

    run = installed["run_id"]
    preview = local.modules("project").change("rollback", run_id=run)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", interrupted)
        result = local.modules("project").change("rollback", run_id=run, confirm=preview["plan_digest"])
    assert result["status"] == "incomplete" and result["error"] == "rollback_failed"
    assert result["recovery"]["run_id"] == run and target.read_bytes() == original
    assert local.modules().files.owned(target, kind="agent")
    assert local.modules().read(doctor=True)["pending"] == [result["recovery"]]
    apply(local, "rollback", run_id=run)
    assert not target.exists() and not local.modules().read(doctor=True).get("pending")


def test_source_identity_and_default_rollback_are_bound(tmp_path):
    workspace = tmp_path.resolve() / "local"
    workspace.mkdir()
    local = GovernanceService(workspace, tmp_path / "runtime")
    run = apply(local, "enable", profile="development")["run_id"]
    preview = local.modules("project").change("rollback", run_id=run)
    assert preview["effective"]["source"] == "default"
    personal = apply(local, "enable", scope="user", profile="essential")
    current = local.modules("project").change("rollback", run_id=run)
    assert current["effective"]["source"] == "user" and current["effective"]["identity"]
    assert current["plan_digest"] != preview["plan_digest"]
    with pytest.raises(GovernanceError) as stale:
        local.modules("project").change("rollback", run_id=run, confirm=preview["plan_digest"])
    assert stale.value.code == "module_preview_changed"
    apply(local, "rollback", scope="user", run_id=personal["run_id"])
    assert local.modules("user").read()["source"] == "default"
    assert local.modules().read()["profile"] == "development"
    apply(local, "rollback", run_id=run)
    assert local.modules().read()["source"] == "default"
    assert not local.modules().read()["enabled"]


@pytest.mark.parametrize("fault", ["approval", "capability", "none"])
def test_host_activation_checks_unrequested_private_agent(tmp_path, fault):
    workspace = tmp_path.resolve() / "local"
    workspace.mkdir()
    config = tmp_path / "operator.toml"
    config.write_bytes(b'[mcp]\ncapabilities=["tasks","modules"]')
    local = GovernanceService(workspace, tmp_path / "runtime", config)
    source = private_manifest(tmp_path, hotfix={"requires": ["java-review"]},
                              **{"java-review": {"capabilities": ["tasks"]}})
    imported = apply(local, "import", scope="user", source=source)
    apply(local, "approve", scope="user", module="team-java", digest=imported["inspection"]["digest"])
    apply(local, "enable", scope="user", selectors=["team-java/hotfix"])
    apply(local, "enable", selectors=[REVIEWER])
    (source / "hotfix.json").write_bytes(b"{}")
    options = dict(host=["codex"], selectors=[REVIEWER])
    if fault == "approval":
        apply(local, "revoke", scope="user", module="team-java")
        with pytest.raises(GovernanceError) as revoked:
            local.modules("project").change("enable", **options)
        assert revoked.value.code == "module_not_approved"
    elif fault == "capability":
        config.write_bytes(b'[mcp]\ncapabilities=["modules"]')
        preview = local.modules("project").change("enable", **options)
        assert preview["missing"] == ["tasks"]
        with pytest.raises(GovernanceError):
            local.modules("project").change("enable", confirm=preview["plan_digest"], **options)
    else:
        result = apply(local, "enable", **options)
        assert {row["id"] for row in result["hosts"]} == {"aag-reviewer", "java-review"}
        assert "hotfix" in result["retained"]
        return
    assert not (workspace / ".codex").exists()


def project_commands(session, host):
    run, publish, home, workspace, tools = session
    opts = dict(flags=["--home", tools, "--user-home", home, "--host", host, "--scope", "project"])
    publish(run("plan", **opts), **opts)
    config = tools / "config/config.toml"
    return opts, ["--config", config, "--workspace", workspace, "modules"], tools / "runtime/state"


def module_change(capsys, command, action, *arguments):
    args = [*command, action, "--scope", "project", *arguments]
    plan = cli(capsys, args)
    return cli(capsys, [*args, "--confirm", plan["plan_digest"]])


def restarted_doctor(command, status=0):
    result = subprocess.run([sys.executable, "-m", "aag", *command, "doctor", "--scope", "project"],
                            capture_output=True)
    assert result.returncode == status, result.stderr
    return json.loads(result.stdout)


def publication_snapshot(state, agents):
    files = [p for folder in ("onboarding/runs", "onboarding/owners", "modules")
             for p in (state / folder).rglob("*") if p.is_file()]
    return {p: (p.stat().st_ino, p.read_bytes()) if p.exists() else None for p in files + agents}


@pytest.mark.parametrize("host", ["codex", "copilot-jetbrains", None])
def test_out_of_order_onboarding_has_no_effect(session, capsys, host):
    run, publish, *_ = session
    opts, command, state = project_commands(session, host or "codex")
    agents = []
    if host:
        installed = module_change(capsys, command, "enable", "--host", host, REVIEWER)
        target = Path(installed["hosts"][0]["path"])
        agents.append(target)
        original = target.read_bytes()
    flags = ["--module-profile", "essential" if host else "development"]
    first = publish(run("plan", *flags, **opts), *flags, **opts)
    assert not any(p.exists() for p in agents)
    second = module_change(capsys, command, "enable", *([FLOW] if host else ["--module-profile", "engineering"]))
    selection = cli(capsys, [*command, "list"])
    if host:
        assert [row["reference"] for row in selection["enabled"]] == [FLOW]
    else:
        assert selection["profile"] == "engineering" and not selection["hosts"]
    undo = ["--run-id", first["run_id"], "--authorize"]
    previous = publication_snapshot(state, agents)
    for _ in range(2):
        refused = run("rollback", *undo, status=1, **opts)
        assert refused["status"] == "incomplete" and not refused["changed"]
        assert publication_snapshot(state, agents) == previous
        assert refused["error"] == "rollback_conflict" and "most recent" in refused["remediation"]
        assert "recovery" not in refused
        assert cli(capsys, [*command, "list"]) == selection
        assert not cli(capsys, [*command, "doctor"]).get("pending")
    assert not restarted_doctor(command).get("pending")
    assert not cli(capsys, [*command, "enable", "--scope", "project", "--module-profile", "essential"])["conflicts"]
    module_change(capsys, command, "rollback", "--run-id", second["run_id"])
    assert cli(capsys, [*command, "list"])["profile"] == flags[-1]
    assert run("rollback", *undo, **opts)["status"] == "rolled_back"
    if host:
        assert target.read_bytes() == original
        module_change(capsys, command, "rollback", "--run-id", installed["run_id"])
        assert not target.exists()
    assert cli(capsys, [*command, "list"])["source"] == "default"


@pytest.mark.parametrize("remove", [True, False])
def test_final_receipt_failure_is_recoverable(session, capsys, monkeypatch, remove):
    run, publish, *_ = session
    opts, command, state = project_commands(session, "codex")
    initial = [REVIEWER] if remove else ["--module-profile", "essential"]
    installed = module_change(capsys, command, "enable", "--host", "codex", *initial)
    selection, = (state / "modules").glob("*.json")
    previous = selection.read_bytes()
    flags = ["--module-profile", "essential" if remove else "specialists"]
    plan = run("plan", *flags, **opts)
    agents = [Path(row["path"]) for row in plan["changes"] if row["kind"] == "agent"]
    assert len(agents) == (1 if remove else 10)
    original = {p: p.read_bytes() if p.exists() else None for p in agents}
    failures = []
    replace, write = Path.replace, onboarding._write

    def fail_final(path, data):
        if path.name == "receipt.json" and json.loads(data)["status"] == "applied":
            failures.append(path)
            raise OSError(28, "No space left on device")

    def at_replace(temp, path):
        fail_final(path, temp.read_bytes())
        return replace(temp, path)

    def before_staging(path, data, *args, **kwargs):
        fail_final(path, data)
        return write(path, data, *args, **kwargs)

    with monkeypatch.context() as patch:
        if remove:
            patch.setattr(Path, "replace", at_replace)
        else:
            patch.setattr(onboarding, "_write", before_staging)
        result = publish(plan, *flags, status=1, **opts)
    receipt, = failures
    validate("onboarding_result", result)
    assert result["status"] == "incomplete" and result["error"] == "write_failed"
    assert result["conflicts"] == ["write_failed"] and result["remediation"]
    assert result["run_id"] == result["recovery"]["run_id"] == receipt.parent.name
    assert result["recovery"]["status"] == json.loads(receipt.read_bytes())["status"] == "partial"
    assert all(p.exists() != remove and result["changed"].count(str(p)) == 1 for p in agents)
    assert selection.read_bytes() != previous
    assert restarted_doctor(command, 1)["pending"] == [result["recovery"]]
    blocked = cli(capsys, [*command, "enable", "--scope", "project", "--module-profile", "essential"], 1)
    assert "module_recovery_required" in blocked["conflicts"]
    undo = ["--authorize", "--run-id", result["run_id"]]
    assert run("rollback", *undo, **opts)["status"] == "rolled_back"
    assert selection.read_bytes() == previous
    assert {p: p.read_bytes() if p.exists() else None for p in agents} == original
    restored = publication_snapshot(state, agents)
    assert not run("rollback", *undo, **opts)["changed"]
    assert publication_snapshot(state, agents) == restored
    assert not cli(capsys, [*command, "doctor"]).get("pending")
    module_change(capsys, command, "rollback", "--run-id", installed["run_id"])
    assert not selection.exists() and not any(p.exists() for p in agents)


@pytest.mark.parametrize("native", [True, False])
def test_legacy_out_of_order_receipt_only_allows_proven_successor_undo(session, capsys, monkeypatch, native):
    run, publish, *_ = session
    opts, command, state = project_commands(session, "codex")
    if native:
        installed = module_change(capsys, command, "enable", "--host", "codex", REVIEWER)
        target = Path(installed["hosts"][0]["path"])
        original = target.read_bytes()
    flags = ["--module-profile", "essential" if native else "development"]
    first = publish(run("plan", *flags, **opts), *flags, **opts)
    second = module_change(capsys, command, "enable", *([FLOW] if native else ["--module-profile", "engineering"]))
    undo = ["--authorize", "--run-id", first["run_id"]]
    restore = OnboardingFiles._restore

    def legacy(files, run_id, reconcile, preview):
        # Reproduce the old journal with real backups, owners and physical identities.
        return ([], []) if preview is not None else restore(files, run_id, reconcile, preview)

    with monkeypatch.context() as patch:
        patch.setattr(OnboardingFiles, "_restore", legacy)
        assert run("rollback", *undo, status=1, **opts)["status"] == "incomplete"
    pending, = restarted_doctor(command, 1)["pending"]
    assert pending["status"] == "incomplete" and pending["run_id"] == first["run_id"]
    if native:
        assert target.read_bytes() == original
    blocked = cli(capsys, [*command, "enable", "--scope", "project", "--module-profile", "essential"], 1)
    assert "module_recovery_required" in blocked["conflicts"]
    retry = run("rollback", *undo, status=1, **opts)
    assert not retry["changed"] and "most recent" in retry["remediation"]
    if native:
        args = [*command, "rollback", "--scope", "project", "--run-id", second["run_id"]]
        preview = cli(capsys, args)
        target.write_bytes(b"external")
        assert cli(capsys, [*args, "--confirm", preview["plan_digest"]], 2) == "module_preview_changed"
        assert "module_recovery_required" in cli(capsys, args, 1)["conflicts"]
        assert target.read_bytes() == b"external"
        target.write_bytes(original)
    module_change(capsys, command, "rollback", "--run-id", second["run_id"])
    assert cli(capsys, [*command, "doctor"], 1)["pending"] == [pending]
    assert run("rollback", *undo, **opts)["status"] == "rolled_back"
    assert not cli(capsys, [*command, "doctor"]).get("pending")
    if native:
        assert target.read_bytes() == original
        module_change(capsys, command, "rollback", "--run-id", installed["run_id"])
    for result in (first, second):
        receipt = state / "onboarding/runs" / result["run_id"] / "receipt.json"
        assert json.loads(receipt.read_bytes())["status"] == "rolled_back"


@pytest.mark.parametrize("same_bytes", [True, False])
def test_onboarding_validates_all_agents_before_first_restore(session, capsys, same_bytes):
    run, publish, *_ = session
    opts, command, state = project_commands(session, "codex")
    module_change(capsys, command, "enable", "--host", "codex", "--module-profile", "essential")
    flags = ["--module-profile", "specialists"]
    plan = run("plan", *flags, **opts)
    result = publish(plan, *flags, **opts)
    agents = [Path(row["path"]) for row in plan["changes"] if row["kind"] == "agent"]
    target = agents[0]  # Reversed last.
    replacement = target.with_suffix(".other")
    replacement.write_bytes(target.read_bytes() if same_bytes else b"external")
    replacement.replace(target)
    before = publication_snapshot(state, agents)
    refused = run("rollback", "--authorize", "--run-id", result["run_id"], status=1, **opts)
    assert refused["conflicts"] == [str(target)] and not refused["changed"]
    assert publication_snapshot(state, agents) == before
    assert not cli(capsys, [*command, "doctor"]).get("pending")


def test_module_rollback_rehearses_only_the_managed_mcp_entry(session):
    run, publish, home, *_ = session
    config = home / "mcp.json"
    before = b'{"servers":{"legacy":{"command":"other"}}}'
    config.write_bytes(before)
    flags = ["--module-profile", "development"]
    operation = publish(run("plan", *flags), *flags)
    config.write_bytes(config.read_bytes().replace(b"other", b"edited"))
    assert run("rollback", "--run-id", operation["run_id"], "--authorize")["status"] == "rolled_back"
    assert config.read_bytes() == before.replace(b"other", b"edited")
