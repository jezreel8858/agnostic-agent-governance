"""Portable lifecycle fixtures. Native process, Inno and SDK checks run on Windows."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from test_parallel_scenario import binding, participant, repository, request
from test_workspace_discovery import inventory

from aag.adapters import standalone as setup
from aag.adapters import standalone_files as files
from aag.adapters.hosts import onboarding
from aag.adapters.installation import STATE_CONTRACT
from aag.adapters.storage.schema import initialize_coordination
from aag.application.service import GovernanceService, initialize_project, parallel_runtime
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest
from aag.interfaces.cli import main
from aag.packs import load_manifest, read_pack_file


def payload(folder, version="0.2.0", contract=STATE_CONTRACT):
    folder.mkdir()
    (folder / "python").mkdir()
    (folder / "python/python.exe").write_bytes(b"synthetic interpreter")
    (folder / "aag.exe").write_bytes(version.encode())
    manifest = folder / "manifest.json"
    manifest.write_text(json.dumps({
        "schema": 1, "profile": "mcp", "architecture": "x64", "version": version,
        "files": files.inventory(folder), "state_contract": contract,
    }), encoding="ascii")
    return folder, files.digest(manifest)


def activate(home, build, mode="install", source=None):
    args = home, *build, [], mode, source
    setup.apply(*args, canonical_digest(setup.plan(*args)))


def read(home):
    return json.loads((home / "state/standalone.json").read_bytes())


@pytest.fixture
def home(tmp_path, monkeypatch):
    tmp_path = tmp_path.resolve()
    monkeypatch.setattr(setup, "_diagnose", lambda *args, **kwargs: None)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "user")
    (tmp_path / "user").mkdir()
    return tmp_path / "AAG ação"


def test_roll_forward_and_back_with_actual_different_versions(home):
    first = payload(home.parent / "first")
    second = payload(home.parent / "second", "0.2.1")
    activate(home, first)
    saved = read(home)
    activate(home, first)
    assert read(home) == saved
    config = home / "config/config.toml"
    raw = config.read_bytes() + b"\n# custom\n"
    config.write_bytes(raw)
    activate(home, second)
    promoted = read(home)
    assert promoted["previous"] == saved["active"]
    assert promoted["active"] != saved["active"]
    assert (home / "bin/aag.exe").read_bytes() == b"0.2.1"
    db = home / "runtime/state/coordination.sqlite3"
    db.parent.mkdir(parents=True)
    db.write_bytes(b"incompatible")
    with pytest.raises(GovernanceError):
        activate(home, second, "rollback")
    assert read(home) == promoted and db.read_bytes() == b"incompatible"
    db.unlink()
    activate(home, second, "rollback")
    assert read(home)["active"] == saved["active"]
    assert config.read_bytes() == raw and (home / "bin/aag.exe").read_bytes() == b"0.2.0"


@pytest.mark.parametrize("prior", [False, True])
def test_failed_validation_never_promotes_and_allows_retry(home, monkeypatch, prior):
    if prior:
        activate(home, payload(home.parent / "first"))
    before = read(home) if prior else None
    build = payload(home.parent / "second", "0.2.1")
    with monkeypatch.context() as patch:
        def fail(*args, **kwargs):
            raise OSError("candidate failed")
        patch.setattr(setup, "_diagnose", fail)
        with pytest.raises(OSError):
            activate(home, build)
    assert not (home / "state/installing.json").exists()
    assert (read(home) == before if prior else not (home / "bin/aag.exe").exists())
    activate(home, build)
    assert read(home)["active"]


def test_conflict_repair_and_preserving_unowned_files(home):
    build = payload(home.parent / "first")
    activate(home, build)
    root = home / "versions" / read(home)["active"]
    changed = root / "python/python.exe"
    changed.write_bytes(b"user")
    extra = root / "mine"
    extra.write_bytes(b"keep")
    activate(home, build)
    assert read(home)["active"] != root.name
    report = setup.remove(home, home.parent)
    assert str(changed) in report and str(extra) in report
    assert changed.read_bytes() == b"user" and extra.read_bytes() == b"keep"
    assert (home / "config/config.toml").exists()
    assert not (home / "bin/aag.exe").exists()
    activate(home, build)


@pytest.mark.parametrize("point", ["before", "between", "partial", "physical", "launcher", "receipt"])
def test_removal_resumes_after_physical_and_receipt_interruptions(home, monkeypatch, point):
    first = payload(home.parent / "first")
    second = payload(home.parent / "second", "0.2.1")
    activate(home, first)
    activate(home, second)
    saved = read(home)
    previous = home / "versions" / saved["previous"]
    active = home / "versions" / saved["active"]
    launcher = home / "bin/aag.exe"
    foreign = active / "mine"
    foreign.write_bytes(b"local data")
    config = home / "config/config.toml"
    original = config.read_bytes()
    target = {"before": previous / "aag.exe", "between": active / "python/python.exe",
              "partial": active / "aag.exe", "physical": previous / "manifest.json",
              "launcher": launcher, "receipt": home / "state/standalone.json"}[point]
    unlink = Path.unlink

    def stop(path, *args, **kwargs):
        if path == target:
            if point in ("physical", "launcher"):
                unlink(path, *args, **kwargs)
            raise PermissionError("interrupted")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", stop)
        for _ in range(2 if point in ("before", "between", "partial") else 1):
            with pytest.raises(PermissionError):
                setup.remove(home, home.parent)
            assert (home / "state/removing.json").exists()
            if point not in ("launcher", "receipt"):
                assert launcher.exists()
    if point in ("between", "partial", "launcher"):
        activate(home, second, "repair")
        restored = read(home)
        assert launcher.exists() and restored["active"] in restored["versions"]
        assert all((home / "versions" / k).is_dir() for k in restored["versions"])
        assert not restored["previous"] or restored["previous"] in restored["versions"]
    setup.remove(home, home.parent)
    assert not launcher.exists() and not (home / "state/standalone.json").exists()
    assert not (home / "state/removing.json").exists()
    assert config.read_bytes() == original and foreign.read_bytes() == b"local data"
    assert not previous.exists() and not (active / "python/python.exe").exists()


def test_external_version_disappearance_does_not_authorize_deletion(home):
    build = payload(home.parent / "one")
    activate(home, build)
    root = home / "versions" / read(home)["active"]
    root.rename(home / "moved")
    with pytest.raises(GovernanceError):
        setup.remove(home, home.parent)
    assert (home / "bin/aag.exe").is_file()
    assert (home / "moved/python/python.exe").is_file()
    with pytest.raises(GovernanceError):
        activate(home, build, "repair")


def test_damaged_artifact_and_unowned_home(home):
    build = payload(home.parent / "first")
    home.mkdir()
    unknown = home / "mine"
    unknown.touch()
    with pytest.raises(GovernanceError):
        activate(home, build)
    unknown.unlink()
    (build[0] / "aag.exe").write_bytes(b"changed")
    with pytest.raises(GovernanceError):
        activate(home, build)
    assert not list(home.iterdir())


def test_migration_is_a_cold_copy_without_ownership_of_prior_hosts(home):
    config = home.parent / "old/config/config.toml"
    config.parent.mkdir(parents=True)
    original = b'runtime_dir = "../runtime"\n[mcp]\ncapabilities=["parallel"]\n'
    config.write_bytes(original)
    state = home.parent / "old/runtime/state"
    (state / "onboarding").mkdir(parents=True)
    (state / "onboarding/old.json").touch()
    (state / "inventory.json").write_bytes(b"[]")
    activate(home, payload(home.parent / "new"), source=config)
    assert config.read_bytes() == original == (home / "config/config.toml").read_bytes()
    assert not (home / "runtime/state/onboarding/old.json").exists()
    (state / "inventory.json").write_bytes(b"independent")
    assert (home / "runtime/state/inventory.json").read_bytes() == b"[]"


def test_migration_keeps_empty_workspace_binding_without_reusing_database_identity(home):
    source = home.parent / "old"
    source.mkdir()
    config = source / "config.toml"
    config.write_text("runtime_dir='runtime'\n")
    project = home.parent / "workspace"
    project.mkdir()
    initialize_project(project, "empty")
    original = GovernanceService(project, config_file=config)
    assert not original.pending()["items"]
    snapshot = files.inventory(source)
    activate(home, payload(home.parent / "build"), source=config)
    destination = GovernanceService(project, config_file=home / "config/config.toml")
    assert not destination.pending()["items"]
    assert destination.store.evidence_scope() != original.store.evidence_scope()
    assert files.inventory(source) == snapshot


@pytest.mark.parametrize("phase", ["window", "work", "tree", "lease"])
def test_migration_refuses_bound_state_before_copy_and_preserves_source(home, phase):
    base = home.parent / "old"
    base.mkdir()
    config = base / "config.toml"
    config.write_text(f"runtime_dir='runtime'\n[parallel]\nallowed=['{base}']\nworktree_dir='{base / 'wt'}'\n",
                      encoding="utf8")
    a, b = base / "A", base / "B"
    repository(a)
    repository(b)
    runtime = parallel_runtime("idea", config_file=config, workspace=a)
    runtime.windows.setup(a)
    options = {"source": "inventory", "inventory": inventory(base / "two.json", a, b)}
    preview = runtime.windows.sync(**options, dry_run=True)
    admitted = runtime.windows.sync(**options, admit=preview["admission_digest"])
    assert len(admitted["projects"]) == 2
    create = request("create", reference="original", request_id="request")
    if phase != "window":
        work = runtime.request(create)
    if phase in {"tree", "lease"}:
        tree = runtime.worktree("create", work["work_id"], admitted["projects"][0]["project_ref"],
                                branch="feat/first")
    if phase == "lease":
        owner = runtime.request(participant(tree, "editor"))["session_ref"]
        runtime.request(request("claim", **binding(tree), session_ref=owner, generation=0))
    saved = files.inventory(base / "runtime")
    with pytest.raises(GovernanceError) as error:
        activate(home, payload(home.parent / "build"), source=config)
    assert error.value.code == "migration_identity_bound"
    assert not home.exists() and files.inventory(base / "runtime") == saved
    assert runtime.windows.selected()["generation"] == admitted["generation"]
    if phase != "window":
        assert runtime.request(create) == work
        status = runtime.request(request("status", work_id=work["work_id"]))
        if phase == "lease":
            assert status["targets"][0]["occupied"]


@pytest.mark.parametrize("sidecar", ["-wal", "-journal", "-shm", "invalid", "changed", "empty"])
def test_migration_requires_cold_complete_unchanged_state(home, sidecar):
    state = home.parent / "old/runtime/state"
    state.mkdir(parents=True)
    config = state.parents[1] / "config.toml"
    config.write_text("runtime_dir='runtime'\n")
    db = state / "coordination.sqlite3"
    with closing(sqlite3.connect(db)) as conn:
        initialize_coordination(conn)
    build = payload(home.parent / "build")
    args = home, *build, [], "install", config
    preview = setup.plan(*args)
    if sidecar == "empty":
        setup.apply(*args, canonical_digest(preview))
        assert db.read_bytes() == (home / "runtime/state" / db.name).read_bytes()
        return
    if sidecar == "changed":
        raw = db.read_bytes()
        db.rename(state / "saved")
        db.write_bytes(raw)
        (state / "saved").unlink()
    elif sidecar == "invalid":
        db.write_bytes(b"incomplete")
    else:
        db.with_name(db.name + sidecar).write_bytes(b"pending")
    before = files.inventory(state)
    with pytest.raises(GovernanceError):
        setup.apply(*args, canonical_digest(preview))
    assert not home.exists() and files.inventory(state) == before


def change_pack(monkeypatch, *, reshape):
    def resource(name):
        if name.endswith("/references/new.md"):
            return "# New in second version\n"
        raw = read_pack_file(name)
        if name.endswith(("/initialize-aag/SKILL.md", "/references/installation.md")):
            return raw + "\nUpdated pack.\n"
        return raw

    def manifest():
        pack = json.loads(json.dumps(load_manifest()))
        entry = next(s for s in pack["skills"] if s["id"] == "initialize-aag")
        refs = entry["references"]
        if reshape:
            refs.remove("skills/initialize-aag/references/verification.md")
            refs.append("skills/initialize-aag/references/new.md")
        return pack

    monkeypatch.setattr(onboarding, "read_pack_file", resource)
    monkeypatch.setattr(onboarding, "load_manifest", manifest)


@pytest.mark.parametrize("case", ["shared", "reshape", "manual", "replaced", "interrupted"])
def test_rollback_reconciles_real_pack_for_shared_profiles(home, monkeypatch, capsys, case):
    hosts = ["copilot-jetbrains"]
    user = Path.home()
    first = payload(home.parent / "one")
    second = payload(home.parent / "two", "0.2.1")

    def run(build, mode="install"):
        args = home, *build, hosts, mode, None
        setup.apply(*args, canonical_digest(setup.plan(*args)))

    run(first)
    skill = user / ".copilot/skills/initialize-aag"
    reference = skill / "references/installation.md"
    original = files.inventory(skill)
    for profile in ("left", "right"):
        project = home.parent / profile
        project.mkdir()
        base = ["--workspace", str(project), "onboard"]
        flags = ["--home", str(home), "--user-home", str(user), "--host", hosts[0], "--profile", profile,
                 "--window", profile, "--mcp-file", str(user / (profile + ".json")),
                 "--instructions-file", str(user / (profile + ".md"))]
        assert main([*base, "plan", *flags]) == 0
        preview = json.loads(capsys.readouterr().out)
        assert main([*base, "apply", *flags, "--authorize", "--admit", "--plan-digest", preview["plan_digest"]]) == 0
        assert json.loads(capsys.readouterr().out)["status"] == "applied"
    with monkeypatch.context() as version:
        change_pack(version, reshape=case == "reshape")
        run(second)
    changed = files.inventory(skill)
    for name in ("SKILL.md", "references/installation.md"):
        assert original[name] != changed[name]
    if case == "reshape":
        assert "references/new.md" in changed and "references/verification.md" not in changed
    before = read(home)
    if case in ("manual", "replaced"):
        saved = reference.read_bytes()
        if case == "manual":
            reference.write_bytes(b"private change")
        else:
            reference.rename(user / "original")
            reference.write_bytes(saved)
        with pytest.raises(GovernanceError):
            run(second, "rollback")
        assert read(home) == before and files.digest(skill / "SKILL.md") == changed["SKILL.md"]
        if case == "manual":
            assert reference.read_bytes() == b"private change"
            reference.write_bytes(saved)
        else:
            (user / "original").replace(reference)
    if case == "interrupted":
        with monkeypatch.context() as interrupt:
            publish = setup.write

            def fail_receipt(path, data):
                if path.name == "standalone.json":
                    raise PermissionError("after skills")
                return publish(path, data)

            interrupt.setattr(setup, "write", fail_receipt)
            with pytest.raises(PermissionError):
                run(second, "rollback")
        assert read(home) == before and (home / "state/installing.json").is_file()
    run(second, "rollback")
    assert read(home)["active"] == before["previous"]
    assert files.inventory(skill) == original
    assert (home / "bin/aag.exe").read_bytes() == b"0.2.0"
    assert not setup.hosts.plan(home, user, hosts)["changes"]
    restored = read(home)
    run(first)
    assert read(home) == restored and files.inventory(skill) == original


def test_incompatible_contract_and_changed_preview(home):
    with pytest.raises(GovernanceError):
        activate(home, payload(home.parent / "foreign", contract="future"))
    first = payload(home.parent / "first")
    activate(home, first)
    args = home, *first, [], "repair", None
    preview = setup.plan(*args)
    with (home / "config/config.toml").open("ab") as config:
        config.write(b"# changed")
    with pytest.raises(GovernanceError, match="resumo"):
        setup.apply(*args, canonical_digest(preview))
    assert len(read(home)["versions"]) == 1


def test_interrupted_after_launcher_write(home, monkeypatch):
    first = payload(home.parent / "first")
    activate(home, first)
    second = payload(home.parent / "second", "0.2.1")
    saved = read(home)
    with monkeypatch.context() as patch:
        def interrupt(path, data):
            if path.name == "standalone.json":
                raise SystemExit
            files.write(path, data)
        patch.setattr(setup, "write", interrupt)
        with pytest.raises(SystemExit):
            activate(home, second)
    assert read(home) == saved
    with pytest.raises(GovernanceError, match="interrompida"):
        activate(home, second)
    assert (home / "bin/aag.exe").read_bytes() == b"0.2.0"
    activate(home, second)
    assert read(home)["previous"] == saved["active"]
