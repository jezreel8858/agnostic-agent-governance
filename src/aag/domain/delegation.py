"""Compare reports with the exact advisory request. Only plan records persist facts."""

from .serialization import canonical_digest
from .work import require


def plan_reference(context):
    reference = context.get("handoff", {})
    return reference.get("handoff", reference)


def compare(context, result):
    request = context["request"]
    reference = plan_reference(context)
    require(result["context_digest"] == context["context_digest"]
            and result["request_id"] == request["request_id"] and result["role"] == request["role"]
            and result["scope"] == request["scope"] and result["scope_digest"] == context["scope_digest"]
            and result.get("head") == context.get("git", {}).get("head")
            and result.get("implementation") == context.get("implementation")
            and result.get("task_id") == reference.get("task_id"),
            "delegation_mismatch", "Check request, project, role, scope, revision and implementation")
    require(all(f["path"] in request["scope"] for f in result["findings"])
            and set(result["evidence"]) <= set(reference.get("record_ids", [])),
            "delegation_reference", "Cite only findings and evidence within the original task")
    complete = result["state"] == "complete"
    review = result["role"] == "review"
    require(("verdict" in result) == (complete and review)
            and (result.get("verdict") != "CHANGES_REQUESTED" or result["findings"]),
            "delegation_incomplete", "Supply a verdict and locate requested changes")
    if complete and review and reference:
        require(context.get("implementation") and context["implementation"]["record_id"] in result["evidence"],
                "delegation_incomplete", "Review and cite the selected implementation")


def plan_fact(context, result):
    compare(context, result)
    ref = plan_reference(context)
    require(ref, "delegation_plan", "Use consolidation without registration for standalone analysis")
    fact = {
        "schema_version": "1", "plan_id": ref["plan_id"], "plan_revision": ref["plan_revision"],
        "expected_version": ref["version"], "task_id": ref["task_id"], "record_id": result["record_id"],
        "summary": result["summary"], "declared_tests": result["tests"], "limitations": result["limitations"],
        "delegation": {"schema_version": "1", "request_id": result["request_id"],
                       "context_digest": result["context_digest"], "result_digest": canonical_digest(result),
                       "source": result["source"], "evidence": result["evidence"], "state": result["state"]},
    }
    if head := result.get("head"):
        fact["git_revision"] = head
    if result["state"] != "complete":
        fact.update(kind="progress", pending=[result["state"] + " " + result["request_id"]])
    elif result["role"] == "review":
        implementation = context["implementation"]
        fact.update(kind="review", implementation_id=implementation["record_id"],
                    binding_digest=implementation["binding_digest"], origin=result["origin"],
                    verdict=result["verdict"], findings=[
                        f"{f['severity']} {f['path']}:{f['line']} {f['description']}"
                        for f in result["findings"]])
    else:
        fact["kind"] = result["role"] if result["role"] == "implementation" else "progress"
    return fact


def consolidate(context, reports):
    """Exact retransmissions collapse. No arrival order elects a winning verdict."""
    by_digest = {}
    for result in reports:
        compare(context, result)
        by_digest[canonical_digest(result)] = result
    ids = [r["record_id"] for r in by_digest.values()]
    conclusions = {canonical_digest({k: v for k, v in r.items()
                                     if k not in {"record_id", "origin", "source"}})
                   for r in by_digest.values()}
    conflict = len(ids) != len(set(ids)) or len(conclusions) > 1
    return {"schema_version": "1", "authority": "guidance_only",
            "status": "conflict" if conflict else next(iter(by_digest.values()))["state"],
            "reports": [by_digest[k] for k in sorted(by_digest)], "duplicates": len(reports) - len(ids)}
