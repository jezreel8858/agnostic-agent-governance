"""Catalog integration using only synthetic sources and disposable test approvals."""

import json
from contextlib import contextmanager
from pathlib import Path

import pytest

from aag.application import skill_imports
from aag.application.service import skill_library
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest
from aag.domain.skills import Resource

ID = "sample-guide"
ENTRY = b"---\nname: guide\ndescription: Example guide\n---\nSee [case](case.md).\n"
REVIEW = {
    "changes": "Use the namespaced name.",
    "dependencies": "One local Markdown example.",
    "risks": "Synthetic content for testing only.",
    "compatibility": "Text only.",
    "decisions": {},
}


class SyntheticSource:
    def __init__(self, *, origin="example", revision="1", example=b"Original case.\n"):
        self.identity = {"kind": "fixture", "origin": origin, "revision": revision, "path": "guide"}
        self.files = {"SKILL.md": ENTRY, "case.md": example, "LICENSE": b"Original notice.\n"}
        self.excluded = []

    def resolve(self):
        return self.identity.copy()

    def fetch(self, resolved):
        assert resolved == self.identity
        return [Resource(k, v, len(v)) for k, v in self.files.items()] + self.excluded


@contextmanager
def refused(code):
    with pytest.raises(GovernanceError) as caught:
        yield
    assert caught.value.code == code


@pytest.fixture
def library(tmp_path, monkeypatch):
    config = tmp_path / "operator.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("AAG_CONFIG_FILE", str(config))
    return skill_library(tmp_path / "runtime")


def curate(library, snapshot, review=REVIEW, replacement=None):
    return library.curate(ID, snapshot["digest"], review, "Test license", "Fixture", replacement)


def synthetic_approval(library, digest):
    return library.approve(ID, digest, reviewed=True, accept_risks=True)


def test_direct_snapshot_exact_approval_and_compact_catalog(library, tmp_path):
    source = SyntheticSource()
    original = library.acquire(ID, source)
    assert original["status"] == "quarantined"
    assert library.acquire(ID, source) == original
    with refused("skill_approval_denied"):
        synthetic_approval(library, original["digest"])
    with refused("skill_not_approved"), library.selection([ID + "@" + original["digest"]]):
        pytest.fail("Quarantine selected")

    source.files["case.md"] = b"Changed after acquisition"
    version = curate(library, original)
    digest = version["digest"]
    assert version["status"] == "reviewed"
    assert version == curate(library, original)
    view = library.inspect(ID, digest)
    assert view["manifest"]["method"] == "direct"
    assert canonical_digest(view["manifest"]) == digest
    assert view["manifest"]["snapshot_digest"] == original["digest"]
    assert view["curated"]["case.md"] == view["original"]["case.md"] == "Original case.\n"
    assert view["curated"]["LICENSE"] == "Original notice.\n"
    assert view["curated"]["ATTRIBUTION"] == "Fixture\n"
    assert "name: sample-guide\n" in view["curated"]["SKILL.md"]
    with refused("skill_not_approved"), library.selection([ID + "@" + digest]):
        pytest.fail("Unapproved selection")
    for reviewed, risks in [(False, True), (True, False)]:
        with refused("skill_approval_denied"):
            library.approve(ID, digest, reviewed=reviewed, accept_risks=risks)
    with refused("invalid_skill_digest"):
        synthetic_approval(library, digest[:-1])
    with refused("skill_not_found"):
        synthetic_approval(library, version["curated_digest"])
    assert "approval" not in library.inspect(ID, digest)["facts"]
    approved = synthetic_approval(library, digest)
    assert approved["status"] == "approved"
    assert approved == synthetic_approval(library, digest)
    reopened = skill_library(tmp_path / "runtime")
    assert reopened.inspect(ID, digest)["manifest"] == view["manifest"]
    with reopened.selection([ID + "@" + digest]) as chosen:
        assert chosen[ID] == (view["manifest"], view["curated"])
    page = reopened.list_versions(ID)
    assert page["total"] == 2 and approved in page["versions"]
    assert "Original case" not in json.dumps(page)
    assert reopened.list_versions(ID, offset=2)["versions"] == []
    assert reopened.list_versions("other-guide")["total"] == 0
    assert not list(tmp_path.rglob("*.sqlite*"))


def test_excluded_code_requires_adaptation_and_review_of_renamed_reference(library):
    source = SyntheticSource()
    source.excluded.append(Resource("helper.sh", None, 31, kind="excluded"))
    original = library.acquire(ID, source)
    assert "excluded_resource" in original["reason"]
    with refused("skill_adaptation_required"):
        curate(library, original)
    with refused("prohibited_skill_resource"):
        curate(library, original, replacement=source)
    adapted = SyntheticSource()
    adapted.files = {"SKILL.md": ENTRY, "references/new.md": b"Manual example.\n"}
    with refused("skill_reference_mismatch"):
        curate(library, original, replacement=adapted)
    adapted.files["SKILL.md"] = ENTRY.replace(b"case.md", b"references/new.md")
    with refused("skill_findings_unresolved"):
        curate(library, original, replacement=adapted)
    review = dict(REVIEW, changes="Rename example and replace helper with manual steps.",
                  decisions={"source/excluded_resource": "Manual example replaces helper."})
    version = curate(library, original, review, adapted)
    view = library.inspect(ID, version["digest"])
    assert view["manifest"]["method"] == "adapted"
    assert "case.md" in view["original"] and "case.md" not in view["curated"]
    assert "helper.sh" not in view["original"] and "helper.sh" not in view["curated"]
    assert view["curated"]["references/new.md"] == "Manual example.\n"
    assert view["curated"]["LICENSE"] == view["original"]["LICENSE"]
    adapted.files["LICENSE"] = b"Changed notice."
    with refused("skill_notice_changed"):
        curate(library, original, review, adapted)


def test_material_findings_each_require_a_decision_and_updates_keep_history(library):
    original = library.acquire(ID, SyntheticSource(example=b"Protect secrets."))
    assert "credentials" in original["reason"]
    with refused("skill_review_required"):
        curate(library, original, dict(REVIEW, approved=True))
    decisions = {"source/credentials": "Warning only."}
    with refused("skill_findings_unresolved"):
        curate(library, original, dict(REVIEW, decisions=decisions))
    decisions["final/credentials"] = "Preserve the warning."
    first = curate(library, original, dict(REVIEW, decisions=decisions))
    old = first["digest"]
    synthetic_approval(library, old)
    newer = SyntheticSource(revision="2")
    newer.files["LICENSE"] = b"Updated license.\n"
    updated = curate(library, library.acquire(ID, newer))
    assert updated["status"] == "reviewed"
    assert updated["digest"] != old
    view = library.inspect(ID, updated["digest"], compare=old)
    assert view["previous"]["status"] == "approved"
    assert view["previous"]["curated"]["LICENSE"] == "Original notice.\n"
    assert view["curated"]["LICENSE"] == "Updated license.\n"
    assert {"source_revision", "curated_digest", "source_digest", "review"} <= set(view["changed"])
    for delta in ("findings_delta", "source_findings_delta"):
        assert [item["code"] for item in view[delta]["resolved"]] == ["credentials"]
    with refused("skill_id_collision"):
        library.acquire(ID, SyntheticSource(origin="someone-else"))
    assert library.list_versions(ID)["total"] == 4


def test_review_cannot_waive_mandatory_dependencies_or_missing_license(library):
    source = SyntheticSource(example=b"Must use the example skill.")
    original = library.acquire(ID, source)
    assert "mandatory_dependency" in original["reason"]
    with refused("skill_adaptation_required"):
        curate(library, original)
    with refused("skill_not_admissible"):
        curate(library, original, replacement=source)
    del source.files["LICENSE"]
    unlicensed = library.acquire(ID, source)
    with refused("skill_license_required"):
        curate(library, unlicensed, replacement=SyntheticSource())
    assert {v["status"] for v in library.list_versions()["versions"]} == {"quarantined"}


def test_interrupted_publication_never_exposes_a_partial_candidate(library, monkeypatch):
    original = library.acquire(ID, SyntheticSource())
    previous = library.storage.index.read_bytes()
    replace = Path.replace

    def interrupt(stage, target):
        if target == library.storage.index:
            raise RuntimeError("Simulated interruption before catalog publication")
        return replace(stage, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", interrupt)
        with pytest.raises(RuntimeError, match="Simulated interruption"):
            curate(library, original)
    assert library.storage.index.read_bytes() == previous
    assert library.list_versions()["versions"] == [original]
    assert curate(library, original)["status"] == "reviewed"
    assert library.list_versions()["total"] == 2


def test_selection_serializes_decisions_and_revocation_survives_reimport(library, tmp_path):
    original = library.acquire(ID, SyntheticSource())
    digest = curate(library, original)["digest"]
    selector = ID + "@" + digest
    other = skill_library(tmp_path / "runtime")
    with refused("skill_not_approved"):
        other.revoke(ID, digest, "Premature")
    with library.storage.transaction(), refused("workspace_busy"):
        synthetic_approval(other, digest)
    synthetic_approval(library, digest)
    with refused("skill_id_collision"), other.selection([selector, selector]):
        pytest.fail("Duplicate ID selected")
    with library.selection([selector]), refused("workspace_busy"):
        other.revoke(ID, digest, "Contended")
    revoked = other.revoke(ID, digest, "Withdrawn")
    assert revoked == library.revoke(ID, digest, "Repeated")
    assert library.acquire(ID, SyntheticSource()) == original
    assert curate(library, original)["status"] == "revoked"
    with refused("skill_revoked"), library.selection([selector]):
        pytest.fail("Revoked selection")
    with refused("skill_approval_denied"):
        synthetic_approval(library, digest)
    facts = other.inspect(ID, digest)["facts"]
    assert facts["approval"]["digest"] == digest
    assert facts["revocation"]["reason"] == "Withdrawn"


@pytest.mark.parametrize("target", ["source_resources", "curated_resources", "manifest", "policy"])
def test_selection_rechecks_approved_objects_and_policy(library, target, monkeypatch):
    digest = curate(library, library.acquire(ID, SyntheticSource()))["digest"]
    synthetic_approval(library, digest)
    if target == "policy":
        monkeypatch.setattr(skill_imports, "POLICY_VERSION", "next")
    elif target == "manifest":
        (library.storage.objects / (digest + ".json")).write_bytes(b"{}")
    else:
        rows = library.inspect(ID, digest)["manifest"][target]
        path = library.storage.objects / next(r["sha256"] for r in rows if r["path"] == "SKILL.md")
        path.write_bytes(path.read_bytes().replace(b"See", b"Use"))
    expected = "skill_policy_changed" if target == "policy" else "skill_integrity"
    with refused(expected), library.selection([ID + "@" + digest]):
        pytest.fail("Stale or tampered selection")
