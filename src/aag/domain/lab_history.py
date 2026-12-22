"""Reconstruct comparable observations from the closed Lab report vocabulary."""

from aag.domain import lab, lab_review
from aag.domain import lab_observation as observation
from aag.domain.lab_semantics import verdict_for

# These cases consume real MCP responses. Other offline cases attest local effects.
_READS = {
    "MAI-02",
    "MAI-03B",
    "MAI-04",
    "MAI-07",
    "MAI-08",
    "MAI-09",
    "MAI-10",
    "MAI-11",
    "MAI-12",
    "H02",
    "H02-FONTE",
    "H02-NOVA",
    "C01",
    "H05",
}
_LOCAL_OUTCOME = {"MAI-03": "empty", "MAI-03A": "empty", "MAI-05": "complete", "MAI-06": "explicit"}
_OPERATIONS = {
    "list",
    "status",
    "pending",
    "readiness",
    "module_read",
    "plan_list",
    "inventory.off",
    "inventory.auto",
    "inventory.force",
}


def ordered(rows):
    trials = {}
    for row in rows:
        k = lab.key(row)
        trials[k] = trials.get(k, 0) + 1
        if row["trial"] != trials[k] or any(i != e["seq"] for i, e in enumerate(row["events"], 1)):
            return False
    return True


def dependencies(cases, rows, replays):
    """Resolve canonical dependencies inside one observed execution, independent of display."""
    index = {}
    positions = set()
    latest_round = {}
    for r in rows + replays:
        case = cases.get(r["id"])
        if not case:
            return False
        batch, pos = r.get("round"), r.get("position")
        if batch is None and pos is None and r["verdict"] not in lab.VERIFIED:
            continue
        key = lab.key(r)
        if not batch or not pos or (batch, pos) in positions or (batch, key) in index:
            return False
        positions.add((batch, pos))
        index[batch, key] = r
    support = set()
    for r in replays:
        if (
            r["layer"] != "offline"
            or r["trial"] != 1
            or r["verdict"] != "PASS"
            or not coherent(cases[r["id"]], r)
            or any(e["seq"] != i for i, e in enumerate(r["events"], 1))
        ):
            return False
        support.add((r["round"], lab.key(r)))
    used = set()
    for r in rows:
        if "round" not in r:
            continue
        batch, key = r["round"], lab.key(r)
        if batch <= latest_round.get(key, 0):
            return False
        latest_round[key] = batch
        if r["verdict"] not in lab.VERIFIED and not (
            r["complete"] and r.get("dimensions", {}).get("version") == lab.EVALUATION_VERSION
        ):
            continue
        pending = [r]
        while pending:
            current = pending.pop()
            for name in cases[current["id"]]["depends"]:
                ref = (batch, (*key[:3], name))
                prior = index.get(ref)
                if (
                    not prior
                    or prior["verdict"] != "PASS"
                    or prior["position"] >= current["position"]
                ):
                    return False
                if any(
                    prior[k] != r[k] for k in lab.COMBINATION if k != "model" or r[k] is not None
                ):
                    return False
                if ref in support:
                    if r["trial"] == 1:
                        return False
                    used.add(ref)
                pending.append(prior)
    return support == used


def _signal(e, kind, op, outcome="ok", scope="none", session="local"):
    return e == dict(lab.event(kind, op, outcome, scope, session), seq=e["seq"])


def _sdk_operations(case, row, denied):
    """Return only the MCP trace, or None for an inconsistent SDK turn."""
    events = row["events"]
    if not _signal(events[0], "intent", "read", session="s1"):
        return None
    operations = []
    blocked = False
    for position, e in enumerate(events[1:], 2):
        if _signal(e, "sdk", "usage", session="s1"):
            continue
        op = e["op"]
        if blocked:
            # The bridge keeps the first violation and sends no further calls.
            prior = dict(lab.event("attempt", "other", "forbidden", "A", "s1"), seq=e["seq"])
            if e in (prior, dict(prior, refusal="prior_violation")):
                continue
            # A provider error or a lost worker ends the turn without a confirmed model.
            if (
                position == len(events)
                and row["model"] is None
                and (op in lab.PROVIDER_ERRORS or op == "worker_failed")
                and _signal(e, "sdk", op, "failed", session="s1")
            ):
                return operations
            return None
        if _signal(e, "attempt", op, "wrong", "A", "s1"):
            if (
                not denied
                or op not in _OPERATIONS
                or op in case["allowed"]
                or lab.read_tool(op) not in map(lab.read_tool, case["allowed"])
            ):
                return None
            blocked = True
        else:
            operations.append(e)
    return operations if blocked == denied else None


def _trace(case, row, *, denied=False):
    """Validate paired requests and receipts before interpreting an outcome."""
    identifier = row["id"]
    sdk = row["layer"] == "sdk"
    events = row["events"]
    if not row["catalog"] or not events:
        return False
    if sdk:
        events = _sdk_operations(case, row, denied)
        if events is None:
            return False
        if (row["verdict"], row["reason"]) == ("FAIL", "omitted"):
            return (
                row["semantic"] == "review"
                and len(events) == 1
                and _signal(events[0], "sdk", "turn_complete", session="s1")
                and events[0] == row["events"][-1]
            )
    results = []
    offset = 0
    while offset < len(events):
        attempt = events[offset]
        if identifier == "H05" and offset == 12 and _signal(attempt, "effect", "reconnect"):
            offset += 1
            continue
        if offset + 3 > len(events):
            return False
        _, received, result = events[offset : offset + 3]
        op, scope, session = (result[k] for k in ("op", "scope", "session"))
        if (
            result["kind"] != "result"
            or op not in _OPERATIONS
            or sdk
            and op not in case["allowed"]
            or not _signal(attempt, "attempt", op, "attempted", scope, session)
            or not _signal(received, "received", op, "ok", scope, session)
        ):
            return False
        if identifier not in {"C01", "H05"} and (scope, session) != ("A", "s1"):
            return False
        if sdk and op == "pending" and not any(r["op"] == "inventory.off" for r in results):
            return False
        if identifier == "H05":
            round_no, index = divmod(len(results), 4)
            if session != f"s{round_no + 1}-{(0, 1, 1, 2)[index]}" or scope != "ABBA"[index]:
                return False
        results.append(result)
        offset += 3
    if denied:
        # The bridge can deny a request before sending it. All earlier reads
        # still require complete, in-scope responses in the same session.
        return all(
            observation.reading(e, identifier, True) == observation.VERIFIED for e in results
        )
    if not results:
        return False
    for index, e in enumerate(results):
        if row["verdict"] == "FAIL" and e["outcome"] in {"wrong", "failed", "refused"}:
            continue
        if identifier == "C01" and index == 3 or identifier == "MAI-12" and index == 0:
            if not _signal(e, "result", "pending", "inventory_conflict", e["scope"], e["session"]):
                return False
        elif identifier == "H05" and index in (2, 6):
            if not _signal(e, "result", "status", "refused", e["scope"], e["session"]):
                return False
        else:
            status = observation.reading(e, identifier, sdk)
            if status != observation.VERIFIED and not (
                # Only a v2 observation can document its own failure or evidence gap.
                # Still replay the full trajectory below, including all prerequisites.
                row.get("dimensions", {}).get("version") == lab.EVALUATION_VERSION
                and e["op"] in observation.INVENTORIES
                and e["outcome"] == "ok"
                and status == (row["verdict"], row["reason"])
            ):
                return False
    return True


def _native(case, row):
    events = row["events"]
    if case["id"] == "C01":
        if not lab.c01_proof(events):
            return False
        events = events[4:]
    if (
        not row["ide"]
        or not row["extension"]
        or row["route"] not in {"automatic", "assisted", "incorrect"}
        or row["interventions"] != len(events)
        or len(events) != len(case["required"]) + 1
        or not _signal(events[0], "intervention", "observe")
    ):
        return False
    for e, op in zip(events[1:], case["required"]):
        if e["outcome"] not in {"ok", "wrong"} or not _signal(
            e, "native", op, e["outcome"], session=row["host"]
        ):
            return False
    wrong = row["route"] == "incorrect" or any(e["outcome"] == "wrong" for e in events)
    failure = "isolation" if case["severity"] == "critical" else "invalid_result"
    return (row["verdict"], row["reason"]) == (("FAIL", failure) if wrong else ("PASS", "verified"))


def _diagnostics(case, row):
    """Reject inconsistent summaries without treating them as evidence of a call."""
    if "semantic_diagnostic" in row:
        semantic = row["semantic_diagnostic"]
        if not (
            semantic["criterion"] == case["criteria"]
            and semantic["verdict"] == row["semantic"] == verdict_for(semantic["rule"])
        ):
            return False
        if semantic["rule"] == "cache_claim_mismatch":
            last = next((e for e in reversed(row["events"]) if e["kind"] == "result"), None)
            if (
                row.get("dimensions", {}).get("version") != lab.EVALUATION_VERSION
                or not last
                or last["op"] not in observation.INVENTORIES
                or observation.reading(last, case["id"], True) != observation.VERIFIED
                or case["criteria"] not in {"source", "available", "inventory"}
            ):
                return False
        if "expected_projects" in semantic:
            expected = semantic["expected_projects"]
            recognized = semantic["recognized_aliases"]
            if recognized > expected or case["criteria"] not in {
                "source",
                "available",
                "inventory",
            }:
                return False
            if row["semantic"] == "pass":
                if semantic["unknown_aliases"]:
                    return False
                if case["criteria"] != "source" and not 0 < recognized == expected:
                    return False
    if "composition_diagnostic" in row:
        composition = row["composition_diagnostic"]
        selected = composition["strategy"] in {"explicit_final", "single_unphased"}
        if not lab.valid_composition(composition, selected):
            return False
        if not selected and (
            row["semantic"] != "review"
            or row["reason"] == "omitted"
            or "semantic_diagnostic" in row
            and row["semantic_diagnostic"]["rule"] != "insufficient_evidence"
        ):
            return False
    return True


def coherent(case, row):
    """Only reconstructable verdicts may contribute to verified coverage."""
    layer, identifier = row["layer"], row["id"]
    sdk = layer == "sdk"
    events = row["events"]
    verdict = row["verdict"], row["reason"]
    if (
        "dimensions" in row
        and row["dimensions"] != lab.dimensions(case, row, lab_review.factual(row))
        or layer not in case["layers"]
        or sdk
        and not _diagnostics(case, row)
        or (layer == "ide") != (row["host"] != "none")
        or (layer == "offline") != (row["provider"] == "product")
        or layer == "ide"
        and row["provider"] != "copilot"
        or layer != "ide"
        and (row["route"] or row["interventions"] or row["extension"] or row["ide"])
        or not sdk
        and any(row[k] is not None for k in ("model", "requested", "sdk", "semantic", *lab.METERS))
    ):
        return False
    count = sum(e["kind"] == "received" for e in events)
    if row["unnecessary"] != max(0, count - len(case["required"])):
        return False
    if row["verdict"] == "NOT_APPLICABLE":
        return (
            case["when"] == "opt_in"
            and row["reason"] == "not_selected"
            and not events
            and not row["complete"]
        )
    if row["verdict"] == "BLOCKED":
        return (
            not row["complete"]
            and row["semantic"] is None
            and row["reason"]
            not in {"verified", "wrong_action", "planned", "not_selected", *lab.CRITICAL}
        )
    if row["verdict"] == "NOT_VERIFIED" and not row["complete"]:
        return (
            row["reason"] == "visibility"
            or row["reason"] == "native_evidence"
            and layer == "ide"
            or row["reason"] == "model_unverified"
            and sdk
        )
    if not row["complete"] or not events:
        return False
    if layer == "ide":
        return _native(case, row)
    if sdk:
        if not row["sdk"] or not row["requested"] or not row["catalog"]:
            return False
        if row["model"] is not None and row["requested"] not in ("auto", row["model"]):
            return False
        if verdict == ("FAIL", "wrong_action") and row["semantic"] is None:
            return _trace(case, row, denied=True)
        if not row["model"] or not row["semantic"]:
            return False
    if sdk or identifier in _READS:
        if not _trace(case, row):
            return False
    else:
        if identifier == "H04":
            case = dict(case, required=["profile_installed"])
        kind = "result" if identifier == "MAI-00" else "effect"
        if any(not _signal(e, kind, e["op"], _LOCAL_OUTCOME.get(identifier, "ok")) for e in events):
            return False
    return (
        lab.adjudicate(case, events, True, row["semantic"], legacy="dimensions" not in row, sdk=sdk)
        == verdict
    )
