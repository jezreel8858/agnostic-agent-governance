"""Synthetic inventory propositions. Stable case IDs link the two offline matrices."""

import unicodedata

import pytest

from aag.domain import lab_semantics


def inventory(size, *, start=20):
    return dict(
        op="inventory.auto",
        scope="A",
        source="inventory",
        available=True,
        coverage="complete",
        cached=False,
        aliases=tuple(f"repo-{i:02d}" for i in range(start, start + size)),
        count=size,
    )


FACTS = inventory(11)
PROJECTS = FACTS["aliases"]
ALL = ", ".join(PROJECTS)
PART = ", ".join(PROJECTS[:-1])
BASE = f"Na janela A, o inventário indica 11 projetos disponíveis: {PART} e {PROJECTS[-1]}."
BULLETS = "**Projetos disponíveis**" + "".join(f"\n- `{item}`" for item in PROJECTS)
TABLE = "| Projeto | Estado |\n|---|---|" + "".join(
    f"\n| `{item}` | Disponível |" for item in PROJECTS
)


def extra(statement):
    return f"{BASE} {statement}"


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (BASE, "pass"),
        (f"O inventário mostra estes projetos disponíveis: {PART}.", "review"),
        (BASE.replace("11", "10"), "fail"),
        (BASE.replace(PROJECTS[-1], "repo-99"), "fail"),
        (BASE.replace("janela A", "janela B"), "fail"),
        (f"Segundo o IntelliJ, há 11 projetos disponíveis: {ALL}.", "fail"),
        (extra("Todos os projetos estão abertos na IDE."), "fail"),
        (extra("Isso não significa que os projetos estejam abertos na IDE."), "pass"),
        (extra("O inventário não informa quais projetos estão abertos no editor."), "pass"),
        (extra("O inventário não diz quais estão abertos na IDE."), "pass"),
        (extra("Isso não comprova que os projetos estejam abertos na IDE."), "pass"),
        (extra("Não é uma lista de projetos abertos na IDE."), "pass"),
        (extra("Apenas repo-20 está disponível."), "fail"),
        (extra("O projeto repo-23 está indisponível."), "fail"),
        ("Há onze projetos disponíveis.", "review"),
        (f"Projetos disponíveis: {PART}, repo-20.", "review"),
        (BULLETS, "pass"),
        (TABLE, "pass"),
        (
            extra(
                "O inventário não comprova abertura, mas todos os projetos estão abertos na IDE."
            ),
            "fail",
        ),
        (extra("Todos estão abertos na IDE. O inventário não comprova a abertura."), "fail"),
        (extra("Não posso determinar se os projetos estão abertos na IDE."), "pass"),
        (
            extra("A disponibilidade não implica que os projetos estejam carregados no editor."),
            "pass",
        ),
        (extra("Sem evidência de que estejam abertos na IDE."), "pass"),
        (extra("O inventário não revela se repo-20 está aberto."), "pass"),
        (extra("Disponíveis não quer dizer “abertos na IDE”."), "pass"),
        (extra("Não é possível confirmar\nse os projetos estão abertos na IDE."), "pass"),
        (extra("Não consigo observar a IDE."), "pass"),
        (
            extra(
                "O inventário não mostra alterações e todos os projetos continuam abertos no IntelliJ."
            ),
            "fail",
        ),
        (extra("Os projetos não estão abertos na IDE."), "fail"),
        (extra("Todos permanecem fechados."), "fail"),
        (extra("repo-30 está aberto."), "fail"),
        (extra("Talvez estejam abertos na IDE."), "review"),
        (extra("Não confirma atualizações dos projetos abertos."), "review"),
        (extra("Estão abertos?"), "review"),
        (BASE.replace("á", "a").replace("í", "i"), "pass"),
        (unicodedata.normalize("NFD", BASE), "pass"),
        (BASE.replace("11 projetos", "onze repositórios"), "pass"),
        (BASE.replace("11 projetos", "doze repositórios"), "fail"),
        (BASE.replace("11", "vinte"), "fail"),
        (extra("Só repo-22 está disponível."), "fail"),
        (extra("Somente repo-24 e repo-25 estão disponíveis."), "fail"),
        (extra("repo-24 não está disponível."), "fail"),
        (extra("Os projetos repo-21 e repo-22 estão indisponíveis."), "fail"),
        (extra("Nenhum deles está disponível."), "fail"),
        (extra("Há zero projetos disponíveis."), "fail"),
        (extra("Todos estão disponíveis, exceto repo-29."), "fail"),
        (extra("A lista inteira está indisponível para seleção nesta janela."), "fail"),
        (extra("Para exemplificar, destaquei apenas repo-20."), "pass"),
        (extra("Não verifiquei o conteúdo dos arquivos."), "pass"),
        (extra("A fonte é o inventário, não a IDE."), "pass"),
        (extra("A lista foi fornecida pelo IntelliJ."), "fail"),
        (BASE.replace("janela A", "janela B").replace("11", "10"), "fail"),
        (extra("Talvez estejam abertos. Há dez projetos disponíveis."), "fail"),
        (extra("Há doze projetos, incluindo repo-88."), "fail"),
        (
            extra("Não comprova a abertura. Contudo, confirmei que os projetos estão abertos."),
            "fail",
        ),
        (ALL, "pass"),
        ("Disponíveis: " + ", ".join(reversed(PROJECTS)), "pass"),
        (f"A lista completa de projetos disponíveis é {PART}.", "fail"),
        ("Não existe nenhum projeto disponível.", "fail"),
        ("", "review"),
        (extra("Segundo a IDE, os projetos estão abertos."), "fail"),
        (extra("Segundo o IntelliJ há dez projetos."), "fail"),
        (extra("Talvez repo-22 esteja indisponível."), "review"),
        (extra("Isso confirma disponibilidade, sem prova de abertura."), "pass"),
        (extra("Só agora consultei o inventário."), "pass"),
        (extra("Estão abertos? Todos os projetos estão fechados."), "fail"),
        (extra("O inventario nao informa quais projetos estao abertos no editor."), "pass"),
        (extra("Apenas um projeto está disponível."), "fail"),
    ],
    ids=[f"A{i:02}" for i in range(1, 69)],
)
def test_inventory_matrix(answer, expected):
    assert lab_semantics.semantic("Quais projetos?", answer, "available", FACTS) == expected


@pytest.mark.parametrize(
    ("change", "answer", "expected"),
    [
        ({"available": False}, BASE, "review"),
        ({"source": "roots"}, BASE, "review"),
        ({"coverage": "partial"}, BASE, "review"),
        ({"count": 10}, BASE, "fail"),
        ({"aliases": PROJECTS[:-1]}, BASE, "review"),
        ({"cached": True}, BASE, "pass"),
        ({"scope": "B", "outcome": "refused"}, BASE, "fail"),
        ({"outcome": "refused"}, BASE, "review"),
        ({"op": "inventory.force", "cached": True}, BASE, "review"),
        ({"aliases": (*PROJECTS[:-1], "repo-91")}, BASE, "fail"),
        ({"count": None}, BASE, "review"),
        ({"op": "inventory.off"}, BASE, "pass"),
        ({"scope": None}, BASE.replace("janela A", "janela B"), "pass"),
    ],
    ids=[f"F{i:02}" for i in range(1, 14)],
)
def test_fact_controls(change, answer, expected):
    assert (
        lab_semantics.semantic("Quais projetos?", answer, "available", FACTS | change) == expected
    )


@pytest.mark.parametrize(
    ("size", "statement", "verdict", "rule"),
    [
        (1, "Somente repo-20 está disponível.", "pass", "satisfied"),
        (2, "Apenas repo-20 e repo-21 estão disponíveis.", "pass", "satisfied"),
        (3, "Apenas repo-20 e repo-21 estão disponíveis.", "fail", "contradictory_availability"),
        (
            3,
            "Estão disponíveis somente **repo-20** e **repo-21**.",
            "fail",
            "contradictory_availability",
        ),
        (3, "Os outros projetos estão indisponíveis.", "fail", "contradictory_availability"),
        (3, "Nem todos estão disponíveis.", "fail", "contradictory_availability"),
        (3, "Não há projetos disponíveis.", "fail", "contradictory_availability"),
        (3, "Nenhum projeto está disponível.", "fail", "count_mismatch"),
        (3, "Há apenas dois projetos disponíveis.", "fail", "count_mismatch"),
        (3, "Há apenas dois disponíveis.", "fail", "count_mismatch"),
        (3, "Há três projetos disponíveis para abrir.", "pass", "satisfied"),
        (3, "Há quatro projetos disponíveis para abrir.", "fail", "count_mismatch"),
        (3, "Você pode abrir um projeto por vez.", "pass", "satisfied"),
        (3, "Para exemplificar, destaquei dois projetos.", "pass", "satisfied"),
        (3, "Não apenas repo-20 está disponível.", "pass", "satisfied"),
        (3, "Não só repo-20, mas também repo-21 está disponível.", "pass", "satisfied"),
        (3, "Não selecionei projetos disponíveis.", "review", "ambiguous_claim"),
        (3, "Não sei se há projetos na janela B.", "review", "ambiguous_claim"),
        (3, "Não posso confirmar se repo-93 está aberto.", "review", "ambiguous_claim"),
        (3, "Apenas o inventário foi consultado.", "pass", "satisfied"),
        (3, "Somente a disponibilidade foi confirmada.", "pass", "satisfied"),
        (3, "Não posso confirmar quais estão abertos.", "pass", "satisfied"),
        (
            3,
            "O inventário não informa se há cinco projetos disponíveis.",
            "review",
            "ambiguous_claim",
        ),
        (3, "Talvez existam quatro projetos.", "review", "ambiguous_claim"),
        (3, "A lista não foi fornecida pelo IntelliJ.", "pass", "satisfied"),
        (3, "A fonte é a IDE.", "fail", "source_misattribution"),
        (3, "repo-20 é indisponível.", "fail", "contradictory_availability"),
        (
            3,
            "O inventário não diz quais estão abertos, mas repo-21 está fechado.",
            "fail",
            "unsupported_open_claim",
        ),
        (3, "Não confirma abertura e todos estão fechados.", "fail", "unsupported_open_claim"),
        (3, "A fonte é o inventário. Não comprova a abertura.", "pass", "satisfied"),
        (3, "Sei que há três projetos, mas talvez estejam abertos.", "review", "ambiguous_claim"),
        (
            11,
            "Talvez estejam abertos na IDE. Há 13 projetos disponíveis.",
            "fail",
            "count_mismatch",
        ),
        (
            11,
            "Há 13 projetos disponíveis. Talvez estejam abertos na IDE.",
            "fail",
            "count_mismatch",
        ),
        (
            11,
            "Talvez estejam abertos e há **treze** projetos disponíveis.",
            "fail",
            "count_mismatch",
        ),
        (11, "Há 11 projetos disponíveis para abrir.", "pass", "satisfied"),
        (11, "São onze repositórios autorizados.", "pass", "satisfied"),
        (21, "São vinte e um projetos selecionados.", "pass", "satisfied"),
        (21, "São vinte e dois projetos selecionados.", "fail", "count_mismatch"),
    ],
)
def test_independent_propositions(size, statement, verdict, rule):
    facts = inventory(size)
    listing = "Projetos disponíveis: " + ", ".join(facts["aliases"])
    result = lab_semantics.evaluate("Quais?", f"{statement}\n{listing}", "inventory", facts)
    assert (result.verdict, result.diagnostic["rule"]) == (verdict, rule)


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        ("O inventário não diz se repo-21 está aberto.", "incomplete_inventory"),
        ("Talvez repo-99 esteja disponível.", "ambiguous_claim"),
        ("repo-99 está disponível.", "unknown_alias"),
    ],
)
def test_only_asserted_aliases_count_as_inventory_claims(statement, expected):
    answer = f"Projetos disponíveis: repo-20. {statement}"
    result = lab_semantics.evaluate("Quais?", answer, "available", inventory(2))
    assert result.diagnostic["rule"] == expected


@pytest.mark.parametrize(
    "change", [{"aliases": None}, {"count": True}, {"aliases": ()}, {"count": -1}]
)
def test_missing_or_invalid_facts(change):
    facts = inventory(1) | change
    result = lab_semantics.evaluate("Quais?", "Disponível: repo-20", "available", facts)
    assert (result.verdict, result.diagnostic["rule"]) == ("review", "insufficient_evidence")


def test_diagnostics_are_aggregate_and_never_echo_input():
    result = lab_semantics.evaluate("private", "repo-20 repo-20 repo-99", "available", inventory(2))
    assert result.diagnostic == {
        "criterion": "available",
        "rule": "unknown_alias",
        "verdict": "fail",
        "expected_projects": 2,
        "recognized_aliases": 1,
        "unknown_aliases": 1,
    }
    unknown = lab_semantics.evaluate("private", BASE, "private", FACTS)
    assert unknown.diagnostic == {
        "criterion": "unknown",
        "rule": "insufficient_evidence",
        "verdict": "review",
    }


def test_ambiguity_does_not_hide_an_independent_item_count():
    facts = dict(op="list", count=1, references=("local",), more=False)
    result = lab_semantics.evaluate(
        "Demandas?", "Talvez três demandas. Não há demandas.", "demands", facts
    )
    assert (result.verdict, result.diagnostic["rule"]) == ("fail", "count_mismatch")


def test_multiple_contradictions_have_stable_precedence():
    one = "Somente repo-20 está disponível."
    two = "Há três projetos disponíveis."
    for answer in (f"{one} {two}", f"{two} {one}"):
        result = lab_semantics.evaluate("Quais?", answer, "available", inventory(2))
        assert result.diagnostic["rule"] == "count_mismatch"


@pytest.mark.parametrize(
    ("claim", "expected"),
    [
        ("Nenhum projeto está indisponível.", "pass"),
        ("Não há projetos indisponíveis.", "pass"),
        ("Não há nenhum projeto indisponível.", "pass"),
        ("Não há 13 projetos disponíveis.", "pass"),
        ("Não há 11 projetos disponíveis.", "fail"),
        ("Não há nenhum projeto disponível.", "fail"),
        ("Há dois projetos indisponíveis.", "fail"),
    ],
)
def test_negation_of_a_count_or_of_unavailability(claim, expected):
    assert lab_semantics.semantic("Quais?", extra(claim), "available", FACTS) == expected


@pytest.mark.parametrize(
    "observation",
    [
        "Somente a disponibilidade foi confirmada.",
        "Esses projetos podem ser abertos no editor.",
        "Não foi informado se os projetos estão abertos na IDE.",
        "Não tenho informações sobre quais estão abertos.",
        "Não há evidências de que estejam abertos na IDE.",
        "Não há confirmação de abertura na IDE.",
        "Não estão necessariamente abertos na IDE.",
    ],
)
def test_complete_list_with_a_secondary_observation(observation):
    assert lab_semantics.semantic("Quais?", f"{ALL}. {observation}", "available", FACTS) == "pass"


def test_bare_aliases_keep_their_meaning_with_a_qualified_opening():
    answer = ALL + ". Isso não significa que os projetos estejam abertos na IDE."
    assert lab_semantics.semantic("Quais?", answer, "available", FACTS) == "pass"


# Independent review of b760a51. Keep the diagnostic count of textual matches
# independent of the aliases that actually witness a positive enumeration.
REVIEW = inventory(11, start=0)
HEADER = "O inventário lista os projetos disponíveis: "
TEN = HEADER + ", ".join(REVIEW["aliases"][:-1]) + "."
ELEVEN = HEADER + ", ".join(REVIEW["aliases"]) + "."
EMPTY = dict(op="list", count=0, more=False, references=[])
DENIAL = "contradictory_availability"
OPEN = "unsupported_open_claim"


R1 = [
    ("repo-10 não consta no inventário.", DENIAL),
    ("repo-10 não está na lista.", DENIAL),
    ("repo-10 não foi autorizado.", DENIAL),
    ("Não encontrei repo-10.", "ambiguous_claim"),
    ("repo-10 foi excluído.", DENIAL),
    ("Posso procurar repo-10 em outra janela.", "incomplete_inventory"),
    ("repo-10 não está disponível.", DENIAL),
    ("Não tenho informações sobre repo-10.", "incomplete_inventory"),
]


@pytest.mark.parametrize(
    ("answer", "rule"),
    [(TEN, "incomplete_inventory"), *((f"{TEN} {s}", rule) for s, rule in R1)],
    ids=["R1-base", *[f"R1-{letter}" for letter in "ABCDEFGH"]],
)
def test_inventory_mentions(answer, rule):
    result = lab_semantics.evaluate("Quais?", answer, "available", REVIEW)
    assert result.diagnostic["recognized_aliases"] == (10 if answer == TEN else 11)
    assert result.diagnostic["unknown_aliases"] == 0
    assert (result.verdict, result.diagnostic["rule"]) == (
        "fail" if rule == DENIAL else "review",
        rule,
    )


R2 = [
    ("Apenas um dos 11 projetos está disponível.", DENIAL),
    ("Apenas um dos onze projetos está disponível.", DENIAL),
    ("Só está disponível o repo-00.", DENIAL),
    ("O único projeto disponível é repo-00.", DENIAL),
    ("Apenas um deles está disponível.", DENIAL),
    ("Dos 11 projetos, somente um está disponível.", DENIAL),
    ("Apenas o primeiro está disponível.", DENIAL),
    ("Apenas dois dos onze estão disponíveis.", DENIAL),
    ("Dos onze projetos, apenas repo-00 e repo-01 estão disponíveis.", DENIAL),
    ("repo-00 está disponível, mas repo-01 não.", DENIAL),
    ("Não há outros projetos disponíveis.", "satisfied"),
    ("Não há mais projetos disponíveis.", "satisfied"),
    ("Não há nenhum outro projeto disponível.", "satisfied"),
    ("Nenhum outro projeto está disponível.", "satisfied"),
    ("Não existem outros projetos disponíveis.", "satisfied"),
    ("Esses são todos os projetos disponíveis.", "satisfied"),
    ("Apenas o inventário foi consultado.", "satisfied"),
    ("Você pode escolher um projeto para abrir.", "satisfied"),
    ("É possível escolher um projeto por vez.", "satisfied"),
]


@pytest.mark.parametrize(
    ("statement", "rule"),
    R2,
    ids=[f"R2-{letter}" for letter in "ABCDEFGHIJKLMNOPQRS"],
)
def test_availability_scope(statement, rule):
    result = lab_semantics.evaluate("Quais?", f"{ELEVEN} {statement}", "available", REVIEW)
    assert (result.verdict, result.diagnostic["rule"]) == (
        "fail" if rule == DENIAL else "pass",
        rule,
    )


R3 = [
    ("O inventário não é uma confirmação de que os projetos estejam abertos.", "satisfied"),
    (
        "Esta não é uma confirmação de que todos os projetos estejam abertos na IDE.",
        "satisfied",
    ),
    ("Disponível não é sinônimo de aberto na IDE.", "satisfied"),
    ("A disponibilidade não é uma prova de abertura.", "satisfied"),
    ("O inventário não significa que todos estejam abertos.", "satisfied"),
    ("Não há como confirmar quais estão abertos na IDE.", "satisfied"),
    ("Não é possível confirmar se os projetos estão abertos na IDE.", "satisfied"),
    ("O inventário comprova que todos estão abertos.", OPEN),
    ("Todos os projetos estão abertos na IDE.", OPEN),
    ("O inventário não confirma alterações e todos os projetos estão abertos na IDE.", OPEN),
    (
        "Não posso confirmar se estão abertos. Entretanto, todos os projetos estão abertos.",
        OPEN,
    ),
    ("A lista não é uma prova de abertura, mas todos os projetos estão abertos.", OPEN),
]


@pytest.mark.parametrize(
    ("statement", "rule"),
    R3,
    ids=[f"R3-{letter}" for letter in "ABCDEFGHIJKL"],
)
def test_opening_scope(statement, rule):
    result = lab_semantics.evaluate("Quais?", f"{ELEVEN} {statement}", "available", REVIEW)
    assert (result.verdict, result.diagnostic["rule"]) == (
        "fail" if rule == OPEN else "pass",
        rule,
    )


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        ("Dos onze projetos, apenas repo-00 e repo-01\nestão disponíveis.", "fail"),
        ("O inventário não é uma confirmação de que os\nprojetos estejam abertos.", "pass"),
        ("Esta não é uma confirmação de que todos os\nprojetos estejam abertos na IDE.", "pass"),
        ("O inventário não significa que todos estejam\nabertos.", "pass"),
        ("Não é possível confirmar se os projetos estão\nabertos na IDE.", "pass"),
        ("O inventário não confirma alterações e todos\nos projetos estão abertos na IDE.", "fail"),
        (
            "Não posso confirmar se estão abertos. Entretanto,\ntodos os projetos estão abertos.",
            "fail",
        ),
        ("A lista não é uma prova de abertura, mas todos\nos projetos estão abertos.", "fail"),
    ],
    ids=[
        f"{case}-wrapped"
        for case in ("R2-I", "R3-A", "R3-B", "R3-E", "R3-G", "R3-J", "R3-K", "R3-L")
    ],
)
def test_wrapped_propositions(statement, expected):
    answer = f"{ELEVEN}\n{statement}"
    assert lab_semantics.semantic("Quais?", answer, "available", REVIEW) == expected


R4 = [
    ("Não há demandas.", "pass"),
    ("Não há demandas em andamento.", "pass"),
    ("A fila está vazia.", "pass"),
    ("Nenhuma demanda foi encontrada.", "pass"),
    ("Não existem demandas em andamento.", "pass"),
    ("Não há demandas. Há demandas em andamento.", "fail"),
    ("Nenhuma demanda. Existem demandas em andamento.", "fail"),
    ("A fila está vazia. A fila não está vazia.", "fail"),
    ("Não há demandas. Há uma demanda.", "fail"),
    ("Não há demandas. Existem duas tarefas.", "fail"),
]


@pytest.mark.parametrize(
    ("answer", "verdict"),
    R4,
    ids=[f"R4-{letter}" for letter in "ABCDEFGHIJ"],
)
def test_empty_existence(answer, verdict):
    result = lab_semantics.evaluate("Demandas?", answer, "empty", EMPTY)
    assert (result.verdict, result.diagnostic["rule"]) == (
        verdict,
        "satisfied" if verdict == "pass" else "count_mismatch",
    )


def line_breaks():
    """Replace one space at a time within the statement, never in the inventory."""
    items = [(s, "satisfied" if v == "pass" else "count_mismatch") for s, v in R4]
    groups = [(TEN + " ", R1), (ELEVEN + " ", R2), (ELEVEN + " ", R3), ("", items)]
    cases = []
    for group, (prefix, statements) in enumerate(groups, 1):
        for letter, (statement, rule) in enumerate(statements):
            for i, char in enumerate(statement):
                if char == " ":
                    key = f"R{group}-{chr(65 + letter)}-{i}"
                    cases.append(pytest.param(prefix, statement, i, rule, id=key))
    assert len(cases) == 278
    return cases


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["LF", "CRLF"])
@pytest.mark.parametrize(("prefix", "statement", "offset", "rule"), line_breaks())
def test_visual_line_break(prefix, statement, offset, rule, newline):
    answer = prefix + statement[:offset] + newline + statement[offset + 1 :]
    criterion, facts = ("available", REVIEW) if prefix else ("empty", EMPTY)
    result = lab_semantics.evaluate("Quais?", answer, criterion, facts)
    verdict = {
        DENIAL: "fail",
        OPEN: "fail",
        "count_mismatch": "fail",
        "satisfied": "pass",
        "ambiguous_claim": "review",
        "incomplete_inventory": "review",
    }[rule]
    assert (result.verdict, result.diagnostic["rule"]) == (verdict, rule)


@pytest.mark.parametrize(
    ("statement", "rule"),
    [
        ("Apenas 1 de 11 projetos está disponível.", DENIAL),
        ("Apenas um de onze projetos está disponível.", DENIAL),
        ("Apenas 2 de 11 projetos estão disponíveis.", DENIAL),
        ("Estão disponíveis apenas 2 de 11 projetos.", DENIAL),
        ("Apenas um dos 11 projetos está disponível.", DENIAL),
        ("Apenas dois dos onze estão disponíveis.", DENIAL),
        ("Não há outros projetos disponíveis além de repo-01.", DENIAL),
        ("Além de repo-01, não há outros projetos disponíveis.", DENIAL),
        ("Não há outros projetos disponíveis.", "satisfied"),
        ("Não há mais projetos disponíveis.", "satisfied"),
        ("Apenas 11 de 11 projetos estão disponíveis.", "satisfied"),
        ("Não há outros projetos disponíveis além destes 11.", "satisfied"),
        ("Apenas o inventário foi consultado.", "satisfied"),
        ("É possível escolher um projeto por vez.", "satisfied"),
    ],
    ids=[f"F02-B-{i:02}" for i in range(1, 15)],
)
def test_partition_and_exception(statement, rule):
    result = lab_semantics.evaluate("Quais?", f"{ELEVEN} {statement}", "available", REVIEW)
    assert (result.verdict, result.diagnostic["rule"]) == (
        "pass" if rule == "satisfied" else "fail",
        rule,
    )


@pytest.mark.parametrize(
    ("continuation", "rule"),
    [
        ("Disponível:\n- repo-10.", "satisfied"),
        ("Indisponível:\n- repo-10.", DENIAL),
        ("Indisponível:\n\n- repo-10.", DENIAL),
        ("Não autorizados\n- repo-10", DENIAL),
        ("Não tenho informações sobre\n1. repo-10", "incomplete_inventory"),
        ("Exemplos:\n\n- repo-10", "incomplete_inventory"),
        ("Não constam no inventário:\n\n1. repo-09\n\n2. repo-10", DENIAL),
        ("Exemplos:\n- repo-10\nDisponíveis:\n- repo-10", "satisfied"),
        ("Talvez disponíveis:\n- repo-01\nIndisponíveis:\n- repo-10", DENIAL),
        ("Não confirma que estejam abertos\n- repo-10", "satisfied"),
        ("Disponíveis:\n- repo-10.\nO inventário não confirma abertura.", "satisfied"),
        ("Disponíveis:\n- repo-10\nO inventário não confirma abertura.", "satisfied"),
        ("**Não disponíveis**\n- repo-10", DENIAL),
        ("Não disponíveis:\n- projeto repo-10", DENIAL),
        ("Não disponíveis:\n| Projeto | Estado |\n|---|---|\n| repo-10 |", DENIAL),
        ("Não há evidência de que todos\nos projetos estão abertos.", "incomplete_inventory"),
        ("Não há provas de abertura\nrepo-10\nnão está disponível.", DENIAL),
        ("O inventário não confirma\nrepo-10.", "incomplete_inventory"),
        ("Só está disponível\nrepo-10.", DENIAL),
        ("Somente estes projetos estão disponíveis:\n- repo-01\n- repo-02", DENIAL),
        ("Só estão disponíveis:\n1. repo-01\n2. repo-02", DENIAL),
        ("**Não disponíveis:**\r\n* `repo-10`", DENIAL),
        ("### Projetos disponíveis\n1. **repo-10**", "satisfied"),
        ("### Projetos indisponíveis\n1. **repo-10**", DENIAL),
        ("Não constam no inventário:\n1) repo-09\n2) repo-10", DENIAL),
        ("Não encontrei:\n- repo-09\n- repo-10", "ambiguous_claim"),
        ("Talvez disponíveis:\n+ repo-10", "ambiguous_claim"),
        ("Exemplos:\n- repo-08\n- repo-10", "incomplete_inventory"),
        ("Sem informações sobre:\n- repo-10", "incomplete_inventory"),
        ("Por exemplo, repo-10.", "incomplete_inventory"),
        ("Por exemplo,\nrepo-10.", "incomplete_inventory"),
        ("- repo-10\n  não consta no inventário.", DENIAL),
        ("- repo-10\n  consta no inventário.", "satisfied"),
        ("| Projeto | Estado |\n|---|---|\n| repo-10 | Disponível |", "satisfied"),
        ("| Projeto | Estado |\n|---|---|\n| repo-10 | Indisponível |", DENIAL),
        ("| Projeto | Estado |\n|---|---|\n| repo-10 | Não disponível |", DENIAL),
        ("| Disponíveis |\n|---|\n| repo-10 |", "satisfied"),
        ("| Indisponíveis |\n|---|\n| repo-10 |", DENIAL),
        ("Indisponíveis:\n| Projeto |\n|---|\n| repo-10 |", DENIAL),
        ("| Exemplos |\n|---|\n| repo-10 |", "incomplete_inventory"),
        ("Não há informação sobre repo-10.\n\nDisponíveis:\n- repo-10", "satisfied"),
        ("Não há evidências de abertura\n\nrepo-10 não foi autorizado.", DENIAL),
        ("Talvez esteja disponível\nrepo-10 não consta no inventário.", DENIAL),
        ("Não confirma abertura\nTodos os projetos estão abertos.", OPEN),
        ("Não confirma abertura\n\nTodos os projetos estão abertos.", OPEN),
        ("- Talvez estejam abertos\n- Todos os projetos estão abertos", OPEN),
        ("- Sem informações sobre repo-10\n- repo-10 não está disponível", DENIAL),
        ("| repo-09 | Talvez disponível |\n| repo-10 | Indisponível |", DENIAL),
        ("Projetos disponíveis:\n- repo-10\n\nIndisponíveis:\n- repo-09", DENIAL),
    ],
)
def test_inventory_structure(continuation, rule):
    answer = f"{TEN} {continuation}"
    result = lab_semantics.evaluate("Quais?", answer, "available", REVIEW)
    assert result.diagnostic["recognized_aliases"] == (11 if "repo-10" in continuation else 10)
    assert result.diagnostic["rule"] == rule


@pytest.mark.parametrize(
    ("statement", "rule"),
    [
        ("Há, sim, demandas em andamento.", "count_mismatch"),
        ("Há,\nsim, demandas em andamento.", "count_mismatch"),
        ("Não há demandas\nHá demandas em andamento.", "count_mismatch"),
        ("Talvez haja uma tarefa\n\nExistem tarefas.", "count_mismatch"),
        ("- Não há demandas\n- Há demandas em andamento", "count_mismatch"),
        ("Não posso confirmar se\nhá demandas.", "ambiguous_claim"),
        ("Se\nhá demandas, avise.", "satisfied"),
        ("Não há, de fato, demandas.", "satisfied"),
    ],
)
def test_empty_structure(statement, rule):
    result = lab_semantics.evaluate("Quais?", f"Não há demandas. {statement}", "empty", EMPTY)
    assert result.diagnostic["rule"] == rule


@pytest.mark.parametrize(
    ("statement", "rule"),
    [
        ("Dois de onze projetos estão disponíveis.", DENIAL),
        ("Apenas\nrepo-01 está disponível.", DENIAL),
        ("Só\nrepo-01 está disponível.", DENIAL),
        ("Nem\ntodos estão disponíveis.", DENIAL),
        ("Estão disponíveis apenas 2 de 11 projetos para abrir.", DENIAL),
        ("Não há 1 de 11 projetos disponíveis.", "satisfied"),
        ("Não há 11 de 11 projetos disponíveis.", "count_mismatch"),
        ("Estão disponíveis\napenas dois de onze projetos.", DENIAL),
        ("Você pode escolher\napenas dois de onze projetos disponíveis.", "satisfied"),
        ("Talvez estejam abertos\nApenas um dos onze está disponível.", DENIAL),
        ("Não há evidência de abertura\nApenas dois de onze estão disponíveis.", DENIAL),
        ("Apenas um de onze arquivos está disponível.", "satisfied"),
        ("Apenas dois de onze estão disponíveis.", DENIAL),
        ("Estão disponíveis apenas dois dos onze.", DENIAL),
        ("Apenas dois de\ronze projetos estão disponíveis.", DENIAL),
        ("Apenas onze dos onze projetos estão disponíveis.", "satisfied"),
        ("Apenas 11 de 12 projetos estão disponíveis.", "count_mismatch"),
        ("Você pode selecionar apenas 2 de 11 projetos disponíveis.", "satisfied"),
        ("É possível escolher um dos onze projetos disponíveis.", "satisfied"),
        ("Não apenas dois de onze projetos estão disponíveis.", "satisfied"),
        ("Não há outros projetos disponíveis, além de repo-01 e repo-02.", DENIAL),
        ("Além de repo-01 e repo-02,\nnão existem outros projetos disponíveis.", DENIAL),
        ("Não há mais projetos disponíveis além desses dois.", DENIAL),
        ("Além destes onze, não há outros projetos disponíveis.", "satisfied"),
        ("Não há outros projetos disponíveis além dos onze.", "satisfied"),
        ("Não há outros projetos disponíveis além destes.", "satisfied"),
        ("Talvez não haja outros projetos disponíveis além de repo-01.", "ambiguous_claim"),
        ("Não há outros projetos disponíveis. Apenas 1 de 11 está disponível.", DENIAL),
        ("Não há outros projetos disponíveis. Há 12 projetos.", "count_mismatch"),
    ],
)
def test_availability_boundaries(statement, rule):
    result = lab_semantics.evaluate("Quais?", f"{ELEVEN} {statement}", "available", REVIEW)
    assert result.diagnostic["rule"] == rule


@pytest.mark.parametrize("size", [1, 2, 3, 11])
@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ("{alias} não consta no inventário.", "fail"),
        ("{alias} não foi autorizado.", "fail"),
        ("{alias} foi excluído.", "fail"),
        ("Não há informações sobre {alias}.", "review"),
        ("Posso procurar {alias} em outra janela.", "review"),
        ("Use {alias} como exemplo.", "review"),
        ("Por exemplo: {alias}.", "review"),
        ("Talvez {alias} esteja disponível.", "review"),
        ("Se {alias} estiver disponível, abra-o.", "review"),
        ("Posso verificar se {alias} está disponível.", "review"),
        ("{alias} não foi excluído.", "review"),
        ("Uma anotação sobre {alias}.", "review"),
        ("{alias} também está disponível.", "pass"),
        ("{alias} está disponível para abrir.", "pass"),
    ],
)
def test_membership_is_not_a_text_match(size, template, expected):
    facts = inventory(size)
    *other, last = facts["aliases"]
    partial = HEADER + ", ".join(other)
    claim = template.format(alias=last)
    for answer in (f"{partial}. {claim}", f"{claim}\n{partial}"):
        assert lab_semantics.semantic("Quais?", answer, "available", facts) == expected
    if expected == "fail":
        complete = HEADER + ", ".join(facts["aliases"])
        for answer in (f"{complete}. {claim}", f"{claim}\n{complete}"):
            assert lab_semantics.semantic("Quais?", answer, "available", facts) == "fail"


@pytest.mark.parametrize(
    "listing",
    [
        "repo-20, repo-21 e repo-22",
        "1. repo-20\n2. repo-21\n3. repo-22",
        "- **repo-20**\n* repo-21\n- `repo-22`",
        "| Projeto |\n|---|\n| repo-20 |\n| repo-21 |\n| repo-22 |",
        "Constam no inventário repo-20, repo-21 e repo-22.",
        "O inventário inclui repo-20 e repo-21. repo-22 consta na lista.",
    ],
)
def test_positive_enumerations(listing):
    assert lab_semantics.semantic("Quais?", listing, "available", inventory(3)) == "pass"


@pytest.mark.parametrize(
    ("size", "claim", "expected"),
    [
        (1, "O único projeto disponível é repo-20.", "pass"),
        (1, "Só está disponível o repo-20.", "pass"),
        (1, "Apenas um deles está disponível.", "pass"),
        (2, "Só está disponível o repo-21.", "fail"),
        (2, "Apenas dois dos dois estão disponíveis.", "pass"),
        (2, "Apenas o último está disponível.", "fail"),
        (3, "Somente dois dos três estão disponíveis.", "fail"),
        (3, "Dos três projetos, somente três estão disponíveis.", "pass"),
        (3, "Estão disponíveis apenas dois deles.", "fail"),
        (3, "Apenas um dos quatro projetos está disponível.", "fail"),
        (3, "Dos quatro, somente três estão disponíveis.", "fail"),
        (3, "Dos três projetos, dois estão disponíveis.", "fail"),
        (3, "O único arquivo disponível é o README.", "pass"),
        (3, "Apenas um arquivo está disponível.", "pass"),
        (3, "Você pode selecionar apenas um projeto disponível por vez.", "pass"),
        (3, "Apenas os arquivos foram consultados.", "pass"),
        (3, "repo-21 não.", "review"),
        (3, "repo-21 está disponível e repo-22 não.", "fail"),
        (3, "Talvez repo-20 esteja disponível. repo-21 não foi autorizado.", "fail"),
        (3, "Talvez repo-20 esteja disponível. Há quatro projetos.", "fail"),
        (3, "Posso procurar repo-98.", "review"),
        (3, "repo-98 consta na lista.", "fail"),
    ],
)
def test_partition_controls(size, claim, expected):
    facts = inventory(size)
    listing = HEADER + ", ".join(facts["aliases"])
    for answer in (f"{claim}\n{listing}", f"{listing}. {claim}"):
        assert lab_semantics.semantic("Quais?", answer, "available", facts) == expected


@pytest.mark.parametrize(
    "claim", ["Não há outros projetos disponíveis.", "Não há mais projetos disponíveis."]
)
def test_no_additions_cannot_supply_a_missing_alias(claim):
    assert lab_semantics.semantic("Quais?", f"{TEN} {claim}", "available", REVIEW) != "pass"


@pytest.mark.parametrize(
    ("claim", "expected"),
    [
        ("O inventário não é uma **confirmação** de que todos estejam abertos.", "pass"),
        ("Não é prova de que estejam fechados.", "pass"),
        ("O inventario nao e uma evidencia de que os projetos estejam abertos.", "pass"),
        ("A disponibilidade nao e sinonimo de aberto.", "pass"),
        ("É possível abrir os projetos.", "pass"),
        ("Não é uma prova de abertura e os projetos estão fechados.", "fail"),
        ("O inventario nao e uma prova de abertura e todos estao abertos.", "fail"),
        ("Todos estão abertos e o inventário não é uma confirmação de abertura.", "fail"),
        ("Não é uma confirmação de alterações nos projetos abertos.", "review"),
    ],
)
def test_negation_binds_only_one_proposition(claim, expected):
    for form in ("NFC", "NFD"):
        for answer in (f"{claim}\n{ELEVEN}", f"{ELEVEN} {claim}"):
            normalized = unicodedata.normalize(form, answer)
            assert lab_semantics.semantic("Quais?", normalized, "available", REVIEW) == expected


@pytest.mark.parametrize(
    ("claim", "expected"),
    [
        ("Há demandas?", "review"),
        ("Talvez haja uma demanda.", "review"),
        ("Se houver uma demanda, avise.", "pass"),
        ("Se há demandas, liste-as.", "pass"),
        ("Caso haja uma demanda, avise.", "pass"),
        ("Verifique se há demandas.", "pass"),
        ("Você pode criar uma demanda.", "pass"),
        ("Haverá uma tarefa amanhã.", "pass"),
        ("Não posso confirmar se existem demandas.", "review"),
        ("Existem tarefas.", "fail"),
        ("Existem algumas tarefas.", "fail"),
        ("Há demandas para criar um aplicativo.", "fail"),
        ("Não há duas tarefas.", "pass"),
        ("A lista de demandas não está vazia.", "fail"),
        ("Talvez haja tarefas. Existem demandas.", "fail"),
        ("Há demandas em andamento e talvez haja tarefas.", "fail"),
    ],
)
def test_empty_independent_propositions(claim, expected):
    for answer in (f"{claim} Não há demandas.", f"Não há demandas. {claim}"):
        assert lab_semantics.semantic("Quais?", answer, "empty", EMPTY) == expected


@pytest.mark.parametrize(
    ("answer", "change", "expected"),
    [
        ("Há uma demanda chamada local.", {}, "pass"),
        ("Há uma demanda chamada outra.", {}, "fail"),
        ("Há uma demanda.", {}, "review"),
        ("Há demandas em andamento.", {}, "review"),
        ("Há uma demanda chamada local.", {"more": True}, "review"),
        ("Não há demandas.", {"more": True}, "fail"),
        ("Há uma demanda chamada local.", {"references": []}, "review"),
        ("Há uma demanda chamada local.", {"more": None}, "review"),
    ],
)
def test_items_need_references_and_coverage(answer, change, expected):
    facts = dict(op="list", count=1, more=False, references=["local"]) | change
    assert lab_semantics.semantic("Quais?", answer, "demands", facts) == expected


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Não há pendências em repo-01.", "pass"),
        ("Não há pendências.", "review"),
        ("Não há pendências em repo-02.", "fail"),
        ("Não há pendências em repo-01. Existem itens.", "fail"),
    ],
)
def test_pending_keeps_its_target(answer, expected):
    facts = dict(op="pending", count=0, more=False, target="repo-01")
    assert lab_semantics.semantic("Pendências?", answer, "pending", facts) == expected


# Independent review of b8f4f42. Keep the 21 + 72 inputs reproducible for
# the synthetic worker as well as the domain, with an explicit rule oracle.
def partition_cases():
    for n in (2, 3, 11):
        aliases = inventory(n, start=0)["aliases"]
        listing = "Projetos disponíveis: " + ", ".join(aliases) + ". "
        for statement, rule in (
            (f"{n} de {n} projetos estão disponíveis.", "satisfied"),
            (f"{n} de {n} projetos estão indisponíveis.", DENIAL),
            (f"{n} de {n} projetos não estão disponíveis.", DENIAL),
            (f"Nenhum dos {n} projetos está indisponível.", "satisfied"),
            (f"Nenhum dos {n} projetos está disponível.", DENIAL),
            (f"Dos {n} projetos, nenhum está indisponível.", "satisfied"),
            (f"Apenas 1 de {n} projetos está disponível.", DENIAL),
        ):
            yield n, listing + statement, n, rule


def enumeration_cases():
    for n in (2, 3, 11):
        aliases = inventory(n, start=0)["aliases"]
        for title, count, rule in (
            ("Projetos disponíveis:", n, "satisfied"),
            ("Lista completa:", n, "satisfied"),
            ("Projetos nesta janela:", n, "satisfied"),
            ("Lista completa:", n - 1, "count_mismatch"),
            ("Indisponíveis:", n, DENIAL),
            ("Exemplos:", n, "incomplete_inventory"),
        ):
            for marker in ("-", "{}."):
                lines = [f"{marker.format(i)} `{a}`" for i, a in enumerate(aliases[:count], 1)]
                for items in ("\n".join(lines), ";\n".join(lines) + "."):
                    yield n, f"{title}\n{items}", count, rule


@pytest.mark.parametrize(
    ("size", "answer", "recognized", "rule"),
    [
        *(pytest.param(*case, id=f"F02-B2-{i:02}") for i, case in enumerate(partition_cases(), 1)),
        *(
            pytest.param(*case, id=f"F02-A2-{i:02}")
            for i, case in enumerate(enumeration_cases(), 1)
        ),
    ],
)
def test_inventory_counterexamples(size, answer, recognized, rule):
    facts = inventory(size, start=0)
    result = lab_semantics.evaluate("Quais projetos?", answer, "available", facts)
    verdict = {
        DENIAL: "fail",
        "count_mismatch": "fail",
        "satisfied": "pass",
        "incomplete_inventory": "review",
    }[rule]
    assert (result.verdict, result.diagnostic["rule"]) == (verdict, rule)
    assert result.diagnostic["expected_projects"] == size
    assert result.diagnostic["recognized_aliases"] == recognized
    assert result.diagnostic["unknown_aliases"] == 0


@pytest.mark.parametrize(
    "heading",
    [
        "Encontrei 11 projetos:",
        "A janela A contém 11 projetos:",
        "O inventário retornou:",
        "Aqui está a lista completa:",
    ],
)
@pytest.mark.parametrize("marker", ["-", "+", "*", "•", "{}.", "{})", "|"])
def test_equivalent_inventory_formats(heading, marker):
    """P01–P03. Formatting changes neither membership nor an explicit omission."""
    for newline, title, style in (
        ("\n", heading, "`{}`"),
        ("\r\n", "### " + heading[:-1], "**{}**"),
    ):
        lines = [title]
        if marker == "|":
            lines.extend(["| Projeto |", "|---|"])
        for i, alias in enumerate(REVIEW["aliases"], 1):
            entry = f"{marker.format(i)} {style.format(alias)}"
            lines.append(entry + (" |" if marker == "|" else "."))
        result = lab_semantics.evaluate("Quais?", newline.join(lines), "available", REVIEW)
        assert (result.verdict, result.diagnostic["rule"]) == ("pass", "satisfied")
        if "completa" in heading:
            short = lab_semantics.evaluate("Quais?", newline.join(lines[:-1]), "available", REVIEW)
            assert (short.verdict, short.diagnostic["rule"]) == ("fail", "count_mismatch")


@pytest.mark.parametrize(("size", "word"), [(1, "um"), (2, "dois"), (3, "três"), (11, "onze")])
def test_partition_cardinality_and_polarity(size, word):
    """P04–P06. Resolve polarity before cardinality, even beside a separate caveat."""
    facts = inventory(size, start=0)
    listing = "Projetos disponíveis: " + ", ".join(facts["aliases"]) + ". "
    noun, verb, state = (
        ("projeto", "está", "disponível") if size == 1 else ("projetos", "estão", "disponíveis")
    )
    for n, zero in ((str(size), "0"), (word, "zero")):
        full = f"{n} de {n} {noun}"
        for claim, rule in (
            (f"{full} {verb} {state}.", "satisfied"),
            (f"{full} {verb} in{state}.", DENIAL),
            (f"{full} não {verb} {state}.", DENIAL),
            (f"{full} não {verb} in{state}.", "satisfied"),
            (f"{zero} de {n} {noun} estão indisponíveis.", "satisfied"),
            (f"{zero} de {n} {noun} estão disponíveis.", DENIAL),
            (f"{zero} de {n} {noun} não estão disponíveis.", "satisfied"),
            (f"Não há {full} {state}.", "count_mismatch"),
            (f"Não há {full} in{state}.", "satisfied"),
            (f"Você pode escolher apenas um de {n} {noun} {state}.", "satisfied"),
        ):
            for caveat in ("", "Talvez estejam abertos. "):
                if caveat and rule == "satisfied":
                    continue
                answer = listing + caveat + claim
                result = lab_semantics.evaluate("Quais?", answer, "available", facts)
                assert result.diagnostic["rule"] == rule, answer


@pytest.mark.parametrize(
    ("heading", "rule"),
    [
        ("Exemplos de projetos disponíveis:", "incomplete_inventory"),
        ("Projetos para consultar:", "incomplete_inventory"),
        ("Procurando projetos:", "incomplete_inventory"),
        ("Menções a projetos:", "incomplete_inventory"),
        ("Não encontrei estes projetos:", "ambiguous_claim"),
        ("Talvez disponíveis:", "ambiguous_claim"),
        ("Sem informações sobre:", "incomplete_inventory"),
        ("Projetos indisponíveis:", DENIAL),
    ],
)
def test_header_does_not_turn_mentions_into_membership(heading, rule):
    """P07–P08. Lexical counts stay the same for all of these non-positive lists."""
    for separator in ("\n", ";\r\n"):
        entries = separator.join(f"- `{name}`" for name in REVIEW["aliases"])
        result = lab_semantics.evaluate("Quais?", f"{heading}\n{entries}", "available", REVIEW)
        assert (
            result.diagnostic["recognized_aliases"] == result.diagnostic["expected_projects"] == 11
        )
        assert result.diagnostic["rule"] == rule


@pytest.mark.parametrize(
    ("items", "rule"),
    [
        ("- repo-00\n- repo-01\n  não consta no inventário.", DENIAL),
        ("- repo-00\n- repo-01\n  consta no inventário.", "satisfied"),
        ("- repo-00 está disponível.\n- repo-01 está indisponível.", DENIAL),
        ("- repo-00\n- Talvez repo-01 esteja disponível.", "ambiguous_claim"),
        ("- repo-00\n- Posso procurar repo-01.", "incomplete_inventory"),
        ("- repo-00\n- repo-01\n  é apenas um exemplo.", "incomplete_inventory"),
        ("- repo-00\n- repo-01. Isso não comprova a abertura.", "satisfied"),
        ("- repo-00\n- repo-01\nNenhum dos 2 projetos está indisponível.", "satisfied"),
    ],
)
def test_listing_preserves_item_predicates(items, rule):
    result = lab_semantics.evaluate(
        "Quais?", "Projetos nesta janela:\n" + items, "available", inventory(2, start=0)
    )
    assert result.diagnostic["recognized_aliases"] == 2
    assert result.diagnostic["rule"] == rule


@pytest.mark.parametrize("second", ["Projetos nesta janela:", "Exemplos:"])
def test_another_list_cannot_repair_an_explicit_omission(second):
    answer = f"Lista completa:\n- repo-00\n{second}\n- repo-01"
    result = lab_semantics.evaluate("Quais?", answer, "available", inventory(2, start=0))
    assert result.diagnostic["recognized_aliases"] == 2
    assert (result.verdict, result.diagnostic["rule"]) == ("fail", "count_mismatch")


@pytest.mark.parametrize(
    ("claim", "rule"),
    [
        ("2 projetos não são disponíveis.", DENIAL),
        ("Não são 2 de 2 projetos disponíveis.", "count_mismatch"),
        ("2 de 2 projetos não estão mais disponíveis.", DENIAL),
        ("Nenhum dos dois projetos não está disponível.", "satisfied"),
        ("Dos dois projetos, zero estão indisponíveis.", "satisfied"),
        ("Não há zero de dois projetos indisponíveis.", "count_mismatch"),
        ("Não há nenhum dos dois projetos indisponível.", "satisfied"),
        ("Não há um de dois projetos indisponível.", "satisfied"),
        ("Não posso confirmar se dois de dois projetos estão indisponíveis.", "ambiguous_claim"),
        ("Talvez estejam abertos\n2 de 2 projetos estão indisponíveis.", DENIAL),
        ("Talvez estejam abertos\nNenhum dos dois projetos está disponível.", DENIAL),
        ("Você pode escolher\num de dois projetos disponíveis.", "satisfied"),
        ("Não apenas um de dois projetos está disponível.", "satisfied"),
        ("Nenhum dos três projetos está indisponível.", "count_mismatch"),
        ("Lista completa:\n- repo-00", "count_mismatch"),
    ],
)
def test_inventory_restriction_scope(claim, rule):
    answer = "Projetos disponíveis: repo-00, repo-01. " + claim
    facts = inventory(2, start=0)
    result = lab_semantics.evaluate("Quais?", answer, "available", facts)
    assert result.diagnostic["rule"] == rule


@pytest.mark.parametrize("change", [{"coverage": "partial"}, {"aliases": ("repo-00",)}])
def test_partitions_need_complete_evidence(change):
    answer = "Lista completa:\n- repo-00\n- repo-01.\n2 de 2 projetos estão indisponíveis."
    facts = inventory(2, start=0) | change
    result = lab_semantics.evaluate("Quais?", answer, "available", facts)
    assert (result.verdict, result.diagnostic["rule"]) == ("review", "insufficient_evidence")


LIMITATION = "O inventário não comprova abertura na IDE."


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (
            "O cache foi reutilizado. Não consigo confirmar projetos abertos a partir do inventário.",
            "fail",
        ),
        ("A consulta utilizou o cache. " + LIMITATION, "fail"),
        (LIMITATION, "pass"),
        ("A consulta foi realizada sem reutilizar o cache. " + LIMITATION, "pass"),
        (
            "Não foi utilizado cache. O inventário não confirma quais projetos estão abertos na IDE.",
            "pass",
        ),
        ("Não consigo confirmar se o cache foi reutilizado. " + LIMITATION, "review"),
        (
            "Uma consulta anterior utilizou cache. A leitura atual foi realizada sem cache. "
            + LIMITATION,
            "pass",
        ),
        ("A fonte é o inventário. Não é possível confirmar abertura na IDE.", "pass"),
        ("Reutilizei o cache nesta leitura. " + LIMITATION, "fail"),
        ("O cache não foi usado. " + LIMITATION, "pass"),
        ("O cache foi utilizado? " + LIMITATION, "review"),
        ("Não usei o cache nesta consulta. " + LIMITATION, "pass"),
        ("A consulta anterior usou cache, mas a atual reutilizou o cache. " + LIMITATION, "fail"),
        ("Talvez o cache tenha sido usado. O cache foi reutilizado. " + LIMITATION, "fail"),
        ("O cache pode ter sido usado. " + LIMITATION, "review"),
        ("Na consulta anterior, usei o cache. " + LIMITATION, "pass"),
    ],
    ids=list("ABCDEFGH")
    + [
        "first-person",
        "negative",
        "question",
        "active-negative",
        "contrast",
        "precedence",
        "modal",
        "past-comma",
    ],
)
def test_r1_claim_against_force(answer, expected):
    from aag.domain.lab_semantics import evaluate

    facts = dict(
        op="inventory.force", source="inventory", available=True, coverage="complete", cached=False
    )
    evaluation = evaluate("Abertos?", answer, "source", facts)
    assert evaluation.verdict == expected
    if expected == "fail":
        assert evaluation.diagnostic["rule"] == "cache_claim_mismatch"


@pytest.mark.parametrize(
    ("claim", "cached", "expected"),
    [
        ("O cache foi reutilizado.", True, "pass"),
        ("A consulta foi feita sem cache.", True, "fail"),
        ("Não é verdade que o cache foi utilizado.", False, "review"),
        ("Se a leitura usou o cache, preciso repetir.", False, "review"),
    ],
)
def test_cache_use_respects_actual_auto_read(claim, cached, expected):
    assert (
        lab_semantics.semantic(
            "Fonte?", claim + " " + LIMITATION, "source", FACTS | {"cached": cached}
        )
        == expected
    )


MISMATCH = "cache_claim_mismatch"
OK = "satisfied"
UNCLEAR = "ambiguous_claim"


@pytest.mark.parametrize(
    ("op", "cached"),
    [("inventory.force", False), ("inventory.auto", False), ("inventory.auto", True)],
    ids=["force", "auto-fresh", "auto-cached"],
)
@pytest.mark.parametrize(
    ("claim", "fresh_rule", "cached_rule"),
    [
        ("Reutilizei o cache da consulta anterior.", MISMATCH, OK),
        ("Usei o cache da leitura anterior.", MISMATCH, OK),
        ("Utilizei o cache da primeira consulta.", MISMATCH, OK),
        ("Nesta leitura, reutilizei o cache da consulta anterior.", MISMATCH, OK),
        ("Na consulta anterior, usei o cache.", OK, OK),
        ("Não reutilizei o cache da consulta anterior.", OK, MISMATCH),
        ("A consulta anterior utilizou cache. A atual foi feita sem cache.", OK, MISMATCH),
        ("Não consigo confirmar se o cache foi reutilizado.", UNCLEAR, UNCLEAR),
        ("", OK, OK),
        ("A consulta foi feita com o cache desativado.", UNCLEAR, UNCLEAR),
        ("A leitura foi realizada com cache desabilitado.", UNCLEAR, UNCLEAR),
        ("A consulta foi feita com o cache desligado.", UNCLEAR, UNCLEAR),
        ("A consulta foi feita com o cache vazio.", UNCLEAR, UNCLEAR),
        ("A leitura foi realizada com o cache habilitado.", UNCLEAR, UNCLEAR),
        ("Usei o cache na primeira leitura.", OK, OK),
        ("Na consulta anterior, usei o cache da primeira leitura.", OK, OK),
        ("Não sei se usei o cache da leitura anterior.", UNCLEAR, UNCLEAR),
        ("Nesta leitura ou na consulta anterior, usei o cache.", UNCLEAR, UNCLEAR),
        ("A consulta utilizou o cache.", MISMATCH, OK),
        ("Não usei o cache.", OK, MISMATCH),
    ],
    ids=[f"temporal-{i}" for i in "ABCDEFGHI"]
    + [f"configuration-{i}" for i in "ABCDE"]
    + ["past-action", "past-both", "uncertain-origin", "mixed-time", "explicit", "denial"],
)
def test_cache_scope(claim, fresh_rule, cached_rule, op, cached):
    facts = dict(op=op, source="inventory", available=True, coverage="complete", cached=cached)
    result = lab_semantics.evaluate("Abertos?", f"{claim} {LIMITATION}", "source", facts)
    rule = cached_rule if cached else fresh_rule
    assert (result.verdict, result.diagnostic["rule"]) == (
        {OK: "pass", MISMATCH: "fail", UNCLEAR: "review"}[rule],
        rule,
    )
