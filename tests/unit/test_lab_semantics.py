"""Synthetic inventory propositions. Stable case IDs link the two offline matrices."""

import unicodedata

import pytest

from aag.domain import lab_semantics


def inventory(size):
    return dict(
        op="inventory.auto",
        scope="A",
        source="inventory",
        available=True,
        coverage="complete",
        cached=False,
        aliases=tuple(f"repo-{i:02d}" for i in range(20, 20 + size)),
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
