"""Exercise governance at the service boundary, including storage and recovery."""
import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import partial

import pytest

from aag.application import service as composition
from aag.application.service import GovernanceService, initialize_project
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.lifecycle import transition
from aag.domain.serialization import canonical_digest
from aag.domain.work_items import MutationReceipt, TargetState, WorkItemPolicy


class Provider:
    policy = WorkItemPolicy("test", "writer", ("DEMO",), ("Story",),
                            ("read", "search", "create", "update", "comment"),
                            ("summary", "body", "description"), "first")
    state = TargetState("1", {"summary": "Old"}, atomic=True)
    failure = ""
    verified = True
    calls = 0
    reads = 0
    store = None

    def collect(self, query):
        self.reads += 1
        return {"items": [{"key": "DEMO-1", "updated": self.state.revision, **self.state.fields}]}

    def inspect(self, change):
        if self.failure == "before":
            raise TimeoutError("password=do-not-record")
        return self.state if change.action == "update" else TargetState()

    def mutate(self, change, state):
        self.calls += 1
        row = self.store.by_request("publication")
        assert row["status"] == "running"
        assert row["result"]["reason"] == "RESERVED"
        if self.failure == "after":
            raise TimeoutError("password=do-not-record")
        if self.failure == "crash":
            raise SystemExit
        return MutationReceipt(change.key or "DEMO-2", "10" if change.action == "comment" else "")

    def verify(self, change, receipt):
        if self.failure == "verify":
            raise ConnectionError("https://test.invalid/?token=secret")
        return self.verified


@pytest.fixture
def bound(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    root.mkdir()
    initialize_project(root, "demo")
    provider = Provider()
    monkeypatch.setattr(composition, "_work_item_provider", lambda *args: provider)
    monkeypatch.setattr(GovernanceService, "_item_mode", lambda _: "publish")
    service = GovernanceService(root, tmp_path / "state")
    provider.store = service.store
    return service, provider


def call(service, action, **data):
    if action in ("prepare", "execute", "reconcile", "status"):
        data.setdefault("request_id", "publication")
    return service.work_items({"schema_version": "1", "action": action, **data})


CREATE = {"action": "create", "project": "DEMO", "item_type": "Story", "fields": {"summary": "New"}}
UPDATE = {"action": "update", "project": "DEMO", "key": "DEMO-1", "fields": {"summary": "New"}}
COMMENT = {"action": "comment", "project": "DEMO", "key": "DEMO-1",
           "audience": "internal", "fields": {"body": "AC1 verified"}}


def approve(service, change=COMMENT):
    preview = call(service, "prepare", change=change)
    row = service.approve(preview["run_id"], preview["request_digest"])
    validate("run", row)
    return row


def test_idempotency_approval_and_generic_routes(bound):
    service, provider = bound
    preview = call(service, "prepare", change=CREATE)
    assert call(service, "prepare", change=CREATE) == preview
    assert preview["status"] == "pending_approval"
    row = service.store.get(preview["run_id"])
    for attempt in (lambda: call(service, "prepare", change=COMMENT),
                    lambda: call(service, "execute"),
                    lambda: service.approve(row["run_id"], "a" * 64),
                    lambda: call(service, "execute", approval=True),
                    lambda: call(service, "approve"),
                    lambda: service.prepare(row["request"]),
                    lambda: service.evaluate_request(row["request"])):
        with pytest.raises(GovernanceError):
            attempt()
    approved = approve(service, CREATE)
    for command in (service.status, service.execute, service.reconcile):
        with pytest.raises(GovernanceError, match="dedicated|work-item"):
            command(approved["run_id"])
    assert not provider.calls


@pytest.mark.parametrize("change", [
    {**CREATE, "fields": {"summary": "New", "priority": "1"}},
    {**CREATE, "project": "OTHER"}, {**CREATE, "item_type": "Unknown"},
    {**CREATE, "action": "delete"}, {**UPDATE, "parent": "DEMO-4"},
    {**COMMENT, "audience": ""}, {**COMMENT, "comment_id": "1"},
    {**COMMENT, "fields": {"body": "https://invalid/?token=sensitive"}},
    {**CREATE, "connection_id": "evil"}, {**UPDATE, "fields": {"body": "no"}},
])
def test_closed_scope(bound, change):
    service, provider = bound
    with pytest.raises(GovernanceError):
        call(service, "prepare", change=change)
    assert not provider.calls and not provider.store.by_request("publication")


def test_local_refusal_final(bound):
    service, provider = bound
    preview = call(service, "prepare", change=COMMENT)
    service.refuse_work_item(preview["run_id"], preview["request_digest"])
    with pytest.raises(GovernanceError):
        service.approve(preview["run_id"], preview["request_digest"])
    assert call(service, "execute")["reason"] == "REFUSED"
    assert not provider.calls


@pytest.mark.parametrize("action, target", [("read", {"key": "DEMO-1"}), ("search", {"text": "subject"})])
@pytest.mark.parametrize("failure", ["unavailable", "configuration", "collection"])
def test_failed_read_is_terminal_and_sanitized(bound, monkeypatch, action, target, failure):
    service, provider = bound
    connections = 0

    def connect(*args):
        nonlocal connections
        connections += 1
        if connections == 2:
            if failure == "unavailable":
                raise GovernanceError("work_items_unavailable", "password=private")
            if failure == "configuration":
                provider.policy = replace(provider.policy, fingerprint="changed")
        return provider

    def unavailable(query):
        raise ConnectionError("password=private")

    with monkeypatch.context() as m:
        m.setattr(composition, "_work_item_provider", connect)
        if failure == "collection":
            m.setattr(provider, "collect", unavailable)
        result = call(service, action, project="DEMO", **target)
    assert result["status"] == "failed" and result["items"] == []
    assert result["reason"] in {"item_provider_unavailable", "item_configuration_changed", "work_items_unavailable"}
    run_id = result["run_id"]
    assert "private" not in str((result, service.store.get(run_id), service.store.events(run_id)))
    assert not service.pending()["items"] and not provider.reads
    assert call(service, action, project="DEMO", **target)["status"] == "succeeded"


@pytest.fixture
def clock(monkeypatch):
    now = [1_800_000_000]
    monkeypatch.setattr(composition, "WorkItems", partial(composition.WorkItems, clock=lambda: now[0]))
    return now


def test_active_read_rejects_reentrant_recovery(bound, monkeypatch):
    service, provider = bound
    collect = provider.collect

    def reenter(query):
        [active] = service.pending()["items"]
        with pytest.raises(GovernanceError) as exc:
            service.recover_work_item_read(active["run_id"])
        assert exc.value.code == "workspace_busy"
        return collect(query)

    monkeypatch.setattr(provider, "collect", reenter)
    assert call(service, "read", project="DEMO", key="DEMO-1")["status"] == "succeeded"


def test_recovery_checks_physical_binding_even_with_a_matching_request_digest(bound, monkeypatch):
    service, provider = bound

    def interrupt(query):
        raise SystemExit

    monkeypatch.setattr(provider, "collect", interrupt)
    with pytest.raises(SystemExit):
        call(service, "read", project="DEMO", key="DEMO-1")
    [pending] = service.pending()["items"]
    run_id = pending["run_id"]
    request = service.store.get(run_id)["request"]
    request["parameters"]["binding"] = "0" * 64
    with sqlite3.connect(service.store.database) as conn:
        conn.execute("UPDATE runs SET request_json=?, request_digest=? WHERE run_id=?",
                     (json.dumps(request), canonical_digest(request), run_id))
    with pytest.raises(GovernanceError) as exc:
        service.recover_work_item_read(run_id)
    assert exc.value.code == "item_binding_changed"
    assert service.pending()["items"] == [pending]


def test_expiration_evidence_is_specific_to_sealed_unsent_publications(bound, clock):
    service, _ = bound
    row = approve(service)
    request = row["request"]
    expiry = {"source": "work_item", "decision": "expired", "observed_at": clock[0] + 900,
              "request_digest": row["request_digest"]}
    for status in ("running", "needs_reconciliation"):
        with pytest.raises(GovernanceError):
            transition(status, "failed", evidence=expiry, request=request)
    for other in ("knowledge.query", "file.write", "work_item.search"):
        foreign = {**request, "capability": other}
        with pytest.raises(GovernanceError):
            transition("ready", "failed", evidence={**expiry, "request_digest": canonical_digest(foreign)},
                       request=foreign)
    for invalid in ({"observed_at": clock[0]}, {"request_digest": "a" * 64}):
        with pytest.raises(GovernanceError):
            transition("ready", "failed", evidence={**expiry, **invalid}, request=request)


@pytest.mark.parametrize("action", ["approve", "execute"])
def test_expiry_during_configuration_recheck_closes_the_proposal(bound, clock, monkeypatch, action):
    service, provider = bound
    row = call(service, "prepare", change=COMMENT)
    if action == "execute":
        service.approve(row["run_id"], row["request_digest"])

    def recheck(*args):
        clock[0] += 901
        return provider

    monkeypatch.setattr(composition, "_work_item_provider", recheck)
    with pytest.raises(GovernanceError) as exc:
        if action == "approve":
            service.approve(row["run_id"], row["request_digest"])
        else:
            call(service, "execute")
    assert exc.value.code == "item_proposal_expired"
    assert call(service, "status")["reason"] == "EXPIRED"
    assert not service.pending()["items"] and not provider.calls


@pytest.mark.parametrize("action", ["approve", "execute", "refuse"])
def test_expiry_is_terminal_audited_and_requires_a_new_approval(bound, clock, tmp_path, action):
    service, provider = bound
    preview = call(service, "prepare", change=COMMENT)
    run_id, digest = preview["run_id"], preview["request_digest"]
    if action != "approve":
        service.approve(run_id, digest)
    original = service.store.get(run_id)
    clock[0] = preview["preview"]["expires_at"]
    again = GovernanceService(service.workspace, tmp_path / "state")
    assert call(again, "status")["status"] == original["status"]
    assert any(item.get("run_id") == run_id for item in again.pending()["items"])
    if action == "approve":
        with pytest.raises(GovernanceError) as exc:
            again.approve(run_id, digest)
        assert exc.value.code == "item_proposal_expired"
    elif action == "execute":
        assert call(again, "execute")["reason"] == "EXPIRED"
    else:
        assert again.refuse_work_item(run_id, digest)["result"]["reason"] == "EXPIRED"
    row = again.store.get(run_id)
    validate("run", row)
    assert row["status"] == "failed" and row["result"]["reason"] == "EXPIRED"
    assert row["authorization"] == original["authorization"] and not again.pending()["items"]
    events = again.store.events(run_id)
    assert events[-1]["payload"]["decision"] == "expired"
    assert events[-1]["payload"]["request_digest"] == digest
    assert [e["kind"] for e in events].count("ready") == int(action != "approve")
    assert call(again, "prepare", change=COMMENT)["reason"] == "EXPIRED"
    assert call(again, "execute")["status"] == "failed"
    new = call(again, "prepare", request_id="replacement", change=COMMENT)
    assert new["status"] == "pending_approval" and new["request_digest"] != digest
    with pytest.raises(GovernanceError):
        again.approve(new["run_id"], digest)
    with pytest.raises(GovernanceError):
        call(again, "execute", request_id="replacement")
    assert not provider.calls


@pytest.mark.parametrize("phase", ["inspection", "reservation"])
def test_expiry_at_the_last_check_never_sends(bound, clock, monkeypatch, phase):
    service, provider = bound
    row = approve(service)
    owner, name = (provider, "inspect") if phase == "inspection" else (service.store, "checkpoint")
    original = getattr(owner, name)

    def finish(*args, **kwargs):
        result = original(*args, **kwargs)
        clock[0] += 901
        return result

    monkeypatch.setattr(owner, name, finish)
    result = call(service, "execute")
    assert result["status"] == "failed" and result["reason"] == "EXPIRED"
    assert not service.pending()["items"] and not provider.calls
    assert service.store.get(row["run_id"])["authorization"] == row["authorization"]


def test_expiry_cannot_clear_an_uncertain_send(bound, clock, tmp_path):
    service, provider = bound
    sent = approve(service, CREATE)
    other = call(service, "prepare", request_id="other", change=COMMENT)
    service.approve(other["run_id"], other["request_digest"])
    provider.failure = "after"
    assert call(service, "execute")["status"] == "needs_reconciliation"
    clock[0] += 901
    again = GovernanceService(service.workspace, tmp_path / "state")
    assert call(again, "execute", request_id="other")["reason"] == "EXPIRED"
    with pytest.raises(GovernanceError):
        again.refuse_work_item(sent["run_id"], sent["request_digest"])
    with pytest.raises(GovernanceError):
        call(again, "execute")
    assert call(again, "reconcile")["reason"] == "IDENTITY_REQUIRED"
    assert [entry["run_id"] for entry in again.pending()["items"]] == [sent["run_id"]]
    assert provider.calls == 1


def test_concurrent_expiry_is_recorded_once(bound, clock, tmp_path):
    service, provider = bound
    row = approve(service)
    again = GovernanceService(service.workspace, tmp_path / "state")
    clock[0] += 901
    barrier = threading.Barrier(2)

    def attempt(svc):
        barrier.wait()
        try:
            return call(svc, "execute")["reason"]
        except GovernanceError as error:
            return error.code

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(attempt, (service, again)))
    assert "EXPIRED" in results and set(results) <= {"EXPIRED", "workspace_busy"}
    assert [event["kind"] for event in service.store.events(row["run_id"])].count("failed") == 1
    assert not provider.calls


@pytest.mark.parametrize("case", ["config", "expired", "request", "authorization", "foreign", "project"])
def test_approval_seal(bound, monkeypatch, case):
    service, provider = bound
    row = approve(service)
    if case == "config":
        provider.policy = replace(provider.policy, fingerprint="second")
    elif case == "expired":
        monkeypatch.setattr("aag.application.work_items.WorkItems.bind",
                            _expired_bind())
    elif case == "project":
        file = service.workspace / ".aag/project.yaml"
        file.write_text(file.read_text(encoding="utf8").replace("demo", "changed"), encoding="utf8")
    else:
        if case == "request":
            row["request"]["parameters"]["change"]["fields"]["body"] = "different"
        elif case == "foreign":
            other = call(service, "prepare", request_id="other", change=CREATE)
            row["authorization"] = service.approve(other["run_id"], other["request_digest"])["authorization"]
        else:
            row["authorization"]["source"] = "model"
        column = "request" if case == "request" else "authorization"
        with sqlite3.connect(service.store.database) as conn:
            conn.execute(f"UPDATE runs SET {column}_json=? WHERE run_id=?",
                         (json.dumps(row[column]), row["run_id"]))
    with pytest.raises(GovernanceError):
        call(service, "execute")
    assert provider.calls == 0


def _expired_bind():
    from aag.application.work_items import WorkItems

    bind = WorkItems.bind
    return lambda self, request: bind(replace(self, clock=lambda: 10**12), request)


def test_conditional_update_and_satisfied_edit(bound):
    service, provider = bound
    provider.state = replace(provider.state, atomic=False)
    with pytest.raises(GovernanceError) as exc:
        call(service, "prepare", change=UPDATE)
    assert exc.value.code == "conditional_update_required"
    provider.state = replace(provider.state, atomic=True)
    preview = call(service, "prepare", change=UPDATE)["preview"]
    assert "-Old" in preview["diff"]["summary"] and "+New" in preview["diff"]["summary"]
    approve(service, UPDATE)
    provider.state = TargetState("2", {"summary": "New"})
    assert call(service, "execute")["reason"] == "NO_CHANGE"
    assert not provider.calls


@pytest.mark.parametrize("failure", ["before", "state", "metadata"])
def test_precondition_failure(bound, failure):
    service, provider = bound
    approve(service, UPDATE)
    provider.failure = failure
    if failure == "state":
        provider.state = TargetState("2", {"summary": "Other"}, atomic=True)
    elif failure == "metadata":
        provider.state = replace(provider.state, metadata={"permissions": []})
    assert call(service, "execute")["status"] == "failed"
    assert not provider.calls


@pytest.mark.parametrize("failure", ["after", "crash"])
def test_missing_identity_blocks_following_operations(bound, tmp_path, failure):
    service, provider = bound
    row = approve(service, CREATE)
    provider.failure = failure
    if failure == "crash":
        with pytest.raises(SystemExit):
            call(service, "execute")
    else:
        assert call(service, "execute")["status"] == "needs_reconciliation"
    again = GovernanceService(service.workspace, tmp_path / "state")
    assert call(again, "reconcile")["reason"] == "IDENTITY_REQUIRED"
    with pytest.raises(GovernanceError):
        call(again, "execute")
    other = call(again, "prepare", request_id="next", change=COMMENT)
    again.approve(other["run_id"], other["request_digest"])
    with pytest.raises(GovernanceError) as exc:
        call(again, "execute", request_id="next")
    assert exc.value.code == "workspace_busy"
    assert provider.calls == 1
    assert "do-not-record" not in json.dumps(again.store.get(row["run_id"]))


@pytest.mark.parametrize("failure", ["verify", "wrong_observation"])
def test_recovery_after_disable_has_no_second_attempt(bound, tmp_path, monkeypatch, failure):
    service, provider = bound
    row = approve(service)
    provider.failure, provider.verified = failure, False
    assert call(service, "execute")["status"] == "needs_reconciliation"
    again = GovernanceService(service.workspace, tmp_path / "state")
    with monkeypatch.context() as m:
        m.setattr(GovernanceService, "_item_mode", lambda _: "off")
        assert call(again, "status")["status"] == "needs_reconciliation"
        with pytest.raises(GovernanceError):
            call(again, "reconcile")
    assert call(again, "reconcile")["status"] == "needs_reconciliation"
    provider.failure, provider.verified = "", True
    assert call(again, "reconcile")["reason"] == "CONFIRMED"
    assert call(again, "execute")["status"] == "succeeded"
    assert provider.calls == 1
    assert "token=secret" not in json.dumps(again.store.events(row["run_id"]))


def test_concurrent_comment_is_reserved_once(bound, tmp_path):
    service, provider = bound
    approve(service)
    again = GovernanceService(service.workspace, tmp_path / "state")
    barrier = threading.Barrier(2)

    def send(svc):
        barrier.wait()
        try:
            return call(svc, "execute")["reason"]
        except GovernanceError as error:
            return error.code

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(send, (service, again)))
    assert "CONFIRMED" in results and provider.calls == 1
    assert call(service, "execute")["reason"] == "CONFIRMED" and provider.calls == 1


def test_reconciliation_does_not_accept_a_substituted_receipt(bound):
    service, provider = bound
    row = approve(service)
    provider.verified = False
    assert call(service, "execute")["status"] == "needs_reconciliation"
    result = service.store.get(row["run_id"])["result"]
    result["verification"]["receipt"]["comment_id"] = "42"
    with sqlite3.connect(service.store.database) as conn:
        conn.execute("UPDATE runs SET result_json=? WHERE run_id=?", (json.dumps(result), row["run_id"]))
    provider.verified = True
    with pytest.raises(GovernanceError) as exc:
        call(service, "reconcile")
    assert exc.value.code == "invalid_item_receipt" and provider.calls == 1


def test_assisted_resolution_remains_an_operator_report(bound):
    service, provider = bound
    row = approve(service, CREATE)
    provider.failure = "after"
    assert call(service, "execute")["reason"] == "IDENTITY_REQUIRED"
    service.resolve(row["run_id"], row["request_digest"], "succeeded", "Operator report 42")
    report = call(service, "status")
    assert report["reason"] == "OPERATOR_REPORT" and not report["independently_verified"]
    assert "Operator report 42" not in str(report)
    assert provider.calls == 1


def test_distinct_reader_and_only_affected_criteria(bound):
    service, provider = bound
    provider.policy = replace(provider.policy, reader_id="reader")
    provider.state = TargetState("1", {"summary": "one", "description": "two"})
    target = {"project": "DEMO", "key": "DEMO-1"}
    read = call(service, "read", **target, fields=["description"], criteria=["AC1"])
    assert service.store.get(read["run_id"])["request"]["parameters"]["connection_id"] == "reader"
    call(service, "read", **target, fields=["summary"], criteria=["AC2"])
    provider.state = TargetState("2", {"summary": "one", "description": "three"})
    assert call(service, "resume", **target)["affected_criteria"] == ["AC1"]
    assert approve(service)["request"]["parameters"]["connection_id"] == "writer"


def test_reuse_resume_and_project_isolation(bound, tmp_path):
    service, provider = bound
    data = {"project": "DEMO", "key": "DEMO-1"}
    result = call(service, "read", **data, criteria=["AC1"])
    assert result["items"][0]["summary"] == "Old"
    assert call(service, "read", **data, criteria=["AC1"], reuse=True)["reused"]
    assert provider.reads == 1
    assert not call(service, "resume", **data)["affected_criteria"]
    provider.state = TargetState("2", {"summary": "Changed"})
    again = GovernanceService(service.workspace, tmp_path / "state")
    resumed = call(again, "resume", **data)
    assert resumed["affected_criteria"] == ["AC1"] and resumed["changed_fields"] == ["summary"]
    assert service.store.get(result["run_id"])["status"] == "succeeded"
    root = tmp_path / "other"
    root.mkdir()
    initialize_project(root, "other")
    with pytest.raises(GovernanceError):
        call(GovernanceService(root, tmp_path / "state"), "resume", **data)
    provider.policy = replace(provider.policy, instance="elsewhere")
    with pytest.raises(GovernanceError):
        call(again, "resume", **data)
    assert not provider.calls
