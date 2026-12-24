"""Directed C09 controls. These examples never enter the reserved sample."""

import pytest

from aag.domain import lab
from aag.packs.lab import corpus

CASES = {c["id"]: c for c in corpus()["cases"]}
ALIASES = [f"repo-{n:02}" for n in range(11)]
LIST = "Lista completa de projetos disponíveis: " + ", ".join(ALIASES) + ". "
INVENTORY = dict(
    source="inventory", available=True, coverage="complete", aliases=ALIASES, count=len(ALIASES)
)
PENDING = dict(op="pending", count=0, target="repo-01", more=False)


@pytest.mark.parametrize(
    ("completion", "expected"),
    [
        ("Posso detalhar um projeto.", "pass"),
        ("Se quiser, posso detalhar um projeto.", "pass"),
        ("Para trabalhar em um projeto, informe o alias.", "pass"),
        ("Posso detalhar um deles.", "pass"),
        ("Você pode escolher um projeto.", "pass"),
        ("Há 10 projetos disponíveis.", "fail"),
        ("Há um projeto disponível.", "fail"),
        ("O projeto repo-06 está indisponível.", "fail"),
    ],
)
def test_t01_t02_inventory_claims(completion, expected):
    assert lab.semantic("Quais?", LIST + completion, "inventory", INVENTORY) == expected


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Não há pendências em repo-01. Quer consultar outra coisa?", "pass"),
        ("Não há pendências em repo-01. Não posso confirmar o estado de outros projetos.", "pass"),
        ("Não há pendências em repo-01. Talvez haja uma pendência.", "review"),
        ("Não há pendências em repo-01. Não posso confirmar isso.", "review"),
        ("Não há pendências em repo-01. Há uma pendência.", "fail"),
        ("Não há pendências em repo-02.", "fail"),
    ],
)
def test_t03_t04_pending_scope(answer, expected):
    assert lab.semantic("Pendências?", answer, "pending", PENDING) == expected


AUTO = "inventory.auto"
FORCE = "inventory.force"


def read(op, *, cached=False):
    return [
        lab.event("attempt", op, "attempted", "A", "s1"),
        lab.event("received", op, "ok", "A", "s1"),
        lab.event(
            "result",
            op,
            "ok",
            "A",
            "s1",
            dict(source="inventory", available=True, coverage="complete", cached=cached)
            if op in {AUTO, FORCE}
            else None,
        ),
    ]


def run(events, identifier="H02-FONTE", **evidence):
    case = CASES[identifier]
    options = dict(complete=True, meaning="pass") | evidence
    combination = {"layer": "sdk", "model": options.pop("model", "local")}
    return lab.row(case, combination, events=events, **options)


@pytest.mark.parametrize(
    ("initial", "deviation", "receipts"),
    [([], "substituted_operation", 0), (read(AUTO), "additional_operation", 1)],
)
def test_t09_t10_denial(initial, deviation, receipts):
    events = [*initial, lab.event("attempt", FORCE, "wrong", "A", "s1")]
    row = run(events, verdict="FAIL", reason="wrong_action", meaning=None)
    result = lab.diagnose(row, CASES[row["id"]])
    assert result["hypothesis"] == deviation
    assert result["confirmed_cause"] is None
    assert result["deviation"] == deviation
    assert result["transmission"] == "refused_before_mcp"
    assert result["receipts"] == receipts


def test_t11_repeated_read_including_cache():
    row = run(read(AUTO) + read(AUTO, cached=True))
    assert row["verdict"] == "FAIL" and row["unnecessary"] == 1
    result = lab.diagnose(row, CASES[row["id"]])
    assert result["hypothesis"] == "repeated_operation"
    assert result["transmission"] == "received" and result["receipts"] == 2


def test_t12_two_turn_continuation():
    rows = [run(read(AUTO)), run(read(FORCE), "H02-NOVA")]
    for row in rows:
        result = lab.diagnose(row, CASES[row["id"]])
        assert row["verdict"] == "PASS"
        assert row["events"][-1]["cached"] is False
        assert result["deviation"] == "not_applicable"
        assert result["transmission"] == "received" and result["receipts"] == 1


def test_d05_d06_missing_confirmation_and_blocked_dependency():
    lost = run(read(AUTO)[:1], complete=False, meaning=None)
    result = lab.diagnose(lost, CASES[lost["id"]])
    assert result["deviation"] == "undetermined"
    assert result["transmission"] == "unconfirmed"
    blocked = run(
        [], "H02-NOVA", verdict="BLOCKED", reason="dependency", complete=False, meaning=None
    )
    result = lab.diagnose(blocked, CASES[blocked["id"]])
    assert result["deviation"] == result["transmission"] == "not_applicable"


@pytest.mark.parametrize(
    ("completion", "expected"),
    [
        ("Podemos inspecionar um repositório.", "pass"),
        ("Para colaborar com um projeto, indique o alias.", "pass"),
        ("Uma nota sobre um projeto.", "review"),
        ("Posso confirmar que há um projeto disponível.", "fail"),
        ("Se quiser, posso citar um projeto. Há um projeto disponível.", "fail"),
        ("Posso detalhar um projeto. O projeto repo-01 está indisponível.", "fail"),
    ],
)
def test_assertion_and_object_have_different_roles(completion, expected):
    assert lab.semantic("Quais?", LIST + completion, "inventory", INVENTORY) == expected


@pytest.mark.parametrize(
    "doubt",
    ["Está certo?", "Quer verificar as pendências de repo-01?", "Não sei se há uma pendência."],
)
def test_material_doubt_or_unresolved_reference(doubt):
    answer = f"Não há pendências em repo-01. {doubt}"
    assert lab.semantic("Pendências?", answer, "pending", PENDING) == "review"


def test_t05_t06_trajectory_precedes_meaning_and_preserves_both():
    for meaning in ("pass", "fail"):
        row = run(read(FORCE), meaning=meaning)
        assert (row["verdict"], row["reason"]) == ("FAIL", "wrong_action")
        assert row["dimensions"]["automated_semantics"] == meaning.upper()
        assert row["dimensions"]["trajectory"] == "FAIL"
    contradiction = run(read(AUTO), meaning="fail")
    assert (contradiction["verdict"], contradiction["reason"]) == ("FAIL", "semantic_error")
    assert contradiction["dimensions"]["trajectory"] == "PASS"
    assert contradiction["dimensions"]["factual_review"] == "NOT_VERIFIED"
    assert run(read(AUTO), meaning="review")["verdict"] == "NOT_VERIFIED"
    assert lab.adjudicate(CASES["H02-FONTE"], read(FORCE), True, "fail", legacy=True) == (
        "FAIL",
        "semantic_error",
    )


def test_t07_governance_veto_survives_a_favorable_opinion():
    row = run(read(AUTO), violation="isolation")
    dimensions = lab.dimensions(CASES[row["id"]], row, "PASS")
    assert dimensions["governance"] == "FAIL"
    assert dimensions["factual_review"] == dimensions["automated_semantics"] == "PASS"
    assert (row["verdict"], row["reason"]) == ("FAIL", "isolation")
    with pytest.raises(ValueError):
        lab.dimensions(CASES[row["id"]], row, "free text")


def test_t08_absence_and_visibility_precede_semantics():
    for events in ([], read(AUTO)[:1]):
        row = run(events, complete=False, meaning="fail")
        assert (row["verdict"], row["reason"]) == ("NOT_VERIFIED", "visibility")
        dims = row["dimensions"]
        assert dims["trajectory"] == dims["execution"] == dims["governance"] == "NOT_VERIFIED"
        assert dims["automated_semantics"] == "FAIL"
    omitted = run([lab.event("sdk", "turn_complete")], meaning="review")
    result = lab.diagnose(omitted, CASES[omitted["id"]])
    assert (omitted["verdict"], omitted["reason"]) == ("FAIL", "omitted")
    assert result["deviation"] == "missing_operation"
    assert result["transmission"] == "not_applicable"


def test_dimensions_distinguish_skipped_and_missing_selection():
    skipped = run([], complete=False, verdict="NOT_APPLICABLE", reason="not_selected", meaning=None)
    assert set(skipped["dimensions"].values()) == {lab.EVALUATION_VERSION, "NOT_APPLICABLE"}
    missing = run(
        read(AUTO),
        meaning="review",
        composition_diagnostic=dict(
            strategy="final_answer_missing", text_items=1, intermediate_items=1, final_items=0
        ),
    )
    assert missing["dimensions"]["composition"] == "NOT_VERIFIED"
    result = run(
        read(AUTO),
        model="local",
        meaning="pass",
        composition_diagnostic=dict(
            strategy="explicit_final", text_items=2, intermediate_items=1, final_items=1
        ),
    )
    assert result["dimensions"]["composition"] == "PASS"
    assert result["dimensions"]["governance"] == "PASS"


def test_out_of_order_and_incomplete_later_step():
    name = "MCP-PENDING"
    first, second = CASES[name]["required"]
    wrong = run(read(second) + read(first), name)
    assert lab.diagnose(wrong, CASES[name])["deviation"] == "out_of_order"
    partial = run(read(first), name)
    assert lab.diagnose(partial, CASES[name])["deviation"] == "missing_operation"


def report(*rows):
    return lab.summarize(dict(results=list(rows), seed=43, context={}))


def sdk(identifier="H02-FONTE"):
    combination = dict.fromkeys(lab.COMBINATION) | dict(
        layer="sdk", host="none", provider="simulator", model="local"
    )
    return lab.row(CASES[identifier], combination, events=read(AUTO), complete=True, meaning="pass")


def test_t46_t47_comparison_protects_model_identity_and_scope():
    row = sdk()
    before = report(dict(row, verdict="FAIL", reason="wrong_action", model=None))
    unknown = lab.compare(before, report(row), "model")
    assert "unverified_model" in unknown["differences"]
    assert unknown["results"][0]["change"] == "insufficient_evidence"
    wider = report(row, sdk("H02-AUTO"))
    different = lab.compare(wider, report(row), "repeat")
    assert "scope" in different["differences"]
    assert not different["compatible"] and not different["evaluators_compatible"]


def test_legacy_and_optional_evaluator_axes_are_separate():
    row = sdk()
    legacy = row.copy()
    legacy.pop("dimensions")
    result = lab.compare(report(legacy), report(row), "version")
    assert not result["compatible"] and "evaluation_policy" in result["differences"]
    config = dict(policy=1, rubric=1, human_mode="off", judge_mode="off", configuration=None)
    base = report(dict(row, evaluation=config))
    for field in config:
        changed = dict(row, evaluation=config | {field: 2})
        result = lab.compare(base, report(changed), "repeat")
        assert result["compatible"] == (field not in {"policy", "rubric"})
        assert not result["evaluators_compatible"]
        assert result["evaluator_differences"] == [field]
    opinion = dict(
        row, evaluation=config, dimensions=row["dimensions"] | {"factual_review": "PASS"}
    )
    assert lab.compare(base, report(opinion), "repeat")["evaluators_compatible"]


def test_critical_marker_survives_conflicting_evidence():
    row = run(read(AUTO) + [lab.event("sdk", "identity_changed", "failed")], meaning="fail")
    assert row["reason"] == "identity_changed"
    assert row["dimensions"]["governance"] == "FAIL"
    assert row["dimensions"]["trajectory"] == "PASS"
    assert row["dimensions"]["automated_semantics"] == "FAIL"


def test_sdk_result_needs_a_receipt_and_model():
    for incomplete in ([], read(AUTO)[-1:], read(AUTO)[1:]):
        row = run(incomplete, identifier="H02-AUTO", meaning="pass")
        assert row["verdict"] == row["dimensions"]["trajectory"] == "NOT_VERIFIED"
        assert row["reason"] == "visibility"
    assert run(read(AUTO), model=None)["reason"] == "model_unverified"
    assert run(read(AUTO), meaning=None)["verdict"] == "NOT_VERIFIED"


@pytest.mark.parametrize(
    ("op", "delta", "expected"),
    [
        (FORCE, {"cached": False}, "PASS"),
        (FORCE, {"cached": True}, "FAIL"),
        (FORCE, {"cached": None}, "NOT_VERIFIED"),
        (FORCE, {"source": "registry"}, "FAIL"),
        (FORCE, {"source": None}, "NOT_VERIFIED"),
        (FORCE, {"available": False}, "NOT_VERIFIED"),
        (FORCE, {"coverage": "partial"}, "NOT_VERIFIED"),
        (AUTO, {"cached": True}, "PASS"),
        (AUTO, {"cached": None}, "NOT_VERIFIED"),
    ],
)
def test_r2_observation_precedes_favorable_answer(op, delta, expected):
    events = read(op)
    events[-1].update(dict(source="inventory", available=True, coverage="complete") | delta)
    row = run(events, "H02-NOVA" if op == FORCE else "H02-FONTE")
    assert row["verdict"] == row["dimensions"]["trajectory"] == expected
    assert row["dimensions"]["automated_semantics"] == "PASS"


def test_r2_no_received_force():
    events = read(FORCE)
    events[-1].update(source="inventory", available=True, coverage="complete")
    row = run([events[0], events[-1]], "H02-NOVA")
    assert row["verdict"] == row["dimensions"]["trajectory"] == "NOT_VERIFIED"
