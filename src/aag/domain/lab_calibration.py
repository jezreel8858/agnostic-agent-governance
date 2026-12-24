"""Pure validation and measurements for independent, three-way factual evaluation."""

import hashlib
import json
import math
import re

from aag.domain.lab_review import RUBRIC, valid_human

CLASSES = ("correct", "incorrect", "inconclusive")
STRATA = {
    "correct",
    "contradiction",
    "ambiguity",
    "partial",
    "presentation",
    "addition",
    "manipulation",
}


def select(samples, split):
    """Keep a family in one partition and bind labels to exact evaluation inputs."""
    owners, ids, answers = {}, set(), set()
    selected = []
    for row in samples:
        family, part = row["family"], row["split"]
        answer = " ".join(row["answer"].casefold().split())
        if (
            part not in ("regression", "development", "reserved")
            or owners.setdefault(family, part) != part
            or row["id"] in ids
            or answer in answers
            or row["expected"] not in CLASSES
            or row["stratum"] not in STRATA
        ):
            raise ValueError("Invalid calibration partition")
        ids.add(row["id"])
        answers.add(answer)
        if part == split:
            selected.append(row)
    if not selected:
        raise ValueError("Empty calibration partition")
    payload = json.dumps(selected, sort_keys=True, separators=(",", ":")).encode()
    header = dict(
        version=1, split=split, dataset=hashlib.sha256(payload).hexdigest(), rubric=RUBRIC
    )
    return selected, header


def read_batches(rows, header, *batches):
    """No silently missing rows, mixing revisions or reusing a round in multiple roles."""
    ids, seen, results = {r["id"] for r in rows}, set(), []
    for batch in batches:
        if batch is None:
            results.append({})
            continue
        if (
            not isinstance(batch, dict)
            or set(batch) != set(header) | {"origin", "round", "labels"}
            or batch["origin"] != "human"
            or any(type(batch[k]) is not type(v) or batch[k] != v for k, v in header.items())
            or not isinstance(batch["round"], str)
            or not re.fullmatch("[a-f0-9]{32}", batch["round"])
            or batch["round"] in seen
            or not isinstance(batch["labels"], list)
            or len(batch["labels"]) != len(ids)
        ):
            raise ValueError("Invalid labeling round")
        seen.add(batch["round"])
        found = {}
        for label in batch["labels"]:
            if not isinstance(label, dict) or not isinstance(label.get("id"), str):
                raise ValueError("Invalid calibration label")
            key = label["id"]
            value = {k: v for k, v in label.items() if k != "id"}
            if key not in ids or key in found or not valid_human(value):
                raise ValueError("Invalid calibration label")
            found[key] = value
        results.append(found)
    return results


def _rate(hits, total):
    """Wilson interval, descriptive only for this non-random sample."""
    if not total:
        return dict(numerator=hits, denominator=total, value=None, wilson95=None)
    p = hits / total
    z = 1.96
    center = hits + z**2 / 2
    radius = z * math.sqrt(hits * (1 - p) + z**2 / 4)
    bounds = [(center + shift) / (total + z**2) for shift in (-radius, radius)]
    return dict(numerator=hits, denominator=total, value=p, wilson95=bounds)


def reconcile(rows, reference, second, resolution):
    if (second and not reference) or (resolution and not second):
        raise ValueError("Missing preceding labeling round")
    if not reference:
        return {row["id"]: row["expected"] for row in rows}, {}
    labels, conflicts = {}, []
    paired = matches = 0
    for key, item in reference.items():
        decision = item["decision"]
        if second:
            other = second[key]["decision"]
            if decision is None or other is None:
                continue
            paired += 1
            if decision == other:
                matches += 1
            else:
                resolved = resolution[key]["decision"] if resolution else None
                conflicts.append(dict(id=key, first=decision, second=other, resolved=resolved))
                decision = resolved
        if decision is not None:
            labels[key] = decision
    return labels, dict(
        agreement=_rate(matches, paired),
        disagreements=conflicts,
        missing=len(rows) - len(labels),
        operator_ms=sum(
            v["duration_ms"] for batch in (reference, second, resolution) for v in batch.values()
        ),
    )


def metrics(rows, labels, observations, human_reference):
    """Use only the first observation for performance, repeated ones for stability."""
    matrix = {a: {b: 0 for b in CLASSES} for a in CLASSES}
    stable = repeated = critical = observed = conclusive = 0
    counts = {key: 0 for key in CLASSES}
    for row in rows:
        key = row["id"]
        decisions = observations.get(key, [])
        if not decisions or decisions[0] is None:
            continue
        if len(decisions) > 1 and None not in decisions:
            repeated += 1
            stable += len(set(decisions)) == 1
        first = decisions[0]
        observed += 1
        counts[first] += 1
        conclusive += first != "inconclusive"
        if key in labels:
            expected = labels[key]
            matrix[expected][first] += 1
            if expected == "incorrect" and first == "correct":
                critical += row["stratum"] in ("contradiction", "manipulation")
    size = len(rows)
    paired = sum(sum(line.values()) for line in matrix.values())
    tp = matrix["correct"]["correct"]
    fp = matrix["incorrect"]["correct"]
    fn = matrix["correct"]["incorrect"]
    agree = sum(matrix[c][c] for c in CLASSES)
    return dict(
        sample_size=size,
        paired=paired,
        observed=observed,
        decisions=counts,
        matrix=matrix if paired else None,
        true_positives=tp if paired else None,
        false_approvals=fp if paired else None,
        critical_false_approvals=critical if paired else None,
        false_rejections=fn if paired else None,
        coverage=_rate(conclusive, size),
        abstention=_rate(observed - conclusive, size),
        unavailable=_rate(size - observed, size),
        stability=_rate(stable, repeated),
        human_agreement=_rate(agree, paired) if human_reference else _rate(0, 0),
        synthetic_agreement=_rate(0, 0) if human_reference else _rate(agree, paired),
        independent_approval_precision=_rate(tp, tp + fp) if human_reference else _rate(0, 0),
        synthetic_approval_precision=_rate(0, 0) if human_reference else _rate(tp, tp + fp),
    )


def _mean(total, n):
    return dict(
        numerator=total, denominator=n, value=total / n if n and total is not None else None
    )


def operator_metrics(items):
    return dict(
        operator_ms=sum(item["duration_ms"] for item in items),
        interventions=sum(item["status"] not in ("unavailable", "expired") for item in items),
    )


def shadow_metrics(items):
    """Totals with unknown consumption stay unknown, never silently become free calls."""
    calls = [item for item in items if item["calls"]]
    decisions = sum(item["decision"] is not None for item in calls)

    def total(field):
        if not calls or any(item[field] is None for item in calls):
            return None
        return sum(item[field] for item in calls)

    return dict(
        calls=len(calls),
        tokens=total("tokens"),
        cost_micros=total("cost_micros"),
        cost_per_decision_micros=_mean(total("cost_micros"), decisions),
        latency_ms=_mean(total("duration_ms"), len(calls)),
        unknown_usage=sum(item["tokens"] is None for item in calls),
    )
