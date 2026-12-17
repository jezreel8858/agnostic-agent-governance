"""Real local Git, including linked metadata, stale observations and interrupted adoption."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from test_service import approve, request

from aag.adapters import worktrees
from aag.adapters.execution import local
from aag.application.project import initialize
from aag.application.service import GovernanceService, parallel_runtime
from aag.domain.errors import GovernanceError

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="Git integration disabled")


def git(root, *args):
    result = subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=AAG", "-c", "user.email=aag@example.invalid",
         *args], check=True, capture_output=True, timeout=30,
        env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"},
    )
    return result.stdout.decode("utf-8").strip()


@pytest.fixture
def root(tmp_path):
    return git_repository(tmp_path)


def git_repository(tmp_path):
    project = tmp_path.resolve() / "Raíz principal"
    project.mkdir()
    git(project, "init", "-b", "develop")
    (project / "app").mkdir()
    (project / "app" / "Main.java").write_bytes(b"original")
    git(project, "add", ".")
    git(project, "commit", "-m", "base")
    git(project, "update-ref", "refs/remotes/origin/develop", "HEAD")
    return project


def linked(source, target, branch="feat/child"):
    return worktrees.create_worktree(
        source, target, branch, authorized=True, base=worktrees.base_commit(source),
    )


@pytest.mark.parametrize("packed", [False, True])
def test_base_uses_only_exact_remote_commit_among_ambiguous_names(root, packed):
    name = "refs/remotes/origin/develop"
    expected = git(root, "show-ref", "--verify", "--hash", name)
    git(root, "commit", "--allow-empty", "-m", "other commit")
    git(root, "branch", name)
    git(root, "tag", name)
    if packed:
        git(root, "pack-refs", "--all")
    source = worktrees.inspect_checkout(root)
    assert expected != source["head"]
    assert worktrees.base_commit(source) == expected
    assert linked(source, root.parent / "target")["head"] == expected


def test_disappearing_exact_base_is_not_replaced_by_same_oid_branch(root):
    source = worktrees.inspect_checkout(root)
    name = "refs/remotes/origin/develop"
    base = worktrees.base_commit(source)
    git(root, "branch", name)
    git(root, "update-ref", "-d", name)
    target = root.parent / "target"
    refs = git(root, "show-ref")
    with pytest.raises(GovernanceError) as rejected:
        worktrees.create_worktree(source, target, "topic", authorized=True, base=base)
    assert rejected.value.code == "missing_develop"
    assert git(root, "show-ref") == refs and not target.exists()


def test_disjoint_content_same_repository_and_recovery(root, monkeypatch):
    path = Path("app/Main.java")
    source = worktrees.inspect_checkout(root / "app")
    assert source["root"] == str(root) and not source["dirty"] and not source["linked"]
    (root / path).write_bytes(b"preserve local edits")
    (root / ".env").write_bytes(b"local only")
    hook = root / ".git/hooks/post-checkout"
    hook.write_bytes(b"#!/bin/sh\necho forbidden > hook-invoked\n")
    hook.chmod(0o755)
    monkeypatch.setenv("GIT_DIR", str(root.parent / "alien"))
    first = root.parent / "work Á"
    second = root.parent / "work B"
    bug = linked(source, first, "bug/123")
    feature = linked(source, second, "feat/456")
    assert bug["repository_id"] == feature["repository_id"] == source["repository_id"]
    assert len({tree["workspace_id"] for tree in [source, bug, feature]}) == 3
    assert worktrees.adopt_worktree(source, first) == bug  # resume after lost registration
    assert (first / ".git").is_file() and not (first / "hook-invoked").exists()
    assert not (first / ".env").exists()
    assert (first / path).read_bytes() == b"original"
    (first / path).write_bytes(b"fix")
    (second / path).write_bytes(b"feature")
    (second / "teste novo.txt").write_bytes(b"new")
    assert (root / path).read_bytes() == b"preserve local edits"
    assert (first / path).read_bytes() == b"fix"
    assert (second / path).read_bytes() == b"feature"
    assert worktrees.changed_files(bug, source["head"]) == ["app/Main.java"]
    assert worktrees.changed_files(feature, source["head"]) == ["app/Main.java", "teste novo.txt"]
    with pytest.raises(GovernanceError, match="local changes"):
        worktrees.adopt_worktree(source, second)
    assert worktrees.adopt_worktree(source, second, allow_dirty=True)["dirty"]


def test_branch_sha_and_physical_replacement_are_distinct(root):
    before = worktrees.inspect_checkout(root)
    git(root, "switch", "-c", "other")
    assert worktrees.inspect_checkout(root)["head"] == before["head"]
    with pytest.raises(GovernanceError, match="branch"):
        worktrees.validate_checkout(before, allow_head_change=True)
    newer = worktrees.inspect_checkout(root)
    git(root, "commit", "--allow-empty", "-m", "next")
    with pytest.raises(GovernanceError, match="HEAD changed"):
        worktrees.validate_checkout(newer)
    current = worktrees.validate_checkout(newer, allow_head_change=True)
    assert current["head"] != newer["head"]
    assert worktrees.merge_base(current, before["head"]) == before["head"]
    target = root.parent / "linked"
    snapshot = linked(current, target)
    assert snapshot["head"] == before["head"]  # base is origin/develop, not current branch
    target.rename(root.parent / "previous")
    target.mkdir()
    shutil.copyfile(root.parent / "previous/.git", target / ".git")
    with pytest.raises(GovernanceError, match="workspace_id"):
        worktrees.validate_checkout(snapshot)


def test_wrong_link_clones_and_guard_before_external_metadata(root):
    source = worktrees.inspect_checkout(root)
    external = root.parent / "external"
    git(root, "clone", "--no-local", str(root), str(external))
    clone = worktrees.inspect_checkout(external)
    assert source["head"] == clone["head"] and source["repository_id"] != clone["repository_id"]
    other = root.parent / "other"
    git(external, "worktree", "add", "-b", "other", str(other))
    with pytest.raises(GovernanceError, match="distinct linked"):
        worktrees.adopt_worktree(source, other)
    seen = []

    def guard(path):
        seen.append(path)
        if not path.is_relative_to(other):
            raise GovernanceError("outside", "External metadata denied")

    with pytest.raises(GovernanceError, match="External metadata"):
        worktrees.inspect_checkout(other, include_dirty=False, guard=guard)
    assert seen[0] == other / ".git" and seen[1].is_relative_to(external)
    misplaced = root.parent / "wrong"
    misplaced.mkdir()
    shutil.copyfile(other / ".git", misplaced / ".git")
    with pytest.raises(GovernanceError, match="links do not match"):
        worktrees.inspect_checkout(misplaced)
    git(root / "app", "init")
    with pytest.raises(GovernanceError, match="Nested Git"):
        worktrees.inspect_checkout(root / "app")


def test_no_force_fallback_remote_or_recycling(root):
    source = worktrees.inspect_checkout(root)
    target = root.parent / "target"
    with pytest.raises(GovernanceError, match="authorization"):
        worktrees.create_worktree(source, target, "branch", authorized=False, base=source["head"])
    for branch in ("-B", "../escape", "feat//bug", "feat/bug.lock", "feat;x"):
        with pytest.raises(GovernanceError, match="branch"):
            linked(source, target, branch)
    with pytest.raises(GovernanceError, match="outside any checkout"):
        linked(source, root / "nested")
    git(root, "branch", "my-branch")
    with pytest.raises(GovernanceError):
        linked(source, target, "my-branch")
    assert git(root, "rev-parse", "my-branch") == source["head"]
    assert not target.exists()
    linked(source, target)
    with pytest.raises(GovernanceError, match="unused path"):
        linked(source, target, "another")
    target.rename(root.parent / "saved")
    with pytest.raises(GovernanceError, match="already knows"):
        linked(source, target, "another")
    git(root, "update-ref", "-d", "refs/remotes/origin/develop")
    with pytest.raises(GovernanceError, match="origin/develop"):
        worktrees.base_commit(source)
    assert not target.exists()


def test_changed_base_and_shared_branch_are_not_adopted(root):
    initial = worktrees.inspect_checkout(root)
    git(root, "commit", "--allow-empty", "-m", "new remote base")
    git(root, "update-ref", "refs/remotes/origin/develop", "HEAD")
    current = worktrees.inspect_checkout(root)
    target = root.parent / "target"
    with pytest.raises(GovernanceError, match="origin/develop"):
        worktrees.create_worktree(current, target, "topic", authorized=True, base=initial["head"])
    assert not target.exists()
    snapshot = linked(current, target, "topic")
    other = root.parent / "other"
    linked(current, other, "another")
    git(other, "symbolic-ref", "HEAD", "refs/heads/topic")
    with pytest.raises(GovernanceError, match="ownership"):
        worktrees.validate_checkout(snapshot)
    with pytest.raises(GovernanceError, match="ownership"):
        worktrees.adopt_worktree(current, other)


def test_discovery_without_status_and_unavailable_git(root, monkeypatch):
    git(root, "config", "filter.example.clean", "false")
    with pytest.raises(GovernanceError, match="filters"):
        worktrees.inspect_checkout(root)
    observation = worktrees.inspect_checkout(root, include_dirty=False)
    assert observation["dirty"] is None
    with pytest.raises(GovernanceError, match="filters"):
        linked(observation, root.parent / "new")
    monkeypatch.setattr(worktrees, "_LIMIT", 8)
    with pytest.raises(GovernanceError, match="Narrow"):
        worktrees.inspect_checkout(root)
    monkeypatch.setattr(shutil, "which", lambda _: None)
    with pytest.raises(GovernanceError) as absent:
        worktrees.inspect_checkout(root)
    assert absent.value.code == "git_unavailable"


def coordination(root):
    config = root.parent / "operator.toml"
    config.write_text(f"[parallel]\nworktree_dir = '{(root.parent / 'wt').as_posix()}'\n",
                      encoding="utf-8")

    def restart():
        return parallel_runtime("w", runtime_dir=root.parent / "runtime", config_file=config)

    service = restart()
    service.windows.setup(root)
    project = service.windows.sync()["projects"][0]["project_ref"]
    work = service.request({"schema_version": "1", "window": "w", "action": "create",
                            "request_id": "R", "reference": "BUG-123"})["work_id"]
    return restart, (work, project)


def test_interrupted_creation_recovers_once_and_revalidates(root, monkeypatch):
    restart, args = coordination(root)
    service = restart()
    with pytest.raises(GovernanceError, match="unused branch"):
        service.worktree("create", *args, branch="develop")
    observed = []
    create = worktrees.create_worktree

    def interrupt(*args, **kwargs):
        observed.append(create(*args, **kwargs))
        raise InterruptedError("lost after Git created the checkout")

    monkeypatch.setattr(worktrees, "create_worktree", interrupt)
    with pytest.raises(InterruptedError):
        service.worktree("create", *args, branch="fix/bug")
    saved = restart().worktree("create", *args, branch="fix/bug")
    assert saved == restart().worktree("create", *args, branch="fix/bug")
    assert len(observed) == 1 and saved["path"] == observed[0]["root"]
    target = Path(saved["path"])
    git(target, "commit", "--allow-empty", "-m", "progress")
    with pytest.raises(GovernanceError, match="HEAD changed"):
        service.worktree("create", *args, branch="fix/bug")
    ref = saved["worktree_ref"]
    updated = restart().worktree("revalidate", *args, worktree_ref=ref)
    assert updated["revision"] == 2 and updated["worktree_ref"] == ref
    assert saved["head"] != updated["head"] and saved["base"] == updated["base"]
    git(target, "switch", "-c", "unrelated")
    with pytest.raises(GovernanceError, match="branch"):
        restart().worktree("revalidate", *args, worktree_ref=ref)


def test_interrupted_adoption_keeps_original_physical_checkout(root, monkeypatch):
    restart, args = coordination(root)
    target = root.parent / "existing"
    git(root, "worktree", "add", "-b", "existing", str(target))
    service = restart()
    intent = service.index.intent

    def interrupt(*args):
        intent(*args)
        raise InterruptedError("lost before binding")

    monkeypatch.setattr(service.index, "intent", interrupt)
    with pytest.raises(InterruptedError):
        service.worktree("adopt", *args, path=target)
    previous = root.parent / "previous"
    target.rename(previous)
    target.mkdir()
    shutil.copyfile(previous / ".git", target / ".git")
    with pytest.raises(GovernanceError, match="workspace_id"):
        restart().worktree("adopt", *args, path=target, allow_dirty=True)
    assert not (target / ".aag").exists()
    target.rename(root.parent / "replacement")
    previous.rename(target)
    assert restart().worktree("adopt", *args, path=target)["branch"] == "existing"


def direct_target(root):
    target = root.parent / "existing"
    linked(worktrees.inspect_checkout(root), target)
    initialize(target, initialize(root)["project"]["project_id"])
    (target / "answer.txt").write_bytes(b"before")
    return target


def legacy_adoption(root, target, service, work_id, project_ref):
    source = worktrees.inspect_checkout(root)
    candidate = worktrees.adopt_worktree(source, target, allow_dirty=True)
    service.index.intent(service.windows.selected(), {
        "work_id": work_id, "project_ref": project_ref, "worktree_ref": "wt-" + "1" * 32,
        "repository": source["repository_id"], "path": str(target),
        "branch": candidate["branch"], "base": worktrees.base_commit(source), "candidate": candidate,
    })


@pytest.mark.parametrize("legacy", [False, "reconcile", "resolve"])
def test_rejected_adoption_does_not_strand_direct_reconciliation(root, monkeypatch, legacy):
    restart, args = coordination(root)
    target = direct_target(root)
    direct = GovernanceService(target, runtime_dir=root.parent / "runtime")
    run = approve(direct)
    another = approve(direct, request(request_id="second"))
    database = direct.store.evidence_scope()
    execute = local.execute
    writes = []

    def interrupt(*args):
        execute(*args)
        writes.append(args[0])
        raise OSError("lost after writing")

    monkeypatch.setattr(local, "execute", interrupt)
    assert direct.execute(run["run_id"])["status"] == "needs_reconciliation"
    if legacy:
        legacy_adoption(root, target, restart(), *args)
        with pytest.raises(GovernanceError) as unverified:
            direct.reconcile(run["run_id"])
        assert unverified.value.code == "work_context_required"
    with pytest.raises(GovernanceError) as busy:
        restart().worktree("adopt", *args, path=target, allow_dirty=True)
    assert busy.value.code == "needs_reconciliation"
    service = restart()
    status = service.request({"schema_version": "1", "window": "w", "action": "status", "work_id": args[0]})
    if legacy:
        pending, = status["targets"]
        assert pending["reason"] == "registration_pending" and "context" not in pending
        if legacy == "reconcile":
            path = direct.store.database
            original = path.rename(path.with_suffix(".original"))
            shutil.copyfile(original, path)
            with pytest.raises(GovernanceError) as changed:
                direct.reconcile(run["run_id"])
            assert changed.value.code == "project_binding_changed"
            with pytest.raises(GovernanceError) as changed:
                restart().worktree("adopt", *args, path=target, allow_dirty=True)
            assert changed.value.code == "database_changed"
            path.rename(path.with_suffix(".copy"))
            original.rename(path)
    else:
        assert status["targets"] == []
    reopened = GovernanceService(target, runtime_dir=root.parent / "runtime")
    if legacy == "resolve":
        done = reopened.resolve(run["run_id"], run["request_digest"], "succeeded", "Verified bytes")
    else:
        done = reopened.reconcile(run["run_id"])
    assert done["status"] == "succeeded" and done["authorization"] == run["authorization"]
    assert reopened.store.evidence_scope() == database
    if legacy:
        for action in (lambda: reopened.execute(another["run_id"]),
                       lambda: reopened.prepare(request(request_id="third"))):
            with pytest.raises(GovernanceError) as blocked:
                action()
            assert blocked.value.code == "work_context_required"
    assert restart().worktree("adopt", *args, path=target, allow_dirty=True)["path"] == str(target)
    with pytest.raises(GovernanceError) as managed:
        reopened.reconcile(run["run_id"])
    assert managed.value.code == "work_context_required"
    assert reopened.status(another["run_id"])["status"] == "ready"
    assert writes == [target] and (target / "answer.txt").read_bytes() == b"after"


def test_legacy_adoption_never_creates_a_replacement_database(root):
    restart, args = coordination(root)
    target = direct_target(root)
    direct = GovernanceService(target, runtime_dir=root.parent / "runtime")
    legacy_adoption(root, target, restart(), *args)
    path = direct.store.database
    original = path.rename(path.with_suffix(".original"))
    with pytest.raises(GovernanceError) as missing:
        restart().worktree("adopt", *args, path=target, allow_dirty=True)
    assert missing.value.code == "database_changed"
    assert not path.exists() and original.is_file()
