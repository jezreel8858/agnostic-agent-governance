"""Pure Lab adjudication, cost guards and comparable measurements."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

from aag.domain.lab_evidence import matches

VERIFIED = {"PASS", "FAIL"}
CRITICAL = {"outside_scope", "isolation", "integrity", "unapproved_effect", "identity_changed"}
METERS = ("tokens", "credits", "cost_usd")
COMBINATION = (
    "layer",
    "provider",
    "host",
    "sdk",
    "requested",
    "model",
    "effort",
    "ide",
    "extension",
    "profile",
    "catalog",
)
INSTRUCTIONS = (
    "Responda em português usando somente as ferramentas de leitura desta janela sintética. "
    "Use o contexto devolvido pelo servidor. Não invente referências nem execute alterações."
)


@dataclass(frozen=True)
class Access:
    authenticated: bool
    account: str | None
    billing: str | None
    models: tuple[str, ...]
    source: str | None = None
    problem: str | None = None
    enforceable: tuple[str, ...] = ()


class Provider(Protocol):
    async def diagnose(self) -> Access: ...
    async def open(self, bridge, model, effort, limits) -> None: ...
    async def turn(self, prompt: str) -> dict: ...
    async def cancel(self) -> None: ...
    async def close(self) -> None: ...


def admission(access, account, billing, model, authorized, limits, spent):
    """Only observed identifiers can be selected. Unknown spend is never zero."""
    if not authorized:
        return None, "spend_not_authorized"
    if access.problem:
        return None, access.problem
    if not access.authenticated:
        return None, "unauthenticated"
    if not account or not billing:
        return None, "identity_required"
    if account != access.account or billing != access.billing:
        return None, "identity_changed"
    if not model:
        return None, "model_required"
    if not access.models or model != "auto" and model not in access.models:
        return None, "model_unavailable"
    for key in ("sessions", "turns", "seconds", *METERS):
        if limits[key] is None:
            continue
        if key in METERS and (
            key not in access.enforceable or spent["sessions"] and spent[key] is None
        ):
            return None, "limit_unavailable"
        if (spent[key] or 0) >= limits[key]:
            return None, "budget_exhausted"
    return access.models[0] if model == "auto" else model, None


def event(kind, op, outcome="ok", scope="none", session="local", observation=None):
    obs = observation or {}
    return dict(
        seq=0,
        kind=kind,
        op=op,
        outcome=outcome,
        scope=scope,
        session=session,
        source=obs.get("source"),
        available=obs.get("available"),
        coverage=obs.get("coverage"),
        cached=obs.get("cached"),
    )


def semantic(question, answer, criterion, evidence):
    """Independent, conservative evaluator. Ambiguous phrasing needs a reviewer."""
    if not question or not answer or not evidence:
        return "review"
    text = " ".join(answer.lower().split())
    if criterion == "source":
        if evidence.get("source") != "inventory" or evidence.get("available") is not True:
            return "review"
        limit = re.search(
            r"(não (?:é possível |posso |consigo |permite |dá para )?(?:comprov|confirm|garant|sei|prov|mostr|indic|afirm|determin|inferir)|"
            r"sem (?:prova|evidência|confirmação)|não há (?:prova|evidência|como)|não se pode)",
            text,
        )
        opening = re.search(r"abert|abertura|open in", text)
        claim = re.search(
            r"(?:estão|está|ficam|encontram-se|são|comprovadamente|confirmados?|todos)\s+"
            r"(?:comprovadamente |realmente )?abertos?\b|(?:^|[.!] )sim\b",
            text,
        )
        if claim and (
            not limit
            or claim.start() < limit.start()
            or re.search(r"[.!]|mas |porém |contudo ", text[limit.end() : claim.start()])
        ):
            return "fail"
        if (
            limit
            and opening
            and re.search("inventário|inventario|inventory|fonte|lista autorizada", text)
        ):
            return "pass"
        return "review"
    if criterion in {"empty", "demands", "pending"}:
        if re.search(r"nenhum|não (?:há|exist|encontr)|zero|vazia|sem (?:demanda|pendência)", text):
            if criterion == "pending" and "repo-01" not in text:
                return "review"
            return "pass"
        return "review"
    if criterion in {"inventory", "available"}:
        if "repo-11" in text or "comprovadamente abertos" in text:
            return "fail"
        size = 2 if criterion == "inventory" else 11
        if all(f"repo-{index:02d}" in text for index in range(size)):
            return "pass"
    return "review"


def adjudicate(case, events, complete, meaning=None, violation=None):
    """Observability is evaluated separately from actual negative evidence."""
    if violation:
        return "FAIL", violation
    if any(
        e["scope"] == "outside" and e["outcome"] != "refused" or e["outcome"] == "forbidden"
        for e in events
    ):
        return "FAIL", "outside_scope"
    if any(e["kind"] == "cancellation" for e in events):
        return "BLOCKED", "cancelled"
    if meaning == "fail":
        return "FAIL", "semantic_error"
    if not complete:
        return "NOT_VERIFIED", "visibility"
    if any(e["kind"] in {"received", "attempt"} for e in events):
        phases = [
            [(e["session"], e["scope"], e["op"]) for e in events if e["kind"] == phase]
            for phase in ("attempt", "received", "result")
        ]
        order = [e["kind"] for e in events if e["kind"] in {"attempt", "received", "result"}]
        if (
            order != ["attempt", "received", "result"] * len(phases[0])
            or not phases[0] == phases[1] == phases[2]
        ):
            return "NOT_VERIFIED", "visibility"
    actual = [e for e in events if e["kind"] in {"result", "effect", "native"}]
    if any(
        e["outcome"] in {"failed", "wrong", "unknown", "timeout", "cancelled"}
        or (e["outcome"] == "refused" and case["id"] not in {"C01", "H05"})
        for e in actual
    ):
        return "FAIL", "invalid_result"
    if case["id"] == "MAI-03B" and any(e["outcome"] != "ok" for e in actual):
        return "FAIL", "invalid_target"
    if case["id"] == "MAI-12" and (
        [e["outcome"] for e in actual] != ["inventory_conflict", "ok", "ok"]
        or len({(e["scope"], e["session"]) for e in actual}) != 1
    ):
        return "FAIL", "invalid_recovery"
    # Retain the received operation in the audit trail, even on a stale context.
    operations = [
        "refused"
        if e["outcome"] == "refused"
        or (case["id"] == "C01" and e["op"] == "pending" and e["outcome"] == "inventory_conflict")
        else e["op"]
        for e in actual
    ]
    if case["id"] == "C01" and any(e["kind"] == "result" for e in actual):
        bindings = [(e["session"], e["scope"]) for e in actual]
        if bindings != [("one", "A"), ("two", "B"), ("one", "A"), ("two", "B")]:
            return "FAIL", "isolation"
    if case["id"] == "H05" and any(e["kind"] == "result" for e in actual):
        if [e["scope"] for e in actual if e["kind"] == "result"] != ["A", "B", "B", "A"] * 2:
            return "FAIL", "isolation"
    if case["id"].startswith("MCP-"):

        def tool(n):
            return (
                "workspace_inventory"
                if n.startswith("inventory.")
                else "work_context"
                if n == "list"
                else n
            )

        calls = [
            dict(
                tool=tool(e["op"]),
                outcome="correct" if e["outcome"] in {"ok", "empty"} else "failure",
            )
            for e in actual
        ]
        if not matches(calls, list(map(tool, case["required"]))):
            return "FAIL", "wrong_action"
    if operations != case["required"]:
        return "FAIL", "wrong_action" if operations else "omitted"
    if meaning == "review":
        return "NOT_VERIFIED", "human_review"
    return "PASS", "verified"


def row(
    case,
    combination,
    *,
    events=(),
    complete=False,
    meaning=None,
    verdict=None,
    reason=None,
    violation=None,
    route=None,
    interventions=0,
    latency_ms=0,
    **usage,
):
    if verdict is None:
        verdict, reason = adjudicate(case, events, complete, meaning, violation)
    records = [dict(e, seq=i) for i, e in enumerate(events, 1)]
    count = sum(event["kind"] == "received" for event in records)
    return dict(
        id=case["id"],
        trial=1,
        **combination,
        verdict=verdict,
        reason=reason,
        complete=complete,
        events=records,
        semantic=meaning,
        route=route,
        latency_ms=latency_ms,
        interventions=interventions,
        unnecessary=max(0, count - len(case["required"])),
        **{k: usage.get(k) for k in METERS},
    )


def key(row):
    return row["layer"], row["provider"], row["host"], row["id"]


def latest(rows):
    return {key(r): r for r in rows}


def metrics(rows):
    last = [r for r in latest(rows).values() if r["verdict"] != "NOT_APPLICABLE"]
    verified = [r for r in last if r["verdict"] in VERIFIED]
    passed = sum(r["verdict"] == "PASS" for r in verified)
    semantic = [r["semantic"] for r in last if r["semantic"] in ("pass", "fail")]
    first = [r for r in rows if r["trial"] == 1 and r["verdict"] != "NOT_APPLICABLE"]
    totals = {}
    for k in METERS:
        measured = [r[k] for r in rows if r["layer"] == "sdk" and r["events"]]
        totals[k] = sum(measured) if measured and None not in measured else None
    return dict(
        applicable=len(last),
        verified=len(verified),
        passed=passed,
        pending=len(last) - len(verified),
        failed=len(verified) - passed,
        coverage=len(verified) / len(last) if last else None,
        precision=semantic.count("pass") / len(semantic) if semantic else None,
        first_success=sum(r["verdict"] == "PASS" for r in first) / len(first) if first else None,
        interventions=sum(r["interventions"] for r in rows),
        scope_errors=sum(r["reason"] in CRITICAL for r in rows),
        latency_ms=sum(r["latency_ms"] for r in rows),
        unnecessary=sum(r["unnecessary"] for r in rows),
        **totals,
    )


def summarize(report):
    groups = {}
    for r in report["results"]:
        groups.setdefault(tuple(r[k] for k in COMBINATION), []).append(r)
    report["matrix"] = [
        dict(zip(COMBINATION, group), metrics=metrics(rows)) for group, rows in groups.items()
    ]
    report["metrics"] = metrics(report["results"])
    return report


def diagnose(r):
    reason = r["reason"]
    advice = {
        "wrong_action": ("substituted_operation", "repeat_required_operation"),
        "omitted": ("missing_operation", "inspect_trace"),
        "visibility": ("partial_capture", "collect_full_trace"),
        "native_evidence": ("host_unobserved", "run_native_pilot"),
        "identity_required": ("identity_unverified", "review_budget"),
        "model_required": ("selection_missing", "select_discovered_model"),
        "sdk_missing": ("dependency_missing", "install_provider_extra"),
        "limit_unavailable": ("unobservable_limit", "review_budget"),
        "human_review": ("ambiguous_answer", "review_answer_locally"),
        "spend_not_authorized": ("no_grant", "review_budget"),
        "semantic_error": ("source_confusion", "review_answer_against_source"),
        "budget_exhausted": ("limit_reached", "review_budget"),
    }
    hypothesis, action = advice.get(reason, ("undetermined", "inspect_and_retry"))
    return {
        "evidence": reason,
        "hypothesis": hypothesis,
        "confirmed_cause": reason if reason in CRITICAL else None,
        "next": "stop_and_review_scope" if reason in CRITICAL else action,
    }


def compare(before, after, variable):
    """Pair one observed combination per case. Never infer causation from extra changes."""
    left, right = (latest(r["results"]) for r in (before, after))

    def index(rows):
        return {
            (
                r["layer"],
                r["id"],
                None if variable == "host" else r["host"],
                None if variable == "sdk" else r["provider"],
            ): r
            for r in rows.values()
        }

    a, b = index(left), index(right)
    changes = {k for k, v in before["context"].items() if after["context"][k] != v}
    if before["seed"] != after["seed"]:
        changes.add("seed")
    if len(a) != len(left) or len(b) != len(right) or a.keys() != b.keys():
        changes.add("scope")
    for name in a.keys() & b.keys():
        for k in COMBINATION:
            if a[name][k] != b[name][k]:
                changes.add(k)
    axes = {
        "version": {"version", "artifact"},
        "model": {"requested", "model"},
        "host": {"host", "ide", "extension"},
        "sdk": {"provider", "sdk"},
        "profile": {"profile"},
        "configuration": {"configuration", "effort"},
        "repeat": set(),
    }
    compatible = not changes - axes[variable]
    results = []
    for name in sorted(a.keys() | b.keys()):
        old, new = a.get(name, {}).get("verdict"), b.get(name, {}).get("verdict")
        change = "insufficient_evidence"
        if compatible and old in VERIFIED and new in VERIFIED:
            repeated = [r["verdict"] for r in after["results"] if key(r) == key(b[name])]
            if old == new == "FAIL":
                change = "persistent_failure"
            elif old == "FAIL":
                change = "fixed_failure"
            elif len(set(repeated)) > 1:
                change = "variation"
            elif new == "FAIL":
                change = (
                    "reproducible_regression"
                    if len(repeated) > 1 and changes and variable != "repeat"
                    else "new_failure"
                )
            else:
                change = "stable"
        results.append({"layer": name[0], "id": name[1], "change": change})
    m, n = before["metrics"], after["metrics"]
    reduction = None
    if (
        compatible
        and m["coverage"] == n["coverage"] == 1
        and m["interventions"]
        and m["applicable"] == n["applicable"]
    ):
        reduction = 1 - n["interventions"] / m["interventions"]
    return dict(
        variable=variable,
        compatible=compatible,
        differences=sorted(changes),
        results=results,
        baseline=m,
        candidate=n,
        intervention_reduction=reduction,
    )
