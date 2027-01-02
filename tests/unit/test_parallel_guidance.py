from aag.application.parallel import _guidance


def test_general_claim_guidance_distinguishes_work_reference_from_task_scope():
    target = {"next": "claim", "occupied": False, "expired": False}
    hint = _guidance(target, "implementer", False, "idle")["hint"]
    assert "current generation" in hint and "omit task_id" in hint
    assert "reference" in hint and "list" in hint and "create" in hint

    for activity in ("running", "needs_reconciliation"):
        assert "omit task_id" not in _guidance(target, "implementer", False, activity)["hint"]
    readonly = dict(target, next="read_only")
    assert "omit task_id" not in _guidance(readonly, "reviewer", False, "idle")["hint"]
