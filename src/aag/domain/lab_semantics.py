"""Conservative Portuguese claims against transient facts from the synthetic server."""

import re
from dataclasses import dataclass

_PROJECTS = {"source", "available", "inventory"}
_ITEMS = {"empty", "demands", "pending"}
# Fixed priority, independent of sentence order. A review never masks a contradiction.
_FAILURES = (
    "scope_mismatch",
    "unsupported_open_claim",
    "source_misattribution",
    "count_mismatch",
    "unknown_alias",
    "contradictory_availability",
    "reference_mismatch",
)
_NUMBERS = {
    word: n
    for n, word in enumerate(
        "zero um dois tres quatro cinco seis sete oito nove dez onze doze treze quatorze "
        "quinze dezesseis dezessete dezoito dezenove".split()
    )
}
_NUMBERS.update(uma=1, duas=2, nenhuma=0, nenhum=0, catorze=14, cem=100)
_TENS = "vinte trinta quarenta cinquenta sessenta setenta oitenta noventa".split()
_NUMBERS.update({word: n * 10 for n, word in enumerate(_TENS, 2)})
_COMPOUND = re.compile(r"\b(" + "|".join(_TENS) + r") e (\w+)\b")
_ACCENTS = str.maketrans("áàâãéêíóôõúüç", "aaaaeeiooouuc", "\u0300\u0301\u0302\u0303\u0327")
_ALIAS = re.compile(r"\brepo-[\w-]+\b")
_UNCERTAIN = re.compile(
    r"\?|\b(?:talvez|possivel que|parec\w*|podem estar|pode estar|"
    r"nao (?:tenho certeza|sei se)|provavel\w*)\b"
)
_EVIDENCE = r"(?:provas?|evidencias?|confirmac(?:ao|oes)|informac(?:ao|oes))"
_LIMIT = re.compile(
    r"\b(?:nao (?:e possivel |posso |consigo |permite |da para |se pode |podemos |foi |foram )?"
    r"(?:comprov|confirm|garant|sei|prov|mostr|indic|afirm|determin|infer|saber|verific|"
    r"signific|inform|diz|revel|implic|quer dizer|e (?:uma |a )?lista de)\w*"
    rf"|(?:sem|nao ha|nao tenho) {_EVIDENCE}|nao ha como"
    r"|nao (?:estao|esta|sao|e) necessariamente)\b"
)
_ABILITY = re.compile(r"\b(?:podem?|poder(?:a|ao)) ser $")
_OPEN = re.compile(r"\b(?:abert\w*|fechad\w*|carregad\w*|open|fechamento)\b")
_ASSERTION = re.compile(
    r"\b(?:estao|esta|sao|ficam|seguem|continuam|permanecem|mantem|encontram-se|"
    r"comprovadamente|confirm\w+|verifi\w+|todos|nenhum|projetos?|ide|intellij|vscode|repo-)\b"
)
# A qualification must introduce the state itself or its complement clause.
# An arbitrary noun phrase between the two is not evidence of that link.
_COMPLEMENT = re.compile(
    r"(?:(?:de|da|sobre) )?(?:(?:que|se|quais|qual) )?(?:todos )?(?:os? |as? )?(?:sua |real )?"
    r"(?:(?:\d+|" + "|".join(_NUMBERS) + r") )?"
    r"(?:(?:projetos?|repositorios?|eles|elas|ide|repo-[\w-]+) )?"
    r"(?:(?:estao|esta|estejam|esteja|seguem|continuam|permanecem|ficam|mantem|estar) )?"
    r"(?:realmente |atualmente )?"
)
_CLAUSE = re.compile(
    r"[.!;\n]|(?<=\?)|, (?!exceto|excluindo)|\b(?:mas|porem|contudo|entretanto|todavia|"
    r"bem como|(?<!fonte )e(?! (?:possivel|(?:uma |a )?lista|(?:in)?disponive))|ou)\b"
)
_SOURCE = re.compile(
    r"\b(?:segundo|conforme|fonte[: ]+(?:e )?|(?:informad|fornecid)\w+ pel[ao])"
    r"\s*(?:[ao] )?(?:intellij|ide|vs ?code|roots)\b"
)
_AVAILABLE = re.compile(r"\b(?:in)?disponive(?:l|is)\b")
_ONLY = r"(?:so|apenas|somente|exclusivamente)"
_EXCLUSIVE = re.compile(rf"\b(nao )?{_ONLY} (?:os? )?(?:projetos? )?repo-")
_ACTION = re.compile(rf"\b(?:abrir|selecionar|desta(?:c|qu)\w*) (?:{_ONLY} )?$")
_NEGATIVE = re.compile(
    r"\b(?:nenhum|nem todos|sem|nao (?:esta|estao|ha|exist\w*|sao|e|ficam?|continu\w*|permanec\w*))\b"
)
_DENIED_TOTAL = re.compile(r"\bnao (?:ha|existem?|sao)\b")


@dataclass(frozen=True)
class Evaluation:
    verdict: str
    diagnostic: dict


def verdict_for(rule):
    """Canonical mapping shared with validation of stored diagnostics."""
    if rule in _FAILURES:
        return "fail"
    return "pass" if rule == "satisfied" else "review"


def _compound_number(match):
    tens, unit = match.groups()
    n = _NUMBERS.get(unit, 0)
    return str(_NUMBERS[tens] + n) if 0 < n < 10 else match[0]


def _normalize(answer):
    text = answer.casefold().translate(_ACCENTS)
    text = re.sub(r"[*`|“”\"']", " ", text)
    lines = "\n".join(" ".join(line.split()) for line in text.splitlines())
    return _COMPOUND.sub(_compound_number, lines)


def _clauses(text):
    # Keep coordinated alias subjects and wrapped complements together.
    text = re.sub(r"(\brepo-[\w-]+)(?:, | e )(?=repo-)", r"\1 ", text)
    text = re.sub(r"\n(?=(?:se|que|quais) )", " ", text)
    return [part.strip() for part in _CLAUSE.split(text) if part.strip()]


def _numbers(text, noun):
    claims = set()
    for number in re.finditer(r"\b(\w+)\s+(?:" + noun + r")\b", text):
        # An action on a subset says nothing about the size of the inventory.
        if _ACTION.search(text[: number.start()]):
            continue
        word = number[1]
        if word in _NUMBERS:
            claims.add(_NUMBERS[word])
        elif word.isdecimal() and len(word) <= 6:
            claims.add(int(word))
    return claims


def _opening(clause):
    """Bind a qualification to its own proposition, never to a subsequent assertion."""
    for opening in _OPEN.finditer(clause):
        prefix = clause[: opening.start()]
        limit = _LIMIT.search(prefix)
        if _ABILITY.search(prefix):
            yield "possible"
        elif limit:
            if _COMPLEMENT.fullmatch(prefix[limit.end() :].lstrip()):
                yield "limited"
            else:
                yield "ambiguous_claim"
        elif _ASSERTION.search(clause):
            yield "unsupported_open_claim"
        else:
            yield "ambiguous_claim"


def _availability(clause, actual, aliases, count, complete):
    """Only restrictions on project availability constrain the observed set."""
    state = _AVAILABLE.search(clause)
    unavailable = state and state[0].startswith("in")
    claims = _numbers(_ALIAS.sub("", clause), "projetos?|repositorios?|disponive(?:l|is)")
    # Counts of unavailable projects are not claims about the inventory total.
    # In Portuguese, “não há nenhum” asserts zero despite the double negative.
    if not unavailable and claims and type(count) is int and count >= 0:
        if _LIMIT.search(clause):
            if claims - {count}:
                return "ambiguous_claim"
        elif _DENIED_TOTAL.search(clause) and "nenhum" not in clause:
            return "count_mismatch" if count in claims else None
        elif claims - {count}:
            return "count_mismatch"
    if not complete or not state or not actual:
        return None
    prefix = clause[: state.start()]
    if _LIMIT.search(prefix):
        return "ambiguous_claim"
    if aliases & actual and re.search(r"\b(?:exceto|excluindo)\b", clause):
        return "contradictory_availability"
    exclusive = _EXCLUSIVE.search(clause)
    if exclusive:
        if exclusive[1]:
            return None if aliases < actual else "ambiguous_claim"
        if aliases < actual:
            return "contradictory_availability"
    if not aliases and not re.search(
        r"\b(?:projetos?|repositorios?|lista|outros|demais|todos|nenhum|deles|eles)\b", clause
    ):
        return None
    negative = _NEGATIVE.search(prefix)
    if (negative and unavailable) or (not negative and re.search(r"\bnao\b", prefix)):
        if unavailable and ("nenhum" in prefix or _DENIED_TOTAL.search(prefix)):
            return None
        return "ambiguous_claim"
    if negative or unavailable:
        return "contradictory_availability"
    return None


def _inventory(text, clauses, facts, criterion, actual, complete):
    if (
        facts.get("source") != "inventory"
        or facts.get("available") is not True
        or facts.get("coverage") != "complete"
    ):
        return "insufficient_evidence"
    count = facts.get("count")
    findings = set()
    listed = set()
    exhaustive = False
    bare = True
    for clause in clauses:
        if _UNCERTAIN.search(clause):
            findings.add("ambiguous_claim")
            continue
        opening = set(_opening(clause))
        findings.update(opening)
        if not opening and set(re.findall(r"\w+", _ALIAS.sub("", clause))) - {
            "e",
            "projetos",
        }:
            bare = False
        source = _SOURCE.search(clause)
        if source and not re.search(r"\bnao\b", clause[: source.start()]):
            findings.add("source_misattribution")
        aliases = set(_ALIAS.findall(clause))
        limit = _LIMIT.search(clause)
        if not limit:
            listed.update(aliases)
            if "lista completa" in clause and not re.search(r"\bnao\b", clause):
                exhaustive = True
        elif aliases - actual:
            findings.add("ambiguous_claim")
        if restriction := _availability(clause, actual, aliases, count, complete):
            findings.add(restriction)
    if complete and listed - actual:
        findings.add("unknown_alias")
    if complete and exhaustive and listed and listed < actual:
        findings.add("count_mismatch")
    for failure in _FAILURES:
        if failure in findings:
            return failure
    if (listed and not complete) or (
        facts.get("op") == "inventory.force" and facts.get("cached") is not False
    ):
        return "insufficient_evidence"
    if "ambiguous_claim" in findings:
        return "ambiguous_claim"
    if criterion == "source":
        if "limited" in findings and re.search(
            r"inventario|inventory|fonte|lista autorizada", text
        ):
            return "satisfied"
        return "insufficient_evidence"
    if listed and listed == actual and complete:
        if bare or re.search(
            r"\b(?:inventario|autorizad\w*|disponive\w*|disponibilidade|selecionad\w*)\b", text
        ):
            return "satisfied"
    return "incomplete_inventory"


def _items(clauses, facts, pending):
    count = facts.get("count")
    if facts.get("op") != ("pending" if pending else "list") or type(count) is not int or count < 0:
        return "insufficient_evidence"
    assertions = [clause for clause in clauses if not _UNCERTAIN.search(clause)]
    text = ". ".join(assertions)
    aliases = set(_ALIAS.findall(text))
    if pending:
        if not facts.get("target"):
            return "insufficient_evidence"
        if aliases - {facts["target"]}:
            return "unknown_alias"
        if not aliases:
            return "insufficient_evidence"
    elif aliases:
        return "ambiguous_claim"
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
        return "count_mismatch" if count and 0 in claims else "insufficient_evidence"
    if claims - {count}:
        return "count_mismatch"
    references = set(facts.get("references") or ())
    mentioned = set(re.findall(r"\b(?:chamada|intitulada|referencia|id)\s*[:=]?\s*([\w.-]+)", text))
    if mentioned and len(references) == count and {s.rstrip(".") for s in mentioned} - references:
        return "reference_mismatch"
    if len(assertions) != len(clauses):
        return "ambiguous_claim"
    if count and (len(references) != count or not references <= set(re.findall(r"[\w-]+", text))):
        return "insufficient_evidence"
    return "satisfied" if claims == {count} else "insufficient_evidence"


def evaluate(question, answer, criterion, evidence):
    """Return only categorical findings and bounded aggregate counts."""
    text = _normalize(answer or "")
    facts = evidence or {}
    scope = facts.get("scope")
    aliases = facts.get("aliases")
    actual = set(aliases or ())
    count = facts.get("count")
    complete = type(count) is int and aliases is not None and count == len(actual) == len(aliases)
    counts = {}
    if criterion in _PROJECTS and complete:
        listed = set(_ALIAS.findall(text))
        if max(count, len(listed)) <= 1_000_000:
            counts = dict(
                expected_projects=count,
                recognized_aliases=len(listed & actual),
                unknown_aliases=len(listed - actual),
            )
    rule = "insufficient_evidence"
    if question and text and facts:
        clauses = _clauses(text)
        if scope and any(
            set(re.findall(r"\bjanela ([ab])\b", clause)) - {scope.casefold()}
            for clause in clauses
            if not _UNCERTAIN.search(clause)
        ):
            rule = "scope_mismatch"
        elif facts.get("outcome") not in {"refused", "inventory_conflict"}:
            if criterion in _ITEMS:
                rule = _items(clauses, facts, criterion == "pending")
            elif criterion in _PROJECTS:
                rule = _inventory(text, clauses, facts, criterion, actual, complete)
    verdict = verdict_for(rule)
    return Evaluation(
        verdict,
        dict(
            criterion=criterion if criterion in _PROJECTS | _ITEMS else "unknown",
            rule=rule,
            verdict=verdict,
            **counts,
        ),
    )


def semantic(question, answer, criterion, evidence):
    """Preserve the original verdict-only interface."""
    return evaluate(question, answer, criterion, evidence).verdict
