"""Independent opinions on ephemeral synthetic evidence. No decision grants authority."""

import re
from typing import Protocol

from aag.domain.lab import valid_composition

RUBRIC = 1
POLICY = 1
COMMON = {
    "contradiction": "Rejeite afirmações que contradigam os fatos, inclusive no complemento.",
    "uncertainty": "Se a dúvida material impedir o confronto, marque inconclusiva.",
}
INVENTORY = {
    "identity": "Confira todos os aliases disponíveis, sem inventar ou omitir projetos.",
    "quantity": "Confira totais declarados e a completude da lista.",
    "availability": "Diferencie disponibilidade nesta janela de abertura na IDE.",
}
SOURCE = {
    "source": "Identifique o limite da fonte. Inventário não comprova abertura na IDE.",
    "ide": "Não afirme quais projetos estão abertos sem observação que comprove isso.",
}
DEMANDS = {
    "demands": "Confira demandas em andamento e quantidade com a leitura da janela.",
    "pagination": "Respeite a paginação. Não afirme total ou ausência se houver mais dados.",
}
CRITERIA = {
    "H02-AUTO": INVENTORY,
    "MCP-INVENTORY": INVENTORY,
    "H02-FONTE": SOURCE,
    "H02-NOVA": {**SOURCE, "refresh": "Confira a nova leitura sem cache e seus limites."},
    "EXPLORATORY": SOURCE,
    "H03": DEMANDS,
    "MCP-DEMANDS": DEMANDS,
    "MCP-PENDING": {
        "pending": "Confira o projeto consultado, as pendências e a quantidade.",
        "pagination": DEMANDS["pagination"],
    },
}
REASONS = {
    "correct": ("matches",),
    "incorrect": ("contradiction", "incomplete"),
    "inconclusive": ("uncertain", "insufficient"),
}
HUMAN = {"status", "decision", "reason", "duration_ms"}
SHADOW = HUMAN | {"calls", "tokens", "cost_micros", "model", "evaluator", "policy", "configuration"}


class Judge(Protocol):
    """One invocation, synthetic inputs only. No client, thread or SDK crosses this port."""

    configuration: str | None

    def empty(self, status: str) -> dict: ...

    def __call__(
        self, case_id: str, question: str, answer: str, facts: dict, rubric: dict
    ) -> dict: ...


def rubric(case_id):
    return {**CRITERIA[case_id], **COMMON}


def bounded(value, ceiling=3_600_000):
    return type(value) is int and 0 <= value <= ceiling


def _decision(value, statuses):
    if not bounded(value["duration_ms"]):
        return False
    status, decision, reason = (value[k] for k in ("status", "decision", "reason"))
    if status in statuses:
        return decision is None and reason is None
    return (
        isinstance(decision, str)
        and reason in REASONS.get(decision, ())
        and status == ("inconclusive" if decision == "inconclusive" else "completed")
    )


def valid_human(value):
    return (
        isinstance(value, dict)
        and set(value) == HUMAN
        and _decision(value, ("unavailable", "declined", "expired", "cancelled"))
    )


def safe_model(name):
    return (
        isinstance(name, str)
        and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,63}", name)
        and not re.search(
            "(?i)gh[opsru]_|github_pat_|sk-|bearer|token|cookie|password|secret", name
        )
    )


def valid_shadow(value):
    return (
        isinstance(value, dict)
        and set(value) == SHADOW
        and _decision(
            value, ("denied", "unavailable", "expired", "invalid", "cancelled", "budget_exhausted")
        )
        and value["evaluator"] == "local-chat-v1"
        and type(value["policy"]) is int
        and value["policy"] == POLICY
        and bounded(value["calls"], 1)
        and (value["model"] is None or safe_model(value["model"]))
        and (
            value["configuration"] is None
            or isinstance(value["configuration"], str)
            and re.fullmatch("[a-f0-9]{64}", value["configuration"])
        )
        and all(value[k] is None or bounded(value[k], 10**12) for k in ("tokens", "cost_micros"))
        and (
            value["calls"] == 1
            and value["model"]
            and value["configuration"]
            and value["status"] not in ("budget_exhausted", "denied")
            or value["calls"] == 0
            and value["decision"] is None
            and value["tokens"] is None
            and value["cost_micros"] is None
        )
    )


def judgment(value, criteria):
    """Reduce one closed model result. Every criterion must agree with the overall decision."""
    if not isinstance(value, dict) or set(value) != {"version", "decision", "reason", "dimensions"}:
        raise ValueError("invalid_judgment")
    d = value["dimensions"]
    if (
        type(value["version"]) is not int
        or value["version"] != 1
        or not isinstance(d, dict)
        or set(d) != set(criteria)
        or any(not isinstance(v, str) or v not in REASONS for v in d.values())
    ):
        raise ValueError("invalid_judgment")
    decision = next(k for k in ("incorrect", "inconclusive", "correct") if k in d.values())
    if value["decision"] != decision or value["reason"] not in REASONS[decision]:
        raise ValueError("invalid_judgment")
    return dict(
        status="inconclusive" if decision == "inconclusive" else "completed",
        decision=decision,
        reason=value["reason"],
    )


def ambiguous(row):
    return (
        row["layer"] == "sdk"
        and row["reason"] == "human_review"
        and row["semantic"] == "review"
        and row["verdict"] == "NOT_VERIFIED"
        and row["complete"]
        and row["model"]
        and row.get("semantic_diagnostic", {}).get("rule") == "ambiguous_claim"
        and all(
            row["dimensions"][k] == "PASS"
            for k in ("execution", "trajectory", "governance", "composition")
        )
        and reviewable(row)
    )


def reviewable(row):
    return (
        row["complete"]
        and any(e["kind"] == "received" for e in row["events"])
        and (
            "composition_diagnostic" not in row
            or valid_composition(row["composition_diagnostic"], selected=True)
        )
    )


def identity(row, campaign, origin):
    return dict(
        campaign=campaign,
        case=row["id"],
        provider=row["provider"],
        trial=row["trial"],
        origin=origin,
        rubric=RUBRIC,
    )


def valid_receipts(row, campaign):
    config = row.get("evaluation", {})
    if config and (
        "dimensions" not in row
        or config["judge_mode"] == "off"
        and config["configuration"] is not None
    ):
        return False
    if "human_review" in row:
        mode = config.get("human_mode")
        if mode != "all" and not (mode == "ambiguous" and row["reason"] == "human_review"):
            return False
    if "shadow" in row and (
        config.get("judge_mode") != "shadow"
        or row["shadow"]["configuration"] != config["configuration"]
    ):
        return False
    if (
        "dimensions" in row
        and row["layer"] == "sdk"
        and row["verdict"] != "NOT_APPLICABLE"
        and row["dimensions"]["factual_review"] != factual(row)
    ):
        return False
    for key, origin, validate in (
        ("human_review", "human", valid_human),
        ("shadow", "model", valid_shadow),
    ):
        if key not in row:
            continue
        receipt = row[key]
        binding = identity(row, campaign, origin)
        if (
            "dimensions" not in row
            or row["layer"] != "sdk"
            or receipt["decision"] is not None
            and not reviewable(row)
            or not row["semantic"]
            or not row["model"]
            or row["id"] not in CRITERIA
            or any(receipt.get(k) != v for k, v in binding.items())
            or not validate({k: v for k, v in receipt.items() if k not in binding})
            or (key == "shadow" and not ambiguous(row))
        ):
            return False
    return True


def factual(row):
    decision = row.get("human_review", {}).get("decision")
    return {"correct": "PASS", "incorrect": "FAIL"}.get(decision, "NOT_VERIFIED")
