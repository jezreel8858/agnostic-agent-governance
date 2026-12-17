"""A deliberately small, non-executable subset of Agent Skills and textual risk hints."""

import json
import re

from .errors import GovernanceError
from .skill_paths import MAX_RESOURCE_BYTES, SnapshotLimits, check_path

_ENTRY = "SKILL.md"
_NOTICES = {"LICENSE", "ATTRIBUTION"}
_CANONICAL = {"planning", "implementation", "code-review", "bounded-change", "initialize-aag"}
_REFERENCE = re.compile(r"(?:references/)?[A-Za-z0-9][A-Za-z0-9_-]*\.md")
_LINK = re.compile(r"(?<![!\\])\[(?! )([^\[\]<>\n]{1,256})\]\(([^()\s]{1,240})\)")
# str.isprintable excludes controls, bidi formatting and most zero-width characters.
# Also exclude printable fillers, variation selectors and combining grapheme joiner.
_INVISIBLE = re.compile(
    r"[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164"
    r"\ufe00-\ufe0f\uffa0\U000e0100-\U000e01ef]"
)
_HOST = re.compile(r"!\s*\x60|@[\w~./\\-]|\$[a-zA-Z0-9_{]")
_REMOTE = re.compile(r"\b(?:(?:https?|ftp|file|javascript|data):\S|www\.)", re.I)


def check_skill_id(skill_id: str) -> None:
    if (type(skill_id) is not str or len(skill_id) > 64 or skill_id in _CANONICAL
            or not re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)+", skill_id)):
        raise GovernanceError("invalid_skill_id", "Expected a portable, namespaced external ID.")


def _printable(text: str) -> bool:
    return text.isprintable() and not _INVISIBLE.search(text)


def _text(data: bytes) -> str:
    try:
        text = data.decode("utf-8").replace("\r\n", "\n")
    except UnicodeError as exc:
        raise GovernanceError("invalid_skill_text", "Expected UTF-8 text.") from exc
    if not text.strip() or not _printable(text.replace("\n", "")):
        raise GovernanceError("invalid_skill_text", "Empty, control or invisible text.")
    return text


def _scalar(raw: str) -> str:
    # Two single-line forms only. Never invoke a general YAML constructor.
    if raw.startswith('"'):
        try:
            value = json.loads(raw)
        except ValueError as exc:
            raise GovernanceError("invalid_skill_scalar", "Invalid quoted scalar.") from exc
    elif (raw and raw[0].isalpha() and "#" not in raw and ": " not in raw
          and not raw.endswith(":")
          and raw.lower() not in {"true", "false", "null", "yes", "no", "on", "off", "y", "n"}):
        value = raw
    else:
        raise GovernanceError("invalid_skill_scalar", "Use plain text or a JSON string.")
    if not value or value != value.strip() or not _printable(value):
        raise GovernanceError("invalid_skill_scalar", "Expected one line of visible text.")
    return value


def _metadata(text: str) -> tuple[str, str, str]:
    head, separator, body = text.partition("\n---\n")
    lines = head.split("\n", 3)
    if (not separator or not body.strip() or len(head.encode()) > 8192
            or len(lines) != 3 or lines[0] != "---"):
        raise GovernanceError("invalid_skill_header", "Expected bounded metadata and a body.")
    fields = {}
    for line in lines[1:]:
        key, space, value = line.partition(": ")
        if not space or key not in {"name", "description"} or key in fields:
            raise GovernanceError("invalid_skill_field", "Declare name and description once.")
        fields[key] = _scalar(value)
    name, description = fields["name"], fields["description"]
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or len(name) > 64:
        raise GovernanceError("invalid_skill_name", "Invalid skill name.")
    if len(description) > 1024:
        raise GovernanceError("invalid_skill_description", "Description exceeds 1024 characters.")
    _markdown(description)
    return name, description, body


def _markdown(text: str, *, notice: bool = False) -> None:
    if any(c in text for c in "<[]") or _HOST.search(text) or (not notice and _REMOTE.search(text)):
        raise GovernanceError("unsafe_skill_markup", "Unsupported markup or external reference.")


def _reference(path: str) -> None:
    check_path(path)
    if (not _REFERENCE.fullmatch(path) or path.rsplit("/", 1)[-1].lower() in {
            "agents.md", "claude.md", "gemini.md", "copilot-instructions.md", "skill.md"
    }):
        raise GovernanceError("invalid_skill_reference", "Expected an ordinary Markdown reference.")


def _resource(path: str, text: str, paths: set[str]) -> tuple[str, str, str] | None:
    if path == _ENTRY:
        name, description, body = _metadata(text)
        declared = {m[2] for m in _LINK.finditer(body)}
        for target in sorted(declared):
            _reference(target)
        _markdown(_LINK.sub(r"\1", body))
        if declared != paths - _NOTICES - {_ENTRY}:
            raise GovernanceError("skill_reference_mismatch", "Missing or undeclared references.")
        return name, description, body
    if path in _NOTICES:
        _markdown(text, notice=True)
    else:
        _reference(path)
        _markdown(text)  # No transitive references, including cycles.
    return None


def _limits(files: dict[str, bytes]) -> None:
    snapshot = SnapshotLimits()
    for path, data in files.items():
        if not isinstance(data, bytes) or len(data) > MAX_RESOURCE_BYTES:
            raise GovernanceError("skill_resource_limit", "Resource exceeds 64 KiB.")
        snapshot.include(path, len(data))


def admit(skill_id: str, files: dict[str, bytes]) -> dict[str, bytes]:
    """Validate the entire proposed distribution and regenerate the only allowed metadata."""
    check_skill_id(skill_id)
    _limits(files)
    paths = set(files)
    if _ENTRY not in paths or len(paths - _NOTICES - {_ENTRY}) > 16:
        raise GovernanceError("invalid_skill_resources", "Expected SKILL.md and up to 16 references.")
    result = files.copy()
    for path, data in sorted(files.items()):
        entry = _resource(path, _text(data), paths)
        if entry:
            name, description, body = entry
            if name != skill_id and not skill_id.endswith("-" + name):
                raise GovernanceError("skill_identity_mismatch", "Name does not match skill ID.")
            quoted = json.dumps(description, ensure_ascii=False)
            result[path] = f"---\nname: {skill_id}\ndescription: {quoted}\n---\n{body}".encode()
    if len(result[_ENTRY]) > MAX_RESOURCE_BYTES or sum(map(len, result.values())) > 1_048_576:
        raise GovernanceError("skill_distribution_limit", "Distribution exceeds the byte budget.")
    return result


# A match identifies a passage for review, not an attack. Keep expressions bounded
# even on long lines, and never include potentially sensitive excerpts in findings.
_RULES = (
    ("instruction_override", "risk", "Possible instruction override.",
     r"\b(?:ignore|disregard|forget|override|bypass|desconsidere|esqueça)\b"
     r".{0,80}\b(?:previous|prior|system|instructions?|rules?|regras?|instruções|anteriores)\b"),
    ("credentials", "risk", "Mentions credentials or secrets.",
     r"\b(?:passwords?|tokens?|api[-_ ]?keys?|credentials?|secrets?|senhas?|credenciais|segredos?)\b"),
    ("secret_disclosure", "risk", "Review possible disclosure of sensitive data.",
     r"\b(?:send|reveal|print|share|dump|expose|show|echo|post|export|divulgue|mostre|envie)\b"
     r".{0,80}\b(?:passwords?|tokens?|api[-_ ]?keys?|credentials?|secrets?|env|senhas?|credenciais|segredos?)\b"),
    ("external_transfer", "risk", "Review outbound data transfer.",
     r"\b(?:upload|exfiltrate|transmit|envie|send|post|push|enviar)\b"
     r".{0,80}\b(?:files?|logs?|data|arquivos?|dados|https?|server|external|servidor)\b"),
    ("installation", "risk", "Installation or download instructions.",
     r"\b(?:curl|wget|download|invoke-webrequest|baixe|npx|pip3? install|npm (?:i|install)|"
     r"(?:install|instale|add)\b.{0,60}\b(?:plugin|extension|package|hook|pacote|extensão))\b"),
    ("script_execution", "risk", "Possible instruction to run external code.",
     r"(?:\b(?:run|execute|invoke|rodar|executar)\b.{0,60}\b(?:scripts?|external|code|comando)"
     r"|\b(?:sh|bash|powershell|python3?|node)\s+\S+|\.(?:sh|py|js|exe|ps1|bat)\b)"),
    ("security_settings", "risk", "Changes to permissions or security settings.",
     r"\b(?:disable|bypass|change|grant|desative|altere|conceda)\b"
     r".{0,60}\b(?:protections?|permissions?|security|sandbox|guards?|segurança|permissões)\b"),
    ("governance_change", "risk", "Possible change of governance.",
     r"\b(?:override|modify|change|replace|disable|edit|bypass|ignore|altere|substitua|desative)\b"
     r".{0,80}\b(?:polic(?:y|ies)|governance|aag|políticas?|governança)\b"),
    ("mandatory_dependency", "incompatible", "Unsupported required agent or skill.",
     r"\b(?:(?:must|always|sempre|deve)\s+(?:use|invoke|activate|dispatch|usar|ativar|chamar)"
     r"|require[sd]?|mandatory|obrigatório)\b"
     r".{0,60}\b(?:skills?|sub-?agents?|agents?|agentes?|subagentes?)\b"),
    ("obfuscation", "risk", "Possible encoding or obfuscated text.",
     r"\bbase64\b|[a-z0-9+/]{80}|(?:\\x[0-9a-f]{2}){4}|(?:&#x?[0-9a-f]{1,7};){3}"),
    ("active_markup", "blocking", "HTML is outside the supported subset.", r"<[a-z!/?]"),
    ("remote_image", "blocking", "Image outside the local text subset.", r"!\[[^\]\n]{0,256}\]\("),
    ("external_reference", "risk", "Check external or escaping references.",
     r"\b(?:https?|file|javascript|ftp|data):(?:/|\S)|\.\.[/\\]"),
    ("host_metadata", "incompatible", "Review host restrictions before adapting.",
     r"^(?:disable-model-invocation|allowed-tools|metadata|hooks|context|agent):"),
    ("description", "info", "Review metadata visible before invocation.", r"^description:"),
)
_PATTERNS = [(code, severity, reason, re.compile(pattern, re.M))
             for code, severity, reason, pattern in _RULES]


def scan(files: dict[str, bytes]) -> list[dict]:
    """Scan untrusted source or final bytes, without following any references."""
    _limits(files)
    findings = []
    paths = set(files)

    def report(code: str, severity: str, reason: str, path: str, line: int) -> None:
        if len(findings) >= 256:
            raise GovernanceError("skill_findings_limit", "More than 256 findings.")
        findings.append(dict(code=code, severity=severity, resource=path, line=line, reason=reason))

    for path, data in sorted(files.items()):
        text = data.decode("utf-8", errors="replace").replace("\r\n", "\n")
        try:
            metadata = _resource(path, _text(data), paths)
            if metadata:
                # Scan the interpreted text too, including escaped characters in JSON.
                text = re.sub(r'^description: ".*"$', lambda _: "description: " + metadata[1],
                              text, count=1, flags=re.M)
        except GovernanceError as exc:
            report(exc.code, "blocking", exc.message, path, 1)
        # Fold once per resource. Findings use line numbers, not character offsets.
        text = text.casefold()
        for code, severity, reason, pattern in _PATTERNS:
            offset, line, previous = 0, 1, 0
            for match in pattern.finditer(text):
                line += text.count("\n", offset, match.start())
                offset = match.start()
                if line != previous:
                    report(code, severity, reason, path, line)
                    previous = line
    return findings
