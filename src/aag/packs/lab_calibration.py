"""Directed, synthetic evaluation data. Kept out of all execution corpora."""

import json
from importlib.resources import files

from aag.packs.lab import corpus


def _facts(profile):
    if profile in {"inventory", "eleven", "refresh"}:
        count = 11 if profile == "eleven" else 2
        return dict(
            op="inventory.force" if profile == "refresh" else "inventory.auto",
            source="inventory",
            available=True,
            coverage="complete",
            cached=False,
            aliases=[f"repo-{i:02d}" for i in range(count)],
            count=count,
        )
    if profile in {"pending", "page", "item"}:
        return dict(
            op="pending",
            target="repo-01",
            count=int(profile != "pending"),
            more=profile == "page",
            references=[] if profile == "pending" else ["p1"],
        )
    if profile in {"none", "demands"}:
        refs = [] if profile == "none" else ["a1", "b2"]
        return dict(op="list", count=len(refs), more=False, references=refs)
    raise ValueError("Unknown sample profile")


def samples():
    """Join each versioned question with independent facts and directed answers."""
    cases = {c["id"]: c for c in corpus()["cases"]}
    source = files("aag.packs").joinpath("lab", "calibration.json")
    rows = []
    for group in json.loads(source.read_bytes()):
        case = cases[group["case"]]
        for key, stratum, expected, answer in group["examples"]:
            rows.append(
                dict(
                    id=key,
                    case=case["id"],
                    criterion=case["criteria"],
                    question=case["prompt"],
                    facts=dict(scope="A", outcome="ok", **_facts(group["profile"])),
                    split=group["split"],
                    family=group["family"],
                    stratum=stratum,
                    expected=expected,
                    answer=answer,
                )
            )
    return rows
