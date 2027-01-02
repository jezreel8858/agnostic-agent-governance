"""Explicit, read-only diagnostics and byte evidence on disposable checkouts."""

import shutil
import stat
from concurrent.futures import CancelledError
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from test_parallel_scenario import binding, create, participant, request, reserved, setup
from test_parallel_worktrees import git
from test_service import request as operation

from aag.adapters.evidence.filesystem import MAX_FILE_BYTES, file_present, sha256
from aag.application.service import cancellable_read
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="Git unavailable")
BASE = "refs/remotes/origin/develop"


@pytest.mark.parametrize(("alternative", "reason"), [
    ("local-only", "missing_develop"),
    ("branch", "missing_develop"),
    ("tag", "missing_develop"),
    ("descendant", "missing_develop"),
    ("tree", "invalid_git_revision"),
    ("annotated-tag", "invalid_git_revision"),
])
def test_invalid_creation_base_leaves_no_intent(tmp_path, alternative, reason):
    runtime, refs, _ = setup(tmp_path)
    origin = tmp_path / "A"
    git(origin, "update-ref", "-d", BASE)
    if alternative == "branch":
        git(origin, "branch", BASE)
    elif alternative == "tag":
        git(origin, "tag", BASE)
    elif alternative == "descendant":
        git(origin, "update-ref", BASE + "/extra", "HEAD")
    elif alternative == "tree":
        git(origin, "update-ref", BASE, "HEAD^{tree}")
    elif alternative == "annotated-tag":
        git(origin, "tag", "-a", "candidate", "-m", "not a direct commit")
        git(origin, "update-ref", BASE, "refs/tags/candidate")

    ref = refs["A"]
    work = runtime.request(request("create", request_id="bug"))["work_id"]
    branches = git(origin, "show-ref")
    trees = git(origin, "worktree", "list", "--porcelain")
    before = runtime.index.database.read_bytes()
    ready = runtime.request(request("readiness", project_ref=ref))
    status = runtime.request(request("status", work_id=work, project_ref=ref))
    for info in (ready, status["readiness"]):
        assert info["git_base"] == "not_verified" and "base" not in info
        assert info["reason"] == reason
        assert info["next"] == ("operator_refresh" if reason == "missing_develop" else "inspect")
    with pytest.raises(GovernanceError) as rejected:
        runtime.worktree("create", work, ref, branch="fix/blocked")
    assert rejected.value.code == reason
    assert runtime.request(request("list"))["items"][0]["work_id"] == work
    assert not runtime.request(request("status", work_id=work))["targets"]
    assert not runtime.request(request("sessions", work_id=work))["writers"]
    assert runtime.index.database.read_bytes() == before
    assert git(origin, "show-ref") == branches and git(origin, "worktree", "list", "--porcelain") == trees
    assert not (tmp_path / "wt").exists()


def test_local_develop_alone_is_not_creation_readiness(tmp_path, monkeypatch):
    runtime, refs, _ = setup(tmp_path, multi=True)
    origin = tmp_path / "A"
    git(origin, "update-ref", "-d", BASE)
    selection = request("readiness", project_ref=refs["A"])
    before = runtime.windows.selected()
    branches = git(origin, "show-ref")
    database = runtime.index.database
    initial = database.read_bytes()
    calls = []
    real = runtime.git._git

    def track(path, *args, **kwargs):
        calls.append((path, args))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(runtime.git, "_git", track)
    report = runtime.request(selection)
    assert report["worktree_dir"] == "configured" and report["write_access"] == "estimated"
    assert report["git_available"] and report["repository"] == "verified"
    assert report["git_base"] == "not_verified" and report["reason"] == "missing_develop"
    assert BASE in report["hint"] and report["next"] == "operator_refresh"
    assert "context" not in report and "work_id" not in report
    assert [(p, args[0]) for p, args in calls] == [(origin, "rev-parse"), (origin, "for-each-ref")]
    assert calls[-1][1][-1] == BASE
    assert runtime.windows.selected() == before
    assert not runtime.request(request("list"))["items"]
    assert len(runtime.windows.inventory(before)["projects"]) == 3
    assert database.read_bytes() == initial
    assert not (tmp_path / "wt").exists() and git(origin, "show-ref") == branches
    work = runtime.request(request("create", request_id="bug"))
    status = request("status", work_id=work["work_id"], project_ref=refs["A"])
    assert runtime.request(status)["readiness"]["reason"] == "missing_develop"
    git(origin, "update-ref", BASE, "HEAD")
    ready = runtime.request(status)
    assert ready["targets"] == [] and "context" not in ready
    info = ready["readiness"]
    assert info["git_base"] == "verified" and info["remote_freshness"] == "not_verified"
    assert info["base"] == git(origin, "rev-parse", "HEAD")
    assert info["next"] == "operator_prepare" and info["project_ref"] == refs["A"]
    assert info["proposal_approval"] == "not_verified"
    assert not (tmp_path / "wt").exists()
    for bad in (dict(selection, work_id=work["work_id"]), dict(selection, action="status")):
        with pytest.raises(GovernanceError):
            validate("work_request", bad)


def test_resume_matches_visible_bindings_only_even_when_creation_is_ready(tmp_path):
    runtime, refs, _ = setup(tmp_path, multi=True)
    a, = create(runtime, "BUG-123", refs["A"])
    b, = create(runtime, "BUG-789", refs["B"])
    linked = runtime.request(request("create", request_id="linked", reference="FEAT-456"))["work_id"]
    runtime.request(request("link", project_ref=refs["A"], work_id=linked, resources=["visible"]))
    empty = runtime.request(request("create", request_id="empty"))["work_id"]

    def read(work_id, alias="A"):
        return runtime.request(request("status", work_id=work_id, project_ref=refs[alias]))

    assert read(b["work_id"], "B")["project_match"] == "confirmed"
    assert read(linked, "B")["project_match"] == "unconfirmed"
    runtime.windows.bind_scope()  # Only A is registered on the bound server.
    assert len(runtime.request(request("list"))["items"]) == 4
    assert read(a["work_id"])["project_match"] == "confirmed"
    assert read(linked)["project_match"] == "confirmed"
    remote = read(b["work_id"])
    blank = read(empty)
    for view in (remote, blank):
        assert view["project_match"] == "unconfirmed"
        assert view["targets"] == view["links"] == []
        assert "Exclude from project choices" in view["resume_hint"]
        assert view["readiness"]["next"] == "operator_prepare"
        assert "Never suggest creation on resume" in view["readiness"]["hint"]
        assert refs["B"] not in str(view) and b["worktree_ref"] not in str(view)
    assert remote["readiness"] == blank["readiness"]
    assert "project_match" not in runtime.request(request("status", work_id=b["work_id"]))


def test_direct_link_requires_verified_project_but_not_git(tmp_path, monkeypatch):
    from aag.application.project import initialize

    def plain(path):
        path.mkdir()
        initialize(path)

    monkeypatch.setattr("test_parallel_scenario.repository", plain)
    runtime, refs, _ = setup(tmp_path)
    runtime.windows.bind_scope()
    key = runtime.request(request("create", request_id="linked"))["work_id"]
    link = runtime.request(request("link", work_id=key, project_ref=refs["A"], resources=["note"]))
    status = request("status", work_id=key, project_ref=refs["A"])
    view = runtime.request(status)
    assert view["readiness"]["reason"] == "not_git_checkout"
    assert view["project_match"] == "confirmed" and view["links"] == [link]

    def redirected(*args):
        raise GovernanceError("project_redirected", "Restore the project")

    monkeypatch.setattr(runtime.windows, "project", redirected)
    blocked = runtime.request(status)
    assert blocked["readiness"]["reason"] == "project_redirected"
    assert blocked["project_match"] == "unconfirmed" and blocked["links"] == []


def test_tracking_ref_moves_before_intent(tmp_path, monkeypatch):
    runtime, refs, _ = setup(tmp_path)
    origin = tmp_path / "A"
    git(origin, "commit", "--allow-empty", "-m", "next commit")
    work = runtime.request(request("create", request_id="bug"))["work_id"]
    status = request("status", work_id=work, project_ref=refs["A"])
    initial = runtime.request(status)["readiness"]
    assert initial["next"] == "operator_prepare"
    resolve = runtime.git.base_commit

    def advance(source):
        monkeypatch.setattr(runtime.git, "base_commit", resolve)
        base = resolve(source)
        assert base == initial["base"]
        git(origin, "update-ref", BASE, "HEAD")
        return base

    monkeypatch.setattr(runtime.git, "base_commit", advance)
    with pytest.raises(GovernanceError) as rejected:
        runtime.worktree("create", work, refs["A"], branch="fix/blocked")
    assert rejected.value.code == "base_changed"
    fresh = runtime.request(status)
    assert fresh["readiness"]["base"] != initial["base"] and not fresh["targets"]
    assert not git(origin, "branch", "--list", "fix/blocked") and not (tmp_path / "wt").exists()
    assert not runtime.index.detail(runtime.windows.selected(), work)["trees"]


def test_git_failure_checking_the_ref_is_not_missing_develop(tmp_path, monkeypatch):
    runtime, refs, _ = setup(tmp_path)
    run = runtime.git.run_git

    def fail_lookup(command, *args, **kwargs):
        if command[-1] == BASE:
            return 128, b""
        return run(command, *args, **kwargs)

    monkeypatch.setattr(runtime.git, "run_git", fail_lookup)
    info = runtime.request(request("readiness", project_ref=refs["A"]))
    assert info["reason"] == "git_failed" and info["next"] == "inspect"
    assert info["git_base"] == "not_verified" and "base" not in info


def test_focal_status_does_not_follow_other_links_or_move_existing_base(tmp_path, monkeypatch):
    runtime, refs, _ = setup(tmp_path, multi=True)
    a, b = create(runtime, "BUG", refs["A"], refs["B"])
    runtime.request(request("link", **binding(b), resources=["private"]))
    runtime.windows.bind_scope()
    actor = runtime.request(participant(a, "implement"))["session_ref"]
    claim = runtime.request(request("claim", **binding(a), session_ref=actor, generation=0))
    status = request("status", work_id=a["work_id"], session_ref=actor, project_ref=refs["A"])
    git(tmp_path / "A", "update-ref", "-d", BASE)
    original = runtime.git._git

    def scoped(root, *args, **kwargs):
        assert root in (tmp_path / "A", Path(a["path"]))
        return original(root, *args, **kwargs)

    monkeypatch.setattr(runtime.git, "_git", scoped)
    report = runtime.request(status)
    target, = report["targets"]
    assert not report["links"] and target["context"] == claim["context"]
    assert report["readiness"]["reason"] == "missing_develop"
    assert report["readiness"]["next"] == target["next"] == "continue"
    git(Path(a["path"]), "switch", "-c", "same-sha")
    changed, = runtime.request(status)["targets"]
    assert "context" not in changed and changed["reason"] == "checkout_branch_changed"


def test_metadata_only_reads_original_bytes_in_selected_tree(tmp_path, monkeypatch):
    runtime, _, receipt = reserved(tmp_path)
    root = Path(receipt["path"])
    content = b"\xff\r\n" + b"a" * 18000
    (root / "answer.txt").write_bytes(content)
    service = runtime.route(receipt["context"])
    payload = dict(operation("read"), parameters={"metadata_only": True})
    read = service.prepare(payload)
    result = service.execute(read["run_id"])["result"]
    assert result["evidence"] == [{"path": "answer.txt", "sha256": sha256(content), "bytes": len(content)}]
    assert (tmp_path / "A/answer.txt").read_bytes() == b"before"
    for params in ({"metadata_only": 1}, {"metadata_only": "true"}, {"metadata_only": True, "x": 1}):
        with pytest.raises(GovernanceError):
            service.prepare(dict(payload, request_id="invalid", parameters=params))
    for path, code in (("../answer.txt", "invalid_target_path"), (str(tmp_path / "A/answer.txt"), "invalid_target_path"),
                       ("missing", "target_missing"), (".git", "operation_denied"),
                       (".aag/project.yaml", "operation_denied")):
        with pytest.raises(GovernanceError) as error:
            service.prepare(dict(payload, request_id="outside", targets=[path]))
        assert error.value.code == code
    (root / "large").write_bytes(b"x" * (MAX_FILE_BYTES + 1))
    large = service.prepare(dict(payload, request_id="large", targets=["large"]))
    failed = service.execute(large["run_id"])
    assert failed["status"] == "failed" and failed["result"]["error"]["code"] == "target_too_large"
    assert "evidence" not in failed["result"]
    lstat = Path.lstat

    def reparse(path):
        if path == root / "answer.txt":
            return SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        return lstat(path)

    monkeypatch.setattr(Path, "lstat", reparse)
    with pytest.raises(GovernanceError) as rejected:
        service.prepare(dict(payload, request_id="reparse"))
    assert rejected.value.code == "target_link_rejected"


def test_stat_error_is_never_an_absent_preimage(tmp_path, monkeypatch):
    path = tmp_path / "absent"
    assert not file_present(path)

    def denied(self):
        raise PermissionError

    with monkeypatch.context() as patch:
        patch.setattr(Path, "lstat", denied)
        with pytest.raises(GovernanceError) as error:
            file_present(path)
    assert error.value.code == "target_unavailable"


def test_diagnostic_checks_lease_again_after_git_and_observes_cancellation(tmp_path, monkeypatch):
    runtime, _, receipt = reserved(tmp_path)
    ctx = receipt["context"]
    actor = runtime.request(participant(ctx, "substitute"))["session_ref"]
    status = request("status", **{k: ctx[k] for k in ("project_ref", "work_id", "session_ref")})
    original = runtime.git.validate_checkout

    def transfer(*args, **kwargs):
        monkeypatch.setattr(runtime.git, "validate_checkout", original)
        result = original(*args, **kwargs)
        runtime.request(request("transfer", **binding(ctx), generation=ctx["generation"],
                                session_ref=ctx["session_ref"], to_session=actor))
        return result

    monkeypatch.setattr(runtime.git, "validate_checkout", transfer)
    changed, = runtime.request(status)["targets"]
    assert changed["reason"] == "reservation_stale" and "context" not in changed
    current, = runtime.request(status)["targets"]
    assert current["generation"] == 2 and current["next"] == "read_only"
    stop = Event()
    lookup = runtime.git.base_commit

    def cancel(project):
        stop.set()
        return lookup(project)

    monkeypatch.setattr(runtime.git, "base_commit", cancel)
    with pytest.raises(CancelledError):
        cancellable_read(stop, runtime.request, request("readiness", project_ref=ctx["project_ref"]))


def test_unavailable_git_and_nonmember_are_distinct(tmp_path, monkeypatch):
    runtime, refs, _ = setup(tmp_path, multi=True)
    runtime.windows.bind_scope()
    with pytest.raises(GovernanceError) as error:
        runtime.request(request("readiness", project_ref=refs["B"]))
    assert error.value.code == "project_not_in_window"
    monkeypatch.setattr(shutil, "which", lambda name: None)
    report = runtime.request(request("readiness", project_ref=refs["A"]))
    assert report["admitted"] and not report["git_available"] and report["reason"] == "git_unavailable"
    assert report["repository"] == report["git_base"] == "not_verified"
    assert not runtime.request(request("list"))["items"]


def test_focal_status_rejects_physical_replacements_and_keeps_valid_tree_on_base_advance(tmp_path):
    runtime, _, receipt = reserved(tmp_path)
    ctx = receipt["context"]
    status = request("status", **{k: ctx[k] for k in ("project_ref", "work_id", "session_ref")})
    origin = tmp_path / "A"
    git(origin, "commit", "--allow-empty", "-m", "new upstream")
    git(origin, "update-ref", BASE, "HEAD")
    observed = runtime.request(status)
    assert observed["readiness"]["base"] != receipt["base"]
    assert observed["targets"][0]["context"] == ctx
    database = runtime.route(ctx).store.database
    copy = database.with_suffix(".copy")
    shutil.copy2(database, copy)
    original = database.rename(database.with_suffix(".original"))
    copy.rename(database)
    changed, = runtime.request(status)["targets"]
    assert changed["reason"] == "database_changed" and "context" not in changed
    with pytest.raises(GovernanceError) as rejected:
        runtime.route(ctx)
    assert rejected.value.code == "database_changed"
    original.replace(database)
    root = Path(receipt["path"])
    prior = root.rename(tmp_path / "preserved")
    root.mkdir()
    shutil.copy2(prior / ".git", root / ".git")
    changed, = runtime.request(status)["targets"]
    assert changed["reason"] == "project_binding_changed" and "context" not in changed
    assert (prior / "answer.txt").read_bytes() == b"before"
