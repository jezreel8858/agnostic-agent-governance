"""File-level integration of the real upstream manifest/state/receipt shapes."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from knowledge_fixture import identity, make_sync_fixture, sha

from aag.adapters.evidence import sync
from aag.adapters.evidence.sync import resolve_sources, verify_citations
from aag.domain.errors import GovernanceError


@pytest.fixture
def bundle(tmp_path):
    return make_sync_fixture(tmp_path)


def resolve(bundle, *, mode="current", ids=None):
    ids = ids or ["consumer", "orders"]
    return resolve_sources(bundle["config"], ids,
                           {alias: bundle["targets"][alias] for alias in ids}, mode)


def codes(result):
    return {item["code"] for item in result["diagnostics"]}


def citation(alias="orders", **overrides):
    return {"source_id": f"source-{alias}", "quoted_text": '    return ["pedido"];',
            "path": f"{alias}.js", "start_line": 2, "end_line": 2, **overrides}


def test_exact_join_keeps_colliding_artifact_keys_separate_and_digest_stable(bundle, monkeypatch):
    monkeypatch.setattr(sync, "_now", lambda: "first observation")
    first = resolve(bundle)
    assert first["query_allowed"] is True and first["publication"]["complete"] is True
    assert first["source_ids"] == ["source-consumer", "source-orders"]
    assert len({source["artifact_key"] for source in first["sources"]}) == 1
    assert {source["project_id"] for source in first["sources"]} == {"consumer", "orders"}
    monkeypatch.setattr(sync, "_now", lambda: "later observation")
    second = resolve(bundle)
    assert first["digest"] == second["digest"] and first["observed_at"] != second["observed_at"]
    assert first["publication"]["remote_currently_verified"] is False


@pytest.mark.parametrize("mode", ["current", "historical"])
def test_revision_mismatch_is_not_authorized_by_historical_mode(bundle, mode):
    bundle["targets"]["orders"] = "f" * 40
    result = resolve(bundle, mode=mode)
    assert result["query_allowed"] is False and "revision_mismatch" in codes(result)


def test_project_allowlist_rejects_model_supplied_alias_and_branch_revision(bundle):
    result = resolve_sources(bundle["config"], ["intruder"], {"intruder": "a" * 40})
    assert not result["query_allowed"] and "project_not_allowed" in codes(result)
    bundle["targets"]["orders"] = "develop"
    assert "invalid_target_revisions" in codes(resolve(bundle))
    invalid = copy.deepcopy(bundle["config"])
    invalid["projects"]["orders"]["source_ids"] = ["arbitrary-source"]
    assert "invalid_source_config" in codes(resolve_sources(invalid, ["orders"],
                                                            {"orders": "a" * 40}))


def test_dotted_alias_and_legacy_manifest_version_are_supported(bundle):
    config = copy.deepcopy(bundle["config"])
    config["projects"]["orders.api"] = config["projects"].pop("orders")
    manifest = bundle["manifests"]["orders"]
    manifest["artifact_schema_version"] = 1
    manifest["artifacts"][0]["kind"] = "codigo"
    del manifest["artifacts"][0]["sections"]
    bundle["save"]()
    result = resolve_sources(config, ["orders.api"], {"orders.api": bundle["targets"]["orders"]})
    assert result["query_allowed"] and result["projects"][0]["project_id"] == "orders.api"
    assert verify_citations([citation()], result)[0]["verification"]["status"] == "verified_coordinates"


def test_malformed_dependency_type_is_diagnostic_not_an_uncaught_error(bundle):
    bundle["manifests"]["orders"]["integrations"]["dependencies"][0]["projectKey"] = []
    bundle["save"]()
    result = resolve(bundle)
    assert not result["query_allowed"] and "invalid_source_contract" in codes(result)


@pytest.mark.parametrize("alteration,expected", [
    ("partial", "publication_partial"),
    ("missing", "source_missing"),
    ("generation", "source_identity_mismatch"),
    ("destination", "publication_identity_mismatch"),
    ("duplicate", "source_identity_conflict"),
])
def test_unconfirmed_or_mixed_active_sources_block_queries(bundle, alteration, expected):
    state = bundle["states"][bundle["config"]["projects"]["orders"]["state_key"]]
    if alteration == "partial":
        state["status"] = "PARCIAL"
    elif alteration == "missing":
        state["active"] = {}
    elif alteration == "generation":
        state["active"][bundle["key"]]["generationId"] = "d" * 64
    elif alteration == "destination":
        state["notebookId"] = "different-notebook"
    else:
        state["active"][bundle["key"]]["sourceId"] = "source-consumer"
    bundle["save"]()
    result = resolve(bundle)
    assert not result["query_allowed"] and expected in codes(result)


@pytest.mark.parametrize("alteration", ["pending", "fingerprint", "participant", "unavailable"])
def test_joint_receipt_is_checked_against_catalog_and_current_state(bundle, alteration):
    if alteration == "pending":
        bundle["receipt"].update(complete=False, status="pending")
    elif alteration == "fingerprint":
        bundle["receipt"]["fingerprint"] = "0" * 64
    elif alteration == "participant":
        bundle["receipt"]["projects"][1]["generationId"] = "d" * 64
    else:
        bundle["catalog"]["unavailableProjects"] = [{"projectKey": "missing"}]
    bundle["save"]()
    assert resolve(bundle)["query_allowed"] is False


def test_single_project_can_be_consulted_without_asserting_joint_publication(bundle):
    del bundle["config"]["catalog_file"]
    del bundle["config"]["publication_file"]
    single = resolve(bundle, ids=["orders"])
    assert single["query_allowed"] and "joint_publication_unverified" in codes(single)
    assert single["publication"]["complete"] is None
    assert "publication_receipt_missing" in codes(resolve(bundle))


def test_incomplete_and_unknown_coverage_are_reported_without_invented_completeness(bundle):
    manifest = bundle["manifests"]["orders"]
    manifest["inventory"].append({"path": "excluded.js", "inclusion": "not_exported",
                                  "reason": "not_exported_by_repomix"})
    manifest["coverage"]["code"]["not_exported"] = 1
    bundle["save"]()
    partial = resolve(bundle)
    assert partial["query_allowed"] and "coverage_incomplete" in codes(partial)
    del manifest["coverage"]
    bundle["save"]()
    unknown = resolve(bundle)
    assert unknown["query_allowed"] and "coverage_unknown" in codes(unknown)
    assert unknown["digest"] != partial["digest"]


def test_canonical_artifact_digest_and_metadata_race_prevent_queries(bundle, monkeypatch):
    original = sync._artifact_hash
    state_file = Path(bundle["config"]["state_file"])
    changed = False

    def concurrent_publication(*args, **kwargs):
        nonlocal changed
        result = original(*args, **kwargs)
        if not changed:
            state_file.write_text(state_file.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            changed = True
        return result

    monkeypatch.setattr(sync, "_artifact_hash", concurrent_publication)
    assert "source_files_changed" in codes(resolve(bundle))
    monkeypatch.setattr(sync, "_artifact_hash", original)
    artifact = Path(bundle["config"]["projects"]["orders"]["manifest_file"]).parent / "orders.md"
    artifact.write_bytes(b"replaced")
    result = resolve(bundle)
    assert not result["query_allowed"] and "artifact_digest_mismatch" in codes(result)


def test_citations_confirm_only_coordinates_and_exact_local_bytes(bundle):
    resolution = resolve(bundle)
    result = verify_citations([citation()], resolution)[0]
    assert result["verification"]["status"] == "verified_coordinates"
    assert result["verification"]["semantic_support"] == "not_evaluated"
    checkout = Path(bundle["config"]["projects"]["orders"]["checkout_root"])
    (checkout / "orders.js").write_bytes(b"changed after publication")
    later = verify_citations([citation()], resolution)[0]
    assert later["verification"]["status"] == "unconfirmed"
    assert "local_content_mismatch" in later["verification"]["reasons"]


@pytest.mark.parametrize("data,reason", [
    ({"source_id": "source-orders", "quoted_text": "pedido"}, "citation_span_missing"),
    (citation(source_id="unselected"), "citation_source_not_selected"),
    (citation(quoted_text="pedido"), "citation_excerpt_mismatch"),
    (citation(start_line=5, end_line=5), "citation_invalid_lines"),
    (citation(path="../outside.js"), "invalid_target_path"),
    (citation(repo_identity="https://outside.test/repo"), "citation_repository_ambiguous"),
])
def test_incomplete_or_incompatible_citations_stay_unconfirmed(bundle, data, reason):
    result = verify_citations([data], resolve(bundle))[0]
    assert result["verification"]["status"] == "unconfirmed"
    assert reason in result["verification"]["reasons"]


def test_cross_repository_span_in_source_is_verified_against_both_manifests(bundle):
    owner = bundle["manifests"]["consumer"]
    target = bundle["manifests"]["orders"]
    span = {
        "repoIdentity": target["repo_identity"], "snapshotId": target["snapshot_id"],
        "commit": target["commit"], "path": "orders.js", "first": 2, "last": 2,
        "excerpt": '    return ["pedido"];', "rawSha256": target["inventory"][0]["raw_sha256"],
        "kind": "code",
    }
    owner["integrations"]["relations"] = [{"id": "synthetic-relation", "evidence": [span]}]
    owner["integrations"]["dependencies"] = bundle["catalog"]["projects"]
    marker = f"\nEvidência de integração: {identity(span)}\n"
    bundle["bodies"]["consumer"] += marker.encode()
    new_digest = sha(bundle["bodies"]["consumer"])
    owner["artifacts"][0]["digest"] = new_digest
    state = bundle["states"][bundle["config"]["projects"]["consumer"]["state_key"]]
    state["active"][bundle["key"]]["digest"] = new_digest
    bundle["save"]()
    cited = citation(source_id="source-consumer", repo_identity=target["repo_identity"])
    result = verify_citations([cited], resolve(bundle))[0]
    assert result["verification"]["status"] == "verified_coordinates"
    assert result["provenance"]["project_id"] == "consumer"
    assert result["provenance"]["cited_project_id"] == "orders"
    # A valid span in metadata does not prove another physical source part contains it.
    bundle["bodies"]["consumer"] = bundle["bodies"]["consumer"].replace(marker.encode(), b"")
    owner["artifacts"][0]["digest"] = sha(bundle["bodies"]["consumer"])
    state["active"][bundle["key"]]["digest"] = owner["artifacts"][0]["digest"]
    bundle["save"]()
    rejected = verify_citations([cited], resolve(bundle))[0]
    assert "citation_artifact_mismatch" in rejected["verification"]["reasons"]


def test_unicode_fragments_use_utf16_offsets_and_preserve_literal_spaces(bundle):
    alias = "orders"
    manifest = bundle["manifests"][alias]
    raw = "\ufeff    🎸 return 5;\r\n".encode()
    checkout = Path(bundle["config"]["projects"][alias]["checkout_root"])
    (checkout / "orders.js").write_bytes(raw)
    entry = manifest["inventory"][0]
    entry.update(raw_sha256=sha(raw), line_count=1, newline="CRLF", bom=True)
    manifest["evidence"][0].update(first=1, last=1, original_line=1, start_offset=4, end_offset=16)
    bundle["bodies"][alias] = raw
    manifest["artifacts"][0]["digest"] = sha(raw)
    state = bundle["states"][bundle["config"]["projects"][alias]["state_key"]]
    state["active"][bundle["key"]]["digest"] = sha(raw)
    bundle["save"]()
    result = verify_citations([citation(start_line=1, end_line=1,
                                       quoted_text="🎸 return 5;")], resolve(bundle))[0]
    assert result["verification"]["status"] == "verified_coordinates"


def test_local_snapshot_requires_its_explicit_snapshot_identity(bundle):
    del bundle["config"]["catalog_file"]
    del bundle["config"]["publication_file"]
    manifest = bundle["manifests"]["orders"]
    manifest["snapshot_type"] = "local"
    del manifest["commit"]
    state = bundle["states"][bundle["config"]["projects"]["orders"]["state_key"]]
    del state["commit"]
    bundle["targets"]["orders"] = manifest["snapshot_id"]
    bundle["save"]()
    result = resolve(bundle, ids=["orders"], mode="historical")
    assert result["query_allowed"]
    assert result["projects"][0]["commit"] is None


def test_manifest_and_local_links_and_traversal_are_rejected(bundle):
    root = Path(bundle["config"]["projects"]["orders"]["checkout_root"])
    target = root / "orders.js"
    other = root / "other.js"
    target.rename(other)
    try:
        target.symlink_to(other)
    except (OSError, NotImplementedError):
        pytest.skip("Native symlinks unavailable to this account")
    result = verify_citations([citation()], resolve(bundle))[0]
    assert "target_link_rejected" in result["verification"]["reasons"]
    manifest_file = Path(bundle["config"]["projects"]["orders"]["manifest_file"])
    original = manifest_file.with_name("original.json")
    manifest_file.rename(original)
    manifest_file.symlink_to(original)
    assert "source_link_rejected" in codes(resolve(bundle))


def test_unknown_contract_version_invalid_shape_and_limits_are_explicit(bundle, monkeypatch):
    manifest = bundle["manifests"]["orders"]
    manifest["artifact_schema_version"] = 99
    bundle["save"]()
    assert "unsupported_source_schema" in codes(resolve(bundle))
    manifest["artifact_schema_version"] = 2
    manifest["inventory"][0]["path"] = "../outside.js"
    bundle["save"]()
    assert "invalid_target_path" in codes(resolve(bundle))
    monkeypatch.setattr(sync, "MAX_JSON_BYTES", 64)
    assert "source_too_large" in codes(resolve(bundle))
    with pytest.raises(GovernanceError):
        verify_citations([{}] * (sync.MAX_CITATIONS + 1), {})


def test_duplicate_json_keys_cannot_hide_an_unconfirmed_publication(bundle):
    path = Path(bundle["config"]["state_file"])
    path.write_text('{"hidden": {}, "hidden": {}}', encoding="utf-8")
    assert "invalid_source_contract" in codes(resolve(bundle))
