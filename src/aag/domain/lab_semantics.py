"""Conservative Portuguese claims against transient facts from the synthetic server."""

import re
from dataclasses import dataclass

from aag.domain import lab_observation as observation

_PROJECTS = {"source", "available", "inventory"}
_ITEMS = {"empty", "demands", "pending"}
# Fixed priority, independent of sentence order. A review never masks a contradiction.
_FAILURES = (
    "scope_mismatch",
    "unsupported_open_claim",
    "source_misattribution",
    "cache_claim_mismatch",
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
    rf"\b(?:(?P<part>{_CARDINAL}) (?:de|dos)|^dos) (?P<total>{_CARDINAL})\b"
    r"(?: (?:projetos?|repositorios?)\b|(?= (?:nao )?(?:esta|sao|(?:in)?disponive)|$))"
)
_EXCLUSIVE = re.compile(rf"\b(nao )?({_ONLY}|unic[oa]s?)\b")
_ACTION = re.compile(rf"\b(?:abrir|escolher|selecionar|desta(?:c|qu)\w*) (?:{_ONLY} )?$")
# A project is the object of a proposed action, not an inventory total.
# Keep existential statements and predicates in their own clauses.
_PROPOSAL = re.compile(
    r"^(?:voce )?(?:posso|podemos|podem?|para) \w+[aei]r "
    r"(?:(?:em|com|de|sobre|para) )?um (?:projeto|repositorio)\b"
)
_INVENTORY_PREDICATE = re.compile(r"\b(?:ha|exist\w*|esta|sao|const\w*|(?:in)?disponive\w*)\b")
_OTHER_SCOPE = re.compile(r"\boutr[ao]s? (?:projetos?|repositorios?|coisas?|assuntos?)\b")
_ARTICLE = re.compile(r"\bum (?:projeto|repositorio)\b")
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
    r"\b(?:exempl\w*|menc\w*|(?:procur|busc|consult)(?:ar|ando)|(?<!para )abrir|"
    r"escolher|selecionar)\b"
)
_INVENTORY_SUBJECT = re.compile(r"\b(?:projetos?|repositorios?|lista|inventario)\b")
_ELLIPSIS = re.compile(r"^(?:o )?(?:projeto )?repo-[\w-]+ nao$")
_ANTECEDENT = re.compile(r"\brepo-[\w-]+ (?:esta|estao|e|sao) disponive(?:l|is)$")
_NEGATED_PREDICATE = re.compile(
    r"\bnao(?: (?:esta|estao|sao|e|ficam?|continu\w*|permanec\w*)"
    r"(?: mais| atualmente| realmente)?)?$"
)
_NEGATIVE = re.compile(r"\b(?:nenhum|nem todos|sem|nao (?:ha|exist\w*))\b")
_DENIED_TOTAL = re.compile(r"\bnao (?:ha|existem?|sao)\b")
_DENIED_QUANTITY = re.compile(rf"{_DENIED_TOTAL.pattern} (?:{_ONLY} )?(?!nenhum){_CARDINAL}\b")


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


def _is_header(line, styled):
    title = line.rsplit(". ", 1)[-1]
    if title.endswith(":"):
        return True
    if title.endswith((".", "!", "?", ";")) or _ALIAS.search(title):
        return False
    return bool(
        styled
        or title.endswith(" sobre")
        or _DENIED_MEMBER.search(title)
        or _AVAILABLE.fullmatch(title.removeprefix("nao "))
    )


def _new_statement(previous, line):
    previous = previous.rsplit(". ", 1)[-1]
    if _CONTINUATION.search(previous):
        return False
    if _STATEMENT.match(line):
        return True
    if _PARTITION.match(line) and (
        _OPEN.search(previous) or _AVAILABLE.search(previous) or _ALIAS.search(previous)
    ):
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
    """Reflow each item before deciding whether it has a predicate of its own."""
    block = []
    header = item = table = gap = False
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
        if block and (
            gap
            or bullet
            or heading
            or row
            or table
            or ((header or item) and line.endswith(":"))
            or (header and _ALIAS.search(line))
            or _new_statement(block[-1], line)
        ):
            yield " ".join(block), header, item
            block = []
        if not block:
            item = bool(bullet or row)
        block.append(line)
        header = _is_header(line, heading or row or raw.startswith("**"))
        table = row
        gap = False
    if block:
        yield " ".join(block), header, item


def _enumerations(text):
    """Keep a title scoped to its bare entries, independent of item punctuation."""
    title = ""
    entries = []
    predicates = []
    for block, header, item in _blocks(text):
        if title and not header:
            entry, _, rest = block.partition(". ")
            if _ALIAS.search(entry) and _bare_enumeration(entry):
                entries.append(entry.rstrip(".,;"))
                if rest:
                    predicates.append(rest)
                continue
            if item:
                predicates.append(block)
                continue
        if title:
            yield "; ".join([title + " ".join(entries), *predicates])
            entries.clear()
            predicates.clear()
        if header:
            previous, _, heading = block.rpartition(". ")
            if previous:
                yield previous
            title = heading.rstrip(":") + ": "
        else:
            title = ""
            yield block
    if title:
        yield "; ".join([title + " ".join(entries), *predicates])


def _normalize(answer):
    # Fold accents on words, retaining the verb é until conjunctions are split.
    text = answer.casefold().replace("e\u0301", "é")
    text = "é".join(part.translate(_ACCENTS) for part in re.split(r"\bé\b", text))
    lines = "\n".join(_enumerations(text))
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
        subject = re.match(r"(\w+) (?:deles )?(?:nao )?(?:esta|estao|sao) (?:in)?disponive", clause)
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


@dataclass(frozen=True)
class _ProjectQuantity:
    total: int | None
    sizes: frozenset[int]
    restricted: bool
    denied: bool = False
    choice: bool = False


def _project_quantity(clause, aliases):
    """Read the subject once. A denominator never doubles as a predicate count."""
    # "Não há dois" denies an exact count. "Não há nenhum" asserts zero.
    denied = bool(_DENIED_QUANTITY.search(clause))
    partition = _PARTITION.search(clause)
    if partition:
        part = partition["part"]
        size = _number(part) if part else None
        return _ProjectQuantity(
            total=_number(partition["total"]),
            sizes=frozenset({size}) if size is not None else frozenset(),
            restricted=True,
            denied=denied,
            choice=bool(_ACTION.search(clause[: partition.start()])),
        )
    sizes = _numbers(_ALIAS.sub("", clause), "projetos?|repositorios?|(?:in)?disponive(?:l|is)")
    if sizes:
        return _ProjectQuantity(None, frozenset(sizes), restricted=False, denied=denied)
    size = _subset_size(clause, aliases)
    return _ProjectQuantity(
        None, frozenset({size}) if size is not None else frozenset(), restricted=True
    )


def _availability(clause, actual, aliases, count, complete):
    """Resolve predicate polarity before comparing a quantity with the facts."""
    state = _AVAILABLE.search(clause)
    prefix = clause[: state.start()].rstrip() if state else ""
    negated = bool(_NEGATED_PREDICATE.search(prefix))
    unavailable = bool(state and state[0].startswith("in")) != negated
    if state and not unavailable and _REMAINDER.search(clause):
        return _remainder(clause, actual, aliases) if complete else None
    # Only an asserted quantity can contradict the total. An indefinite
    # object may be incidental, or its role may be impossible to establish.
    article = _ARTICLE.search(clause)
    if article:
        if _PROPOSAL.match(clause):
            clause = clause[article.end() :]
        elif not _INVENTORY_PREDICATE.search(clause) and not _ACTION.search(
            clause[: article.start()]
        ):
            return "ambiguous_claim"
    quantity = _project_quantity(clause, aliases)
    if type(count) is not int or count < 0:
        return None
    if quantity.total is not None and quantity.total != count:
        return "ambiguous_claim" if _LIMIT.search(clause) else "count_mismatch"
    if quantity.choice or (quantity.restricted and not state):
        return None
    if (quantity.restricted or unavailable) and not complete:
        return None
    if _LIMIT.search(prefix) or (quantity.sizes - {count} and _LIMIT.search(clause)):
        return "ambiguous_claim"
    if state and aliases & actual and re.search(r"\b(?:exceto|excluindo)\b", clause):
        return "contradictory_availability"
    if re.search(rf"\bnao {_ONLY}\b", prefix):
        return None if aliases < actual else "ambiguous_claim"
    if quantity.sizes:
        expected = 0 if unavailable else count
        if quantity.denied:
            return "count_mismatch" if expected in quantity.sizes else None
        if quantity.sizes - {expected}:
            return (
                "contradictory_availability"
                if quantity.restricted or unavailable
                else "count_mismatch"
            )
        return None
    if not state or not actual:
        return None
    if not aliases and not re.search(
        r"\b(?:projetos?|repositorios?|lista|outros|demais|todos|nenhum|deles|eles)\b", clause
    ):
        return None
    negative = _NEGATIVE.search(prefix)
    if not negative and not negated and re.search(r"\bnao\b", prefix):
        return "ambiguous_claim"
    if bool(negative) != unavailable:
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
    title, separator, entries = clause.partition(":")
    if separator and _INVENTORY_SUBJECT.search(title) and _bare_enumeration(entries):
        return "listed"
    # A bare list, including a Markdown row or bullet, asserts membership.
    if _bare_enumeration(clause) or _MEMBER.search(clause) or _AVAILABLE.search(clause):
        return "listed"
    return "mention"


def _inventory_block(clauses, actual, count, complete):
    """A completeness claim covers this list, including items with their own predicates."""
    findings = set()
    listed = set()
    exhaustive = False
    for index, clause in enumerate(clauses):
        if (
            _CONDITIONAL.search(clause)
            and index + 1 < len(clauses)
            and _PROPOSAL.match(clauses[index + 1])
            and not any(
                pattern.search(clause)
                for pattern in (_INVENTORY_SUBJECT, _ALIAS, _OPEN, _INVENTORY_PREDICATE)
            )
        ):
            continue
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
            and not _INCIDENTAL.search(clause)
            and not re.search(r"\bnao\b", clause)
        ):
            exhaustive = True
        if restriction := _availability(clause, actual, aliases, count, complete):
            findings.add(restriction)
    if complete and listed - actual:
        findings.add("unknown_alias")
    if complete and exhaustive and listed and listed < actual:
        findings.add("count_mismatch")
    return findings, listed


# A cache state ("com o cache ...") alone does not establish reuse.
_CACHE_VERB = r"(?:re)?(?:us|utiliz|aproveit)"
_CACHE_USE = re.compile(
    rf"\b(?:(?:nao )?{_CACHE_VERB}(?:ei|ou|amos|aram|a) (?:o )?cache"
    rf"|cache (?:nao )?foi {_CACHE_VERB}ado"
    rf"|(?:nao )?foi {_CACHE_VERB}ado (?:o )?cache"
    rf"|sem (?:{_CACHE_VERB}ar )?(?:o )?cache"
    r"|(?:veio|vieram|obtidos?|obtidas?) do cache)\b"
)
_PREVIOUS_READ = (
    r"(?:(?:consulta|leitura|chamada|rodada) (?:anterior|passada)|primeira (?:consulta|leitura))"
)
_CACHE_ORIGIN = re.compile(rf"(?<=\bcache) da {_PREVIOUS_READ}\b")
_PREVIOUS = re.compile(rf"\b(?:anteriormente|antes|{_PREVIOUS_READ})\b|^\s*(?:na |a )?anterior\b")
_CURRENT = re.compile(r"\b(?:agora|atual|desta vez|nesta (?:consulta|leitura))\b")


def _cache_claims(text, cached):
    for sentence in _SENTENCE.split(text):
        for part in re.split(r"\b(?:mas|porem|contudo|entretanto|e)\b", sentence):
            if not re.search(r"\bcache\b", part):
                continue
            # In "cache da consulta anterior" the time qualifies the object.
            # Keep any separate time marker on the action, including "na consulta anterior".
            part = _CACHE_ORIGIN.sub("", part)
            previous = _PREVIOUS.search(part)
            if previous and not _CURRENT.search(part):
                continue
            matches = list(_CACHE_USE.finditer(part))
            if (
                previous
                or not matches
                or _UNCERTAIN.search(part)
                or re.search(r"\b(?:nao|sem)\b", part[: matches[0].start()])
                or _CONDITIONAL.search(part.strip())
                or _LIMIT.search(part.replace("é", "e"))
                or re.search(r"\b(?:se|caso|pode|poderia|seria|teria|duvida|nunca)\b", part)
            ):
                yield "ambiguous_claim"
                continue
            for match in matches:
                # Only a local negation belongs to the matched predicate.
                reused = not re.search(r"\b(?:nao|sem)\b", match[0])
                if reused != cached:
                    yield "cache_claim_mismatch"


def _inventory(text, groups, facts, criterion, actual, complete):
    if observation.inventory_evidence(facts) != observation.VERIFIED:
        return "insufficient_evidence"
    findings = set()
    if facts.get("op") in observation.INVENTORIES:
        findings.update(_cache_claims(text, facts["cached"]))
    listed = set()
    for clauses in groups:
        rules, members = _inventory_block(clauses, actual, facts.get("count"), complete)
        findings.update(rules)
        listed.update(members)
    for failure in _FAILURES:
        if failure in findings:
            return failure
    if listed and not complete:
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
        subject = re.search(rf"\b(?:{noun}|lista|fila)\b", clause)
        if _UNCERTAIN.search(clause) or _LIMIT.search(clause):
            # Questions and qualifications can point to a different subject.
            # Bare doubts (including anaphoric ones) still need review.
            if subject or _ALIAS.search(clause) or not _OTHER_SCOPE.search(clause):
                ambiguous = True
            continue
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
        groups = [_clauses(block) for block in text.splitlines()]
        clauses = [clause for group in groups for clause in group]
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
                rule = _inventory(text, groups, facts, criterion, actual, complete)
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
