"""The process cache contains checked, packaged contracts only."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

import aag.contracts
from aag.contracts import validate, validation
from aag.contracts.validation import CONTRACT_KINDS, ContractError, schema
from aag.domain.errors import GovernanceError


@pytest.fixture(autouse=True)
def checked(monkeypatch):
    def reject_remote(uri):
        pytest.fail("Unexpected retrieval outside the packaged registry")

    seen = []
    check = validation.Draft202012Validator.check_schema

    def record(definition):
        seen.append(definition["$id"])
        check(definition)

    monkeypatch.setattr(validation, "_no_external_retrieval", reject_remote)
    monkeypatch.setattr(validation, "_bundle", validation._Bundle())
    monkeypatch.setattr(validation.Draft202012Validator, "check_schema", record)
    return seen


def test_public_validate_uses_the_same_checked_contract(checked):
    assert aag.contracts.validate is validate is validation.validate
    payload = {
        "schema_version": "1",
        "anchor": ".",
        "discovery": "ide",
        "workspace_id": "wsp-" + "0" * 32,
    }
    result = validate(kind="workspace", payload=payload)
    assert result == payload and result is not payload
    with pytest.raises(ContractError):
        aag.contracts.validate("workspace", dict(payload, anchor="other"))
    assert checked == ["urn:aag:contracts:v1:workspace"]


def test_every_packaged_schema_is_recognized_and_checked_once(checked):
    directory = validation.files("aag.contracts").joinpath("v1")
    assert {p.name for p in directory.iterdir() if p.name.endswith(".schema.json")} == {
        name + ".schema.json" for name in CONTRACT_KINDS
    }
    expected = {schema(name)["$id"] for name in sorted(CONTRACT_KINDS)}
    assert len(checked) == len(expected) == len(CONTRACT_KINDS)
    assert set(checked) == expected


def test_shared_dependencies_are_checked_once_before_use(checked):
    # Both plan_resume and verification_reuse depend on plan.
    schema("plan-resume-with-reuse")
    assert sorted(checked) == [
        "urn:aag:contracts:v1:plan",
        "urn:aag:contracts:v1:plan-resume",
        "urn:aag:contracts:v1:plan-resume-with-reuse",
        "urn:aag:contracts:v1:verification-reuse",
    ]
    schema("plan_resume")
    schema("plan")
    schema("verification_reuse")
    assert len(checked) == 4


def test_concurrent_first_validation_checks_only_its_schema_once(checked):
    barrier = Barrier(8)

    def first(index):
        value = {
            "schema_version": "1", "anchor": ".", "discovery": "ide",
            "workspace_id": f"wsp-{index:032x}",
        }
        barrier.wait(timeout=10)
        assert validate("workspace", value) == value
        definition = schema("workspace")
        definition["properties"]["anchor"]["const"] = "other"
        return validation._bundle.validator("workspace")

    with ThreadPoolExecutor(max_workers=barrier.parties) as pool:
        results = list(pool.map(first, range(barrier.parties)))
    assert all(item is results[0] for item in results)
    assert schema("workspace")["properties"]["anchor"]["const"] == "."
    assert checked == ["urn:aag:contracts:v1:workspace"]


@pytest.fixture
def bundle(monkeypatch, tmp_path):
    directory = tmp_path / "v1"
    directory.mkdir()

    def write(name, contents):
        definition = {
            "$id": "urn:aag:contracts:v1:" + name.replace("_", "-"),
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            **contents,
        }
        (directory / (name + ".schema.json")).write_text(json.dumps(definition), encoding="utf-8")

    monkeypatch.setattr(validation, "files", lambda package: tmp_path)
    write("workspace", {"properties": {"selection": {"$ref": "urn:aag:contracts:v1:workspace-context"}}})
    write("workspace_context", {"$ref": "urn:aag:contracts:v1:work-context#/$defs/selection"})
    return write


@pytest.mark.parametrize("bad", [
    None, {"type": "invalid"}, {"$id": "urn:aag:contracts:v1:plan"},
    {"$schema": "https://SENTINEL.invalid"}, {"$ref": "urn:aag:contracts:v1:unknown"},
    {"$ref": "https://SENTINEL.invalid"}, {"$dynamicRef": "file:///SENTINEL"},
    {"$defs": {"unused": {"$id": "urn:aag:contracts:v1:plan"}}},
    {"$ref": "#/$defs/missing"}, {"$ref": "#/type", "type": "object"},
    {"$defs": {}},  # The fragment requested by workspace_context is missing.
])
def test_bad_transitive_dependency_does_not_publish_a_partial_graph(bundle, bad):
    if bad is not None:
        bundle("work_context", {"$defs": {"selection": {}}, **bad})
    with pytest.raises(GovernanceError) as caught:
        schema("workspace")
    assert caught.value.code == "invalid_bundled_schema"
    assert "SENTINEL" not in str(caught.value)
    assert caught.value.__cause__ is caught.value.__context__ is None

    bundle("work_context", {
        "$defs": {"selection": {"$ref": "#/$defs/item"}, "item": {"required": ["project"]}},
    })
    with pytest.raises(ContractError) as nested:
        validate("workspace", {"schema_version": "1", "selection": {"SENTINEL": True}})
    assert nested.value.location == "selection"
    assert nested.value.expected == ("project",)
    assert "SENTINEL" not in str(nested.value)
    value = {"schema_version": "1", "selection": {"project": "a"}}
    assert validate("workspace", value) == value
