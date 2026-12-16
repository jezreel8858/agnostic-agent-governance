"""Compare live host evidence against physical window bindings, without publication."""

import asyncio
import os
from pathlib import Path

import pytest
from test_workspace_discovery import inventory, repository

from aag.application.service import parallel_runtime
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError


@pytest.fixture
def opened(tmp_path):
    a, d = (repository(tmp_path / name) for name in ("A", "D"))
    for name in ("B", "C"):
        (a / name).mkdir()
    config = tmp_path / "operator.toml"
    config.write_text(f"runtime_dir='runtime'\n[parallel]\nallowed=['{tmp_path.as_posix()}']\n"
                      "[parallel.jetbrains]\nurl='http://127.0.0.1:7777/mcp'\n", encoding="utf8")
    window = parallel_runtime("editor", config_file=config, workspace=a).windows
    window.setup(a)
    file = inventory(tmp_path / "editor.code-workspace", a, a / "B", d)
    options = {"inventory": file, "source": "code-workspace"}
    preview = window.sync(**options, dry_run=True)
    assert window.sync(**options, admit=preview["admission_digest"])["complete"]
    window.bind_scope()
    return window, file, a, d


def observe(window, **options):
    current = window.selected()
    return window.observe(current, window.capture(current), **options)["observation"]


def test_only_saved_changes_are_reported_and_modules_never_get_contexts(opened, tmp_path):
    window, file, a, d = opened
    before = window.selected()
    active = a / "C" / "integração local.txt"
    active.write_text("private", encoding="utf8")
    file.write_text('{"folders":[/* IDE */{"path":"D"},{"path":"A/B"},'
                    '{"path":"A/C"},{"path":"A"},],}', encoding="utf8")
    result = window.observe(before, window.capture(before), target=str(active), modules=True)
    summary = result["observation"]
    assert {p["alias"] for p in result["projects"]} == {"A", "D"}
    assert summary["target"] == {"status": "resolved", "alias": "A"}
    assert summary["modules"] == {"A": ["B", "C"], "D": []}
    assert summary["changes"] == [{"status": "module_added", "alias": "A", "count": 1}]
    assert str(tmp_path) not in str(result) and "private" not in str(result)
    assert window.selected() == before
    assert not any((a / name / ".aag").exists() for name in ("B", "C"))
    assert "modules" not in observe(window)
    preview = window.sync(dry_run=True)
    assert window.sync(confirm=preview["selection_digest"])["generation"] == before["generation"]
    assert not observe(window)["changed"]
    inventory(file, d, a, a / "C")
    assert observe(window)["changes"] == [{"status": "module_removed", "alias": "A", "count": 1}]
    assert window.sync()["generation"] == before["generation"]
    inventory(file, a / "C", d, a)
    assert window.sync()["generation"] == before["generation"]
    assert window.selected()["projects"] == before["projects"]


def test_colliding_candidates_have_no_authority_and_do_not_read_content(opened, tmp_path, monkeypatch):
    window, file, a, d = opened
    e = repository(tmp_path / "nova área" / "E")
    other = repository(tmp_path / "other" / "E")
    inventory(file, d, e, other, a, a / "B")
    (e / ".aag").mkdir()
    secret = e / ".aag/project.yaml"
    secret.write_text("DO-NOT-READ", encoding="utf8")
    original = Path.open

    def check(path, *args, **kwargs):
        assert path != secret
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", check)
    before = window.selected()
    changes = observe(window)["changes"]
    assert {row["status"] for row in changes} == {"new_candidate"}
    assert len({row["alias"] for row in changes}) == 2
    assert all(set(row) == {"alias", "status"} for row in changes)
    assert window.selected() == before and not (other / ".aag").exists()
    inventory(file, other, e, a, d, a / "B")
    assert observe(window)["changes"] == changes
    for field in ("project_ref", "work_context", "context"):
        data = observe(window)
        data["changes"][0][field] = "forged"
        with pytest.raises(GovernanceError, match="Invalid workspace_observation"):
            validate("workspace_observation", data)


def test_reviewed_removal_and_reappearance_preserve_exact_previous_binding(opened, tmp_path):
    window, file, a, d = opened
    before = window.selected()
    original = next(row for row in before["projects"].values() if row["alias"] == "D")
    inventory(file, a, a / "B")
    summary = observe(window)
    assert summary["coverage"] == "complete" and summary["operator_required"]
    assert summary["changes"] == [{"alias": "D", "status": "not_observed"}]
    assert window.project(before, original["project_ref"]) == original
    preview = window.sync(dry_run=True)
    assert preview["removals"] == ["D"] and preview["selection_digest"]
    inventory(file, a, a / "B", d)
    with pytest.raises(GovernanceError) as failure:
        window.sync(confirm=preview["selection_digest"])
    assert failure.value.code == "workspace_admission_changed" and window.selected() == before
    inventory(file, a, a / "B")
    window.sync(confirm=window.sync(dry_run=True)["selection_digest"])
    inventory(file, a, d, a / "B")
    assert observe(window, target=str(d))["target"]["status"] == "outside_policy"
    assert observe(window)["changes"] == [{"alias": "D", "status": "previously_admitted"}]
    assert original["project_ref"] not in window.selected()["projects"]
    window.sync(confirm=window.sync(dry_run=True)["selection_digest"])
    assert window.selected()["projects"] == before["projects"]


@pytest.mark.parametrize("operation", ["roots", "refresh", "sync"])
def test_history_is_not_authority_to_restore_a_retired_project(opened, operation):
    window, file, a, d = opened
    before = window.selected()
    inventory(file, a, a / "B")
    window.sync(confirm=window.sync(dry_run=True)["selection_digest"])
    retired = window.selected()
    assert retired["generation"] == 3 and retired["admitted"] == before["admitted"]
    if operation == "roots":
        result = window.refresh(folders=[a, d])
    else:
        inventory(file, a, a / "B", d)
        result = window.refresh() if operation == "refresh" else window.sync()
    assert window.selected() == retired
    assert result["generation"] == 3 and not result["complete"]
    if operation != "sync":
        assert result["candidates"] == [{"alias": "D", "path": str(d), "status": "previously_admitted"}]
        assert "--confirm" in result["operator_action"]
    inventory(file, a, a / "B", d)
    review = window.sync(dry_run=True)
    assert review["selection_digest"] and not review["admission_digest"]
    assert review["projects"][1]["status"] == "previously_admitted"
    window.sync(confirm=review["selection_digest"])
    assert window.selected()["projects"] == before["projects"]
    with pytest.raises(GovernanceError, match="Review a fresh"):
        window.sync(confirm=review["selection_digest"])


def test_concurrent_confirmation_cannot_overwrite_newer_modules_or_restore_history(opened, monkeypatch):
    window, file, a, d = opened
    inventory(file, a)
    window.sync(confirm=window.sync(dry_run=True)["selection_digest"])
    inventory(file, a, d)
    reviewed = window.sync(dry_run=True)["selection_digest"]
    publish = window.index.publish

    def concurrent(*args, **kwargs):
        monkeypatch.setattr(window.index, "publish", publish)
        inventory(file, a, a / "C")
        assert window.sync()["generation"] == 3
        inventory(file, a, d)
        return publish(*args, **kwargs)

    monkeypatch.setattr(window.index, "publish", concurrent)
    with pytest.raises(GovernanceError) as failure:
        window.sync(confirm=reviewed)
    assert failure.value.code == "inventory_conflict"
    with pytest.raises(GovernanceError) as failure:
        window.sync(confirm=reviewed)
    assert failure.value.code == "workspace_admission_changed"
    current = window.selected()
    assert current["generation"] == 3 and len(current["projects"]) == 1
    assert list(current["modules"].values()) == [["C"]]


def test_retired_checkout_cannot_be_replaced_or_bypass_new_admission(opened, tmp_path):
    window, file, a, d = opened
    original = window.selected()
    inventory(file, a)
    window.sync(confirm=window.sync(dry_run=True)["selection_digest"])
    retired = window.selected()
    inventory(file, a, d)
    reviewed = window.sync(dry_run=True)["selection_digest"]
    (d / ".git").rename(d / "saved")
    replacement = repository(tmp_path / "replacement") / ".git"
    replacement.rename(d / ".git")
    assert observe(window)["changes"] == [
        {"alias": "D", "status": "identity_changed", "reason": "checkout_changed"}]
    result = window.refresh(folders=[a, d])
    assert not result["candidates"] and result["pending"] == [{"folder": "D", "reason": "checkout_changed"}]
    with pytest.raises(GovernanceError) as failure:
        window.sync(confirm=reviewed)
    assert failure.value.code == "workspace_admission_changed" and window.selected() == retired
    (d / ".git").rename(replacement)
    (d / "saved").rename(d / ".git")
    e = repository(tmp_path / "E")
    inventory(file, a, d, e)
    assert [p["status"] for p in window.refresh()["candidates"]] == ["previously_admitted", "needs_admission"]
    assert not (e / ".aag").exists() and window.selected() == retired
    with pytest.raises(GovernanceError) as failure:
        window.sync(confirm=reviewed)
    assert failure.value.code == "workspace_admission_changed"
    review = window.sync(dry_run=True)
    assert review["admission_digest"] and not review["selection_digest"]
    assert window.sync(admit=review["admission_digest"])["complete"]
    active = window.selected()["projects"]
    assert len(active) == 3 and all(active[ref] == row for ref, row in original["projects"].items())


def test_no_implicit_target_or_fallback_for_ambiguous_or_unavailable_checkout(opened, tmp_path):
    window, file, a, d = opened
    assert "target" not in observe(window)
    assert observe(window, target="A")["target"]["status"] == "pending"
    assert observe(window, target=str(tmp_path / "private"))["target"]["status"] == "outside_policy"
    nested = repository(a / "nested")
    inventory(file, a, d, nested)
    summary = observe(window, target=str(nested))
    assert summary["target"]["status"] == "ambiguous" and "alias" not in summary["target"]
    assert "overlapping_projects" in summary["issues"]
    inventory(file, a, d, a / "B")
    before = window.selected()
    cached = window.capture(before)
    d.rename(tmp_path / "old")
    repository(d)
    result = window.observe(before, cached, cached=True, target=str(d))
    assert [p["alias"] for p in result["projects"]] == ["A"]
    assert result["suspended"] == [{"alias": "D", "reason": "project_redirected"}]
    assert result["observation"]["changes"][0]["status"] == "identity_changed"
    assert "alias" not in result["observation"]["target"] and not (d / ".aag").exists()


def test_partial_empty_malformed_and_disconnected_sources_preserve_the_snapshot(opened):
    window, file, a, d = opened
    before = window.selected()
    for value in ('{"folders":[]}', '{"folders":[{"path":"A"},{"uri":"file:bad"}]}', '{'):
        file.write_text(value, encoding="utf8")
        summary = observe(window)
        assert summary["coverage"] != "complete" and summary["issues"]
        assert not any(item["status"] == "module_removed" for item in summary["changes"])
        assert window.selected() == before
    file.unlink()
    assert not observe(window)["available"]
    assert window.selected() == before


def test_jetbrains_timeout_and_anchor_only_response_cannot_retire_other_projects(opened, monkeypatch):
    from aag.adapters.discovery import jetbrains

    window, _, a, d = opened

    async def query(*args):
        return [str(a)], []

    monkeypatch.setattr(jetbrains, "_request", query)
    result = window.sync(source="jetbrains")
    assert "anchor_coverage_partial" in result["issues"] and not result["complete"]
    before = window.selected()
    assert len(before["projects"]) == 2
    summary = observe(window)
    assert summary["coverage"] == "partial"
    assert summary["changes"] == [{"alias": "D", "status": "not_observed"}]

    async def timeout(*args):
        raise asyncio.TimeoutError("private endpoint")

    monkeypatch.setattr(jetbrains, "_request", timeout)
    summary = observe(window)
    assert not summary["available"] and not summary["changed"]
    assert summary["issues"] == ["jetbrains_unavailable"] and "private" not in str(summary)
    assert window.selected() == before


@pytest.mark.skipif(os.name != "nt", reason="Windows path spelling")
def test_windows_case_and_separators_reuse_the_canonical_checkout(opened):
    window, file, a, d = opened
    module = (a / "B").as_posix().swapcase()
    inventory(file, d, a, {"path": module})
    summary = observe(window, modules=True, target=module)
    assert not summary["changed"] and summary["modules"]["A"] == ["B"]
    assert summary["target"] == {"status": "resolved", "alias": "A"}
