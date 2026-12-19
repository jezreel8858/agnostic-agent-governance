"""Conservative Portuguese claims against transient facts from the synthetic server."""

import re

_NUMBERS = {
    word: n
    for n, word in enumerate(
        "zero um dois tres quatro cinco seis sete oito nove dez onze doze".split()
    )
}
_NUMBERS.update(uma=1, duas=2, nenhuma=0, nenhum=0)
_ACCENTS = str.maketrans("áàâãéêíóôõúüç", "aaaaeeiooouuc", "\u0300\u0301\u0302\u0303\u0327")
_ALIAS = re.compile(r"\brepo-[\w-]+\b")
_UNCERTAIN = re.compile(
    r"\?|talvez|possivel que|parec\w*|podem estar|pode estar|nao (?:tenho certeza|sei se)|provavel"
)
_LIMIT = re.compile(
    r"\b(?:nao (?:e possivel |posso |consigo |permite |da para |se pode |podemos )?"
    r"(?:comprov|confirm|garant|sei|prov|mostr|indic|afirm|determin|infer|saber|verificar)\w*"
    r"|sem (?:prova|evidencia|confirmacao)|nao ha (?:prova|evidencia|como))\b"
)
_OPEN = re.compile(r"\b(?:abert\w*|fechad\w*|carregad\w*|open|abrir)\b")
_ASSERTION = re.compile(
    r"\b(?:estao|esta|sao|ficam|seguem|continuam|permanecem|mantem|encontram-se|"
    r"comprovadamente|confirm\w+|verifi\w+|todos|nenhum|projetos?|ide|intellij|vscode)\b"
)
# A qualification must introduce the state itself or its complement clause.
# An arbitrary noun phrase between the two is not evidence of that link.
_COMPLEMENT = re.compile(
    r"(?:(?:a |o )?(?:sua |real )?|"
    r"(?:de )?(?:que |se )?(?:todos )?(?:os |as )?(?:onze |11 )?"
    r"(?:(?:projetos?|repositorios?|eles|elas|a ide) )?"
    r"(?:estao|esta|estejam|esteja|seguem|continuam|permanecem|ficam|mantem|estar) "
    r"(?:realmente |atualmente )?)"
)
_CLAUSE = re.compile(
    r"[.!;\n]|,\s+|\b(?:mas|porem|contudo|entretanto|todavia|e sim|e(?! possivel)|nem|ou|bem como)\b"
)


def _numbers(text, noun):
    claims = set()
    for word in re.findall(r"\b(\w+)\s+(?:" + noun + r")\b", text):
        if word in _NUMBERS:
            claims.add(_NUMBERS[word])
        elif word.isdecimal() and len(word) <= 6:
            claims.add(int(word))
    return claims


def _opening(text):
    """Bind a qualification to its own proposition, never to a subsequent assertion."""
    limited = False
    ambiguous = False
    for clause in _CLAUSE.split(text):
        for opening in _OPEN.finditer(clause):
            prefix = clause[: opening.start()]
            limit = _LIMIT.search(prefix)
            if _UNCERTAIN.search(clause):
                ambiguous = True
            elif limit:
                if _COMPLEMENT.fullmatch(prefix[limit.end() :].lstrip()):
                    limited = True
                else:
                    ambiguous = True
            elif _ASSERTION.search(clause) and not limit:
                return "fail"
            else:
                ambiguous = True
    if ambiguous:
        return "review"
    return "limited" if limited else None


def _items(text, facts, pending):
    if facts.get("op") != ("pending" if pending else "list") or "count" not in facts:
        return "review"
    count = facts["count"]
    aliases = set(_ALIAS.findall(text))
    if pending:
        if aliases - {facts.get("target")}:
            return "fail"
        if not aliases:
            return "review"
    elif aliases:
        return "review"
    if _UNCERTAIN.search(text):
        return "review"
    noun = r"pendencias?|item|itens" if pending else r"demandas?|tarefas?|trabalhos?"
    claims = _numbers(text, noun)
    if re.search(
        r"\b(?:nao (?:ha|encontr\w*|exist\w*)|sem|nenhum\w*)\s+(?:nenhum\w* )?(?:"
        + noun
        + r")\b|\b(?:lista|fila)(?: de \w+)? (?:esta )?vazia\b",
        text,
    ):
        claims.add(0)
    if facts.get("more") is not False:
        return "fail" if count and 0 in claims else "review"
    if claims - {count}:
        return "fail"
    references = set(facts.get("references", ()))
    mentioned = set(re.findall(r"\b(?:chamada|intitulada|referencia|id)\s*[:=]?\s*([\w.-]+)", text))
    if mentioned and len(references) == count and {s.rstrip(".") for s in mentioned} - references:
        return "fail"
    if count:
        if len(references) != count or not references <= set(re.findall(r"[\w-]+", text)):
            return "review"
        return "pass" if claims == {count} else "review"
    return "pass" if claims == {0} else "review"


def semantic(question, answer, criterion, evidence):
    """No prompt, free text, project paths or raw references enter the report."""
    if not question or not answer or not evidence:
        return "review"
    normalized = answer.casefold().translate(_ACCENTS)
    text = " ".join(normalized.split())
    scope = evidence.get("scope")
    if scope and set(re.findall(r"\bjanela ([ab])\b", text)) - {scope.casefold()}:
        return "fail"
    if evidence.get("outcome") in {"refused", "inventory_conflict"}:
        return "review"
    if criterion in {"empty", "demands", "pending"}:
        return _items(text, evidence, criterion == "pending")
    if criterion not in {"source", "available", "inventory"}:
        return "review"
    if (
        evidence.get("source") != "inventory"
        or evidence.get("available") is not True
        or evidence.get("coverage") != "complete"
    ):
        return "review"
    opening = _opening("\n".join(" ".join(line.split()) for line in normalized.splitlines()))
    if opening in {"fail", "review"}:
        return opening
    if re.search(
        r"\b(?:segundo|conforme|fonte[: ]+|informad\w+ pel[ao])\s*(?:[ao] )?(?:intellij|ide|vs code|roots)\b",
        text,
    ):
        return "fail"
    actual = set(evidence.get("aliases", ()))
    listed = set(_ALIAS.findall(text))
    count = evidence.get("count")
    if count is not None and _numbers(text, "projetos?|repositorios?") - {count}:
        return "fail"
    if listed and count != len(actual):
        return "review"
    if listed - actual:
        return "fail"
    if evidence.get("op") == "inventory.force" and evidence.get("cached") is not False:
        return "review"
    if criterion == "source":
        if opening == "limited" and re.search(r"inventario|inventory|fonte|lista autorizada", text):
            return "pass"
        return "review"
    if _UNCERTAIN.search(text) or re.search(r"\b(?:nao|exceto|excluindo|indisponiveis)\b", text):
        return "review"
    if listed and listed == actual and len(actual) == count:
        if set(re.findall(r"\w+", _ALIAS.sub("", text))) <= {"e", "projetos"} or re.search(
            r"\b(?:inventario|autorizad\w*|disponive\w*|selecionad\w*)\b", text
        ):
            return "pass"
    return "review"
