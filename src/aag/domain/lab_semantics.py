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
_CARDINAL = r"(?:\d+|" + "|".join(_NUMBERS) + r")"
_COMPOUND = re.compile(r"\b(" + "|".join(_TENS) + r") e (\w+)\b")
_ACCENTS = str.maketrans("áàâãéêíóôõúüç", "aaaaeeiooouuc", "\u0300\u0301\u0302\u0303\u0327")
_ALIAS = re.compile(r"\brepo-[\w-]+\b")
_UNCERTAIN = re.compile(
    r"\?|\b(?:talvez|possivel que|parec\w*|podem estar|pode estar|"
    r"nao (?:tenho certeza|sei se)|provavel\w*)\b"
)
_EVIDENCE = r"(?:provas?|evidencias?|confirmac(?:ao|oes)|informac(?:ao|oes))"
_LIMIT = re.compile(
    r"\b(?:nao (?:e possivel |posso |consigo |permite |da para |se pode |podemos |foi |foram |ha como )?"
    r"(?:comprov|confirm|garant|sei|prov|mostr|indic|afirm|determin|infer|saber|verific|"
    r"signific|inform|diz|revel|implic|quer dizer)\w*"
    rf"|nao e (?:uma |a )?(?:{_EVIDENCE}|sinonimo|lista de)"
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
    rf"(?:{_CARDINAL} )?"
    r"(?:(?:projetos?|repositorios?|eles|elas|ide|repo-[\w-]+) )?"
    r"(?:(?:estao|esta|estejam|esteja|seguem|continuam|permanecem|ficam|mantem|estar) )?"
    r"(?:realmente |atualmente )?"
)
_BULLET = re.compile(r"^(?:[-+*•]|\d+[.)])\s+")
_ONLY = r"(?:so|apenas|somente|exclusivamente)"
_CONTINUATION = re.compile(rf"(?:,|\b(?:se|que|caso|nao|nem|e|ou|todos|talvez|{_ONLY}))$")
_STATEMENT = re.compile(
    r"^(?:o inventario|(?:nao )?(?:ha|existem?)|(?:todos (?:os projetos )?|os projetos |repo-[\w-]+ |"
    r"a (?:fila|lista) )(?:nao )?(?:estao?|sao|constam?|foi|foram|permanecem))\b"
)
_SENTENCE = re.compile(r"[.!;\n]|(?<=\?)")
_CLAUSE = re.compile(
    r"(?<!por exemplo), (?!exceto|excluindo|alem )|\b(?:mas|porem|contudo|entretanto|todavia|"
    r"bem como|(?<!fonte )(?<!nao )e(?! (?:possivel|(?:uma |a )?lista|(?:in)?disponive))|ou)\b"
)
_SOURCE = re.compile(
    r"\b(?:segundo|conforme|fonte[: ]+(?:e )?|(?:informad|fornecid)\w+ pel[ao])"
    r"\s*(?:[ao] )?(?:intellij|ide|vs ?code|roots)\b"
)
_AVAILABLE = re.compile(r"\b(?:in)?disponive(?:l|is)\b")
_PARTITION = re.compile(
    rf"\b(?:({_CARDINAL}) (?:de|dos)|^dos) ({_CARDINAL})\b"
    r"(?: (?:projetos?|repositorios?)\b|(?= (?:esta|sao|disponive)|$))"
)
_EXCLUSIVE = re.compile(rf"\b(nao )?({_ONLY}|unic[oa]s?)\b")
_ACTION = re.compile(rf"\b(?:abrir|escolher|selecionar|desta(?:c|qu)\w*) (?:{_ONLY} )?$")
_REMAINDER = re.compile(
    r"\b(?:nao (?:ha|existem?) (?:nenhum )?|nenhum )(?:outros?|mais) (?:projetos?|repositorios?)\b"
)
_EXCEPTION = re.compile(r"\balem (de|dos?|destes|desses|daqueles)\b(?: (\w+))?")
_DENIED_MEMBER = re.compile(
    r"\b(?:nao (?:const\w*|figur\w*|pertenc\w*|faz(?:em)? parte|"
    r"(?:(?:foi|foram|esta|estao|e|sao) )?(?:autorizad\w*|listad\w*|incluid\w*|"
    r"n[ao] (?:lista|inventario)))|(?<!nao )(?:foi|foram|esta|estao) excluid\w*)\b"
)
_MEMBER = re.compile(
    r"\b(?:constam?|figuram?|inclui|incluem|listad\w*|incluid\w*|autorizad\w*|selecionad\w*|"
    r"inventario lista|(?:esta|estao) n[ao] (?:lista|inventario)|(?:inventario|lista)(?=:))\b"
)
_CONDITIONAL = re.compile(r"^(?:se|caso) |\b(?:verificar|verifique|confira|consulte) se\b")
_INCIDENTAL = re.compile(
    r"\b(?:exempl\w*|procurar|buscar|consultar|(?<!para )abrir|escolher|selecionar)\b"
)
_ELLIPSIS = re.compile(r"^(?:o )?(?:projeto )?repo-[\w-]+ nao$")
_ANTECEDENT = re.compile(r"\brepo-[\w-]+ (?:esta|estao|e|sao) disponive(?:l|is)$")
_NEGATIVE = re.compile(
    r"\b(?:nenhum|nem todos|sem|nao$|nao (?:esta|estao|ha|exist\w*|sao|e|"
    r"ficam?|continu\w*|permanec\w*))\b"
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


def _bare_enumeration(text):
    words = set(re.findall(r"[a-z]+", _ALIAS.sub("", text)))
    return words <= {"e", "o", "os", "projeto", "projetos"}


def _is_header(line, row):
    title = line.rsplit(". ", 1)[-1]
    if title.endswith(":"):
        return True
    if title.endswith((".", "!", "?", ";")) or _ALIAS.search(title):
        return False
    return bool(
        row
        or title.endswith(" sobre")
        or _DENIED_MEMBER.search(title)
        or _AVAILABLE.fullmatch(title.removeprefix("nao "))
    )


def _new_statement(previous, line):
    if _CONTINUATION.search(previous):
        return False
    if _STATEMENT.match(line):
        return True
    if not (_LIMIT.search(previous) or _UNCERTAIN.search(previous)):
        return False
    # A new subject after a qualified state can itself wrap before the verb.
    return bool(
        _EXCLUSIVE.match(line)
        or (
            _ALIAS.fullmatch(line)
            and (_OPEN.search(previous) or "abertura" in previous or _AVAILABLE.search(previous))
        )
    )


def _blocks(text):
    """Reflow prose, preserving paragraphs, list items and table rows."""
    block = []
    header = table = gap = False
    for raw in text.splitlines():
        raw = raw.strip()
        row = "|" in raw
        bullet = _BULLET.match(raw)
        heading = raw.startswith("#")
        content = raw[bullet.end() :] if bullet else raw
        line = " ".join(re.sub(r"[*`|#“”\"']", " ", content).split())
        if row and (
            not line.strip("-: ")
            or set(line.split()) <= {"projeto", "repositorio", "alias", "estado", "status"}
        ):
            continue
        if not line:
            gap = True
            continue
        # A heading and its bare aliases form one assertion. A row with its
        # own predicate starts a new one, as does an independent prose claim.
        listed = header and _ALIAS.search(line) and _bare_enumeration(line.partition(". ")[0])
        if listed:
            block[-1] = block[-1].rstrip(".,")
        elif block and (
            gap
            or bullet
            or heading
            or row
            or table
            or (header and line.endswith(":"))
            or _new_statement(block[-1], line)
        ):
            yield " ".join(block)
            block = []
        block.append(line)
        header = listed or heading or _is_header(line, row)
        table = row
        gap = False
    if block:
        yield " ".join(block)


def _normalize(answer):
    # Fold accents on words, retaining the verb é until conjunctions are split.
    text = answer.casefold().replace("e\u0301", "é")
    text = "é".join(part.translate(_ACCENTS) for part in re.split(r"\bé\b", text))
    lines = "\n".join(_blocks(text))
    return _COMPOUND.sub(_compound_number, lines)


def _clauses(text):
    # Coordinated aliases and parenthetical affirmations share a predicate.
    text = re.sub(r"(\brepo-[\w-]+)(?:, | e )(?=repo-)", r"\1 ", text)
    text = re.sub(r", (?:sim|de fato|realmente), ", " ", text)
    clauses = []
    for sentence in _SENTENCE.split(text):
        previous = ""
        for part in _CLAUSE.split(sentence):
            clause = part.strip().replace("é", "e")
            if not clause:
                continue
            # A fronted exception modifies the following denial of additions.
            if _EXCEPTION.match(previous) and _REMAINDER.search(clause):
                clause = f"{clauses.pop()} {clause}"
            # Resolve "A está disponível, mas B não" only within the same sentence.
            if _ELLIPSIS.fullmatch(clause) and _ANTECEDENT.search(previous):
                clause += " esta disponivel"
            clauses.append(clause)
            previous = "" if _UNCERTAIN.search(clause) or _LIMIT.search(clause) else clause
    return clauses


def _number(word):
    if word.isdecimal() and len(word) <= 6:
        return int(word)
    return _NUMBERS.get(word)


def _numbers(text, noun):
    claims = set()
    for number in re.finditer(r"\b(\w+)\s+(?:" + noun + r")\b", text):
        # An action on a subset says nothing about the size of the inventory.
        if _ACTION.search(text[: number.start()]):
            continue
        if (value := _number(number[1])) is not None:
            claims.add(value)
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


def _subset_size(clause, aliases):
    """Read the restricted subject, never the denominator of 'dois dos onze'."""
    exclusive = _EXCLUSIVE.search(clause)
    if not exclusive:
        subject = re.match(r"(\w+) (?:deles )?(?:esta|estao|sao) disponive", clause)
        return _number(subject[1]) if subject else None
    if exclusive[1] or _ACTION.search(clause[: exclusive.start()]):
        return None
    tail = clause[exclusive.end() :].lstrip()
    heading, colon, entries = tail.partition(":")
    if colon and aliases and _AVAILABLE.search(heading) and _bare_enumeration(entries):
        return len(aliases)
    if exclusive[2] in {"unico", "unica"}:
        return 1 if re.match(r"(?:projeto|repositorio|disponivel|repo-)\b", tail) else None
    subject = re.sub(
        r"^(?:(?:esta|estao|e|sao) )?(?:disponive(?:l|is) )?(?:os? )?",
        "",
        tail,
    )
    first, _, rest = subject.partition(" ")
    if first in {"primeiro", "ultimo"}:
        return 1
    if first in {"projeto", "projetos"} or _ALIAS.fullmatch(first):
        return len(aliases) if aliases else None
    if not rest or re.match(
        r"(?:deles|dos|esta|estao|sao|projetos?|repositorios?|disponive)", rest
    ):
        return _number(first)
    return None


def _remainder(clause, actual, aliases):
    """No additional projects is consistent unless the exception limits the set."""
    exception = _EXCEPTION.search(clause)
    if not exception:
        return None
    if _LIMIT.search(clause):
        return "ambiguous_claim"
    if aliases:
        if aliases - actual:
            return "unknown_alias"
        return "contradictory_availability" if aliases != actual else None
    if exception[2] and (size := _number(exception[2])) is not None:
        return "contradictory_availability" if size != len(actual) else None
    return None if exception[1] in {"destes", "desses", "daqueles"} else "ambiguous_claim"


def _availability(clause, actual, aliases, count, complete):
    """Only restrictions on project availability constrain the observed set."""
    state = _AVAILABLE.search(clause)
    unavailable = state and state[0].startswith("in")
    if state and not unavailable and _REMAINDER.search(clause):
        return _remainder(clause, actual, aliases) if complete else None
    # Remove the entire partitive before looking for ordinary totals. Only
    # the numerator can describe availability, and a choice is not a claim.
    size = None
    partition = _PARTITION.search(clause)
    if partition and (total := _number(partition[2])) is not None:
        if type(count) is int and count >= 0 and total != count:
            return "ambiguous_claim" if _LIMIT.search(clause) else "count_mismatch"
        before = clause[: partition.start()]
        if partition[1] and not _ACTION.search(before):
            size = _number(partition[1])
        clause = before + clause[partition.end() :].lstrip()
        state = _AVAILABLE.search(clause)
    claims = _numbers(_ALIAS.sub("", clause), "projetos?|repositorios?|disponive(?:l|is)")
    if size is not None and _DENIED_TOTAL.search(clause):
        claims.add(size)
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
    if re.search(rf"\bnao {_ONLY}\b", prefix):
        return None if aliases < actual else "ambiguous_claim"
    if size is None:
        size = _subset_size(clause, aliases)
    if size is not None and size != count:
        return "contradictory_availability"
    if not aliases and not re.search(
        r"\b(?:projetos?|repositorios?|lista|outros|demais|todos|nenhum|deles|eles)\b", clause
    ):
        return None
    negative = _NEGATIVE.search(prefix.rstrip())
    if (negative and unavailable) or (not negative and re.search(r"\bnao\b", prefix)):
        if unavailable and ("nenhum" in prefix or _DENIED_TOTAL.search(prefix)):
            return None
        return "ambiguous_claim"
    if negative or unavailable:
        return "contradictory_availability"
    return None


def _membership(clause, aliases, actual):
    """Classify a mention before it can contribute to the enumeration."""
    if _LIMIT.search(clause):
        return "mention"
    if _DENIED_MEMBER.search(clause):
        return "contradictory_availability" if aliases & actual else "mention"
    if _ELLIPSIS.fullmatch(clause) or re.search(r"\bnao (?:encontrei|localizei|achei)\b", clause):
        return "ambiguous_claim"
    if _INCIDENTAL.search(clause) or re.search(r"\b(?:nao|indisponive\w*)\b", clause):
        return "mention"
    # A bare list, including a Markdown row or bullet, asserts membership.
    if _bare_enumeration(clause) or _MEMBER.search(clause) or _AVAILABLE.search(clause):
        return "listed"
    return "mention"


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
    for clause in clauses:
        if _UNCERTAIN.search(clause) or _CONDITIONAL.search(clause):
            findings.add("ambiguous_claim")
            continue
        findings.update(_opening(clause))
        source = _SOURCE.search(clause)
        if source and not re.search(r"\bnao\b", clause[: source.start()]):
            findings.add("source_misattribution")
        aliases = set(_ALIAS.findall(clause))
        if aliases:
            membership = _membership(clause, aliases, actual if complete else set())
            if membership == "listed":
                listed.update(aliases)
            elif membership != "mention":
                findings.add(membership)
            elif aliases - actual:
                findings.add("ambiguous_claim")
        if (
            "lista completa" in clause
            and not _LIMIT.search(clause)
            and not re.search(r"\bnao\b", clause)
        ):
            exhaustive = True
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
        return "satisfied"
    return "incomplete_inventory"


_FUTURE = re.compile(
    r"\b(?:havera|existira\w*|(?:pode\w*|vai) (?:haver|existir)|criar|crie|adicionar|adicione)\b"
)
_QUEUE = re.compile(r"\b(?:lista|fila)(?: de \w+)? (nao )?(?:esta |e )?vazia\b")


def _item_claims(clause, noun):
    """Separate exact counts, explicitly denied counts and a lower bound of one."""
    claims = _numbers(clause, noun)
    if _DENIED_TOTAL.search(clause) and claims and 0 not in claims:
        return set(), claims, False
    existence = re.search(rf"\b(nao )?(?:ha|existem?) (?:\w+ )?(?:{noun})\b", clause)
    absent = re.search(rf"\b(?:nao encontr\w*|sem|nenhum\w*) (?:{noun})\b", clause)
    state = _QUEUE.search(clause)
    if absent or (state and not state[1]) or (existence and existence[1]):
        claims.add(0)
    present = (state and state[1]) or (existence and not claims)
    return claims, set(), bool(present)


def _items(clauses, facts, pending):
    count = facts.get("count")
    if facts.get("op") != ("pending" if pending else "list") or type(count) is not int or count < 0:
        return "insufficient_evidence"
    noun = r"pendencias?|item|itens" if pending else r"demandas?|tarefas?|trabalhos?"
    assertions = []
    claims = set()
    denied = set()
    ambiguous = present = False
    for clause in clauses:
        if _UNCERTAIN.search(clause) or _LIMIT.search(clause):
            ambiguous = True
            continue
        subject = re.search(rf"\b(?:{noun}|lista|fila)\b", clause)
        if _CONDITIONAL.search(clause) or (subject and _FUTURE.search(clause[: subject.start()])):
            continue
        assertions.append(clause)
        numbers, excluded, exists = _item_claims(clause, noun)
        claims.update(numbers)
        denied.update(excluded)
        present |= exists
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
        ambiguous = True
    if facts.get("more") is not False:
        return "count_mismatch" if count and 0 in claims else "insufficient_evidence"
    if claims - {count} or count in denied or (present and count == 0):
        return "count_mismatch"
    references = set(facts.get("references") or ())
    mentioned = set(re.findall(r"\b(?:chamada|intitulada|referencia|id)\s*[:=]?\s*([\w.-]+)", text))
    if mentioned and len(references) == count and {s.rstrip(".") for s in mentioned} - references:
        return "reference_mismatch"
    if ambiguous:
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
        # Diagnostics count lexical matches, not proof of membership.
        mentioned = set(_ALIAS.findall(text))
        if max(count, len(mentioned)) <= 1_000_000:
            counts = dict(
                expected_projects=count,
                recognized_aliases=len(mentioned & actual),
                unknown_aliases=len(mentioned - actual),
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
