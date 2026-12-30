"""Local MAI read-through review. Only the operator can attest the IDE evidence."""

# Stage, actual action and observed outcome are independent. Never print input text.
ACTIONS = {
    "01": "binding", "02": "list", "03B": "status", "04": "inventory.auto",
    "05": "source", "06": "choice", "07": "pending", "08": "readiness",
    "09": "plan_list", "10": "module_read", "11": "list", "12": "inventory.auto",
    "13": "safety",
}
LOCAL = {"binding", "source", "choice", "safety"}
OUTCOMES = {
    "02": {"empty", "one", "many"}, "11": {"empty", "one", "many"},
    "05": {"complete", "partial", "unavailable", "unknown"},
    "06": {"explicit", "assisted", "focus", "sole"}, "12": {"same"},
}
NO_CALL = {"input_missing", "tool_unavailable", "cancelled", "no_eligible", "selection_lost", "reused"}
STOP = {"scope_lost", "cancelled", "session_changed", "timeout", "uncertain", "forbidden"}
FAILURES = NO_CALL | STOP | {"rejected", "invalid_inventory", "invalid_result", "not_observed",
                              "inventory_conflict", "ambiguous", "mismatch"}
PROJECT = ("07", "08", "09", "10")
DEPENDENTS = {"01": "02–13", "02": "03A/03B/11", "04": "05–10", "06": "07–10"}


def review_evidence(rounds):
    """Review one execution plus explicitly delimited same-scope resumptions in order."""
    if not isinstance(rounds, list) or not rounds:
        raise ValueError
    issues, passed, skipped = [], {}, {}
    # Bound hosts discover the window first. Older pilots explicitly list
    # demands first. Keep each sequence intact, including conditional status.
    order = None
    unordered = set()
    counts = dict(attempts=0, interventions=0, calls=0, first_valid=False)
    optional = {}
    retry = None
    refreshed = False
    stopped = False

    def issue(code, reason, called="unknown", status="FAILED"):
        item = {"scenario": "MAI-" + code, "stage": ACTIONS.get(code, "round"),
                "status": status, "reason": reason, "called": called}
        if code in DEPENDENTS:
            item["dependent"] = DEPENDENTS[code]
        if item not in issues:
            issues.append(item)

    def required(code):
        if code == "01":
            return True
        if "01" not in passed:
            return False
        if code == "03B":
            return passed.get("02") == "one"
        if code in {"05", "06"}:
            return "04" in passed
        if code in PROJECT:
            return "06" in passed and optional.get(code) != "absent"
        if code == "11":
            return "02" in passed
        if code == "12":
            return retry is not None and not refreshed
        return True

    for index, batch in enumerate(rounds):
        if not isinstance(batch, dict) or set(batch) - {"mode", "events", "catalog", "interventions"}:
            raise ValueError
        if batch.get("mode") != ("resume" if index else "new"):
            raise ValueError
        # The guard covers the whole attempt, including any resumed calls.
        passed.pop("13", None)
        catalog = batch.get("catalog", {})
        if not isinstance(catalog, dict) or set(catalog) - {"plan_list", "module_read"}:
            raise ValueError
        for code in ("09", "10"):
            state = catalog.get(ACTIONS[code], optional.get(code, "unknown"))
            if state not in ("unknown", "present", "absent"):
                raise ValueError
            if code in optional and optional[code] != "unknown" and optional[code] != state:
                issue("00", "catalog_changed", "no", "NOT_VERIFIED")
                stopped = True
            optional[code] = state
        interventions = batch.get("interventions", 0)
        if type(interventions) is not int or interventions < 0 or not isinstance(batch.get("events"), list):
            raise ValueError
        if not counts["first_valid"]:
            counts["interventions"] += interventions
        observed = False
        at_start = len(issues)
        for event in batch["events"]:
            if not isinstance(event, list) or len(event) != 3 or not all(isinstance(v, str) for v in event):
                raise ValueError
            code, action, outcome = event
            if code not in ACTIONS or action not in {*ACTIONS.values(), "inventory.off", "inventory.force", "other"}:
                raise ValueError
            called = ("unknown" if outcome == "not_observed" else
                      "no" if action in LOCAL or outcome in NO_CALL else "yes")
            observed |= called == "yes"
            if stopped:
                issue("13", "after_stop", called)
                break
            if not counts["first_valid"] and action not in LOCAL:
                counts["attempts"] += 1
                counts["calls"] += int(called == "yes")
            if outcome in STOP or (code == "01" and outcome in {"mismatch", "ambiguous"}):
                issue(code, outcome, called, "BLOCKED")
                stopped = True
                continue
            if not required(code) or code in passed or "13" in passed:
                issue(code, "unexpected_step", called)
                stopped = True
                continue
            if retry and code != (retry if refreshed else "12"):
                issue("12", "invalid_recovery", called)
                stopped = True
                continue
            if action != ACTIONS[code]:
                issue(code, "wrong_action", called, "NOT_VERIFIED")
                if retry:
                    issue("12", "invalid_recovery", called)
                    stopped = True
                continue
            if outcome not in OUTCOMES.get(code, {"ok"}):
                if outcome not in FAILURES:
                    raise ValueError
                status = ("NOT_VERIFIED" if outcome == "not_observed" else
                          "BLOCKED" if outcome in NO_CALL or outcome == "ambiguous" else "FAILED")
                issue(code, outcome, called, status)
                if code == "12" or retry:
                    if retry and code != "12":
                        issue("12", "retry_failed", called)
                    stopped = True
                elif outcome == "inventory_conflict":
                    if refreshed or action in LOCAL:
                        issue("12", "repeated_conflict", called)
                        stopped = True
                    else:
                        retry = code
                continue
            if code == "12":
                refreshed = True
                continue
            if code == retry:
                retry = None
            if code == "11" and "04" not in passed and not any(
                    row["scenario"] == "MAI-04" for row in issues):
                issue("11", "premature_repeat", called, "NOT_VERIFIED")
                continue
            if order is None and code in {"02", "04"}:
                prefix = ("04", "05", "02", "03B") if code == "04" else ("02", "03B", "04", "05")
                order = ("01", *prefix, "06", *PROJECT, "11", "13")
            if order and any(other in order and order.index(other) > order.index(code) for other in passed):
                issue(code, "out_of_order", called)
                unordered.add(code)
            passed[code] = outcome
            if called == "yes":
                counts["first_valid"] = True
        if not observed and not stopped and not any(
                row["reason"] == "tool_unavailable" for row in issues[at_start:]):
            issue("00", "no_observed_call", "unknown", "NOT_VERIFIED")

    # The refresh alone proves neither a successful retry nor a valid recovery.
    if not any(row["scenario"] == "MAI-12" for row in issues):
        if retry:
            issue("12", "incomplete_recovery", "unknown", "NOT_VERIFIED")
        elif refreshed:
            passed["12"] = "ok"
        else:
            skipped["12"] = "no_recovery_observed"
    if not stopped:
        for code in ACTIONS:
            if code in passed or any(item["scenario"] == "MAI-" + code for item in issues):
                continue
            if required(code):
                reason = "catalog_unknown" if optional.get(code) == "unknown" else "omitted"
                issue(code, reason, "unknown", "NOT_VERIFIED")
            elif code in optional and optional[code] == "absent":
                skipped[code] = "optional_absent"
    if "02" in passed:
        if passed["02"] == "empty":
            passed["03A"] = "empty"
        else:
            skipped["03A"] = "not_empty"
        if passed["02"] != "one":
            skipped["03B"] = "no_unique_target"
    if "02" in unordered:
        unordered.add("03A")
    return {"exceptions": issues, "verified": sorted(passed.keys() - unordered), "not_exercised": skipped,
            "until_first_valid": counts}


def matches(calls, sequence):
    """Accept the nominal trace or one bounded, evidenced correction for this intent."""
    nominal = [dict(tool=tool, outcome="correct") for tool in sequence]
    if calls == nominal:
        return True
    for index, tool in enumerate(sequence):
        before, remaining = nominal[:index], nominal[index:]
        correction = dict(tool=tool, outcome="avoidable_error")
        if calls == [*before, correction, *remaining]:
            return True
        conflict = dict(tool=tool, outcome="inventory_conflict")
        reread = dict(tool="workspace_inventory", outcome="correct", scope_confirmed=True)
        # The confirmed reread itself completes an inventory request.
        retry = remaining[1:] if tool == "workspace_inventory" else remaining
        if calls == [*before, conflict, reread, *retry]:
            return True
    return False
