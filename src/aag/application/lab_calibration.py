"""Offline calibration and blind, independent labeling of the synthetic Lab sample."""

import secrets
from copy import deepcopy

from aag.domain import lab_calibration as calibration
from aag.domain.lab import EVALUATION_VERSION
from aag.domain.lab_review import POLICY, rubric, valid_human, valid_shadow
from aag.domain.lab_semantics import semantic


def _ask(evaluator, row):
    # Never pass the row itself. In particular, omit family, expected outcome and stratum.
    return evaluator(
        row["case"], row["question"], row["answer"], deepcopy(row["facts"]), rubric(row["case"])
    )


def _label(rows, header, human):
    labels = []
    stop = False
    for row in rows:
        if stop:
            result = dict(status="unavailable", decision=None, reason=None, duration_ms=0)
        else:
            try:
                result = _ask(human, row)
            except KeyboardInterrupt:
                result = dict(status="cancelled", decision=None, reason=None, duration_ms=0)
            if not valid_human(result):
                raise ValueError("Invalid human response")
            stop = result["status"] in ("cancelled", "expired", "unavailable")
        labels.append(dict(id=row["id"], **result))
    return dict(**header, origin="human", round=secrets.token_hex(16), labels=labels)


def _compare_shadow(rows, repeats, shadow):
    decisions, receipts = {}, []
    for row in rows:
        decisions[row["id"]] = []
        for n in range(repeats):
            try:
                result = _ask(shadow, row)
            except KeyboardInterrupt:
                result = shadow.empty("cancelled")
            if not valid_shadow(result):
                raise ValueError("Invalid shadow receipt")
            receipts.append(dict(id=row["id"], observation=n + 1, **result))
            decisions[row["id"]].append(result["decision"])
            # Repetition measures stability of successes. No automatic retry or fallback.
            if result["status"] in ("cancelled", "denied", "budget_exhausted"):
                return decisions, receipts
            if result["decision"] is None:
                break
    return decisions, receipts


def calibrate(
    samples,
    *,
    split="reserved",
    reference=None,
    second=None,
    resolution=None,
    candidate=None,
    human=None,
    shadow=None,
    repeats=1,
):
    """Default to a deterministic synthetic baseline. No campaign or provider required."""
    rows, header = calibration.select(samples, split)
    if type(repeats) is not int or not 1 <= repeats <= 5:
        raise ValueError("Expected one to five observations")
    batches = reference, second, resolution, candidate
    if human is not None:
        if repeats != 1 or shadow is not None or any(batch is not None for batch in batches):
            raise ValueError("Blind labeling must be isolated")
        return _label(rows, header, human)
    primary, other, tie_break, operator = calibration.read_batches(rows, header, *batches)
    labels, agreement = calibration.reconcile(rows, primary, other, tie_break)
    decisions = {"pass": "correct", "fail": "incorrect", "review": "inconclusive"}
    baseline = {
        row["id"]: [
            decisions[semantic(row["question"], row["answer"], row["criterion"], row["facts"])]
            for _ in range(repeats)
        ]
        for row in rows
    }
    human_votes = {key: [item["decision"]] for key, item in operator.items()}
    model, receipts = _compare_shadow(rows, repeats, shadow) if shadow is not None else ({}, [])

    def measure(observations):
        return calibration.metrics(rows, labels, observations, bool(primary))

    return dict(
        **header,
        policy=POLICY,
        rules_version=EVALUATION_VERSION,
        sample_size=len(rows),
        repeats=repeats,
        origin="human" if primary else "synthetic",
        human_reference="NOT_VERIFIED" if not primary or not labels else "declared",
        reference_count=len(labels),
        adjudication=agreement,
        rules=measure(baseline),
        human={**measure(human_votes), **calibration.operator_metrics(operator.values())}
        if operator
        else None,
        shadow={**measure(model), **calibration.shadow_metrics(receipts), "receipts": receipts}
        if shadow is not None
        else None,
        adoption="off",
    )
