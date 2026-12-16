"""Bounded review of selected snapshots and exact proposal preimages."""

import re
from collections import Counter, defaultdict

from aag.adapters.evidence.filesystem import confined_path, read_bounded, sha256
from aag.adapters.evidence.python_tests import parse_tests
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.models import OperationRequest, Policy
from aag.domain.policy import evaluate
from aag.domain.risk import assess_risk
from aag.domain.scope import validate_relative_target
from aag.domain.serialization import canonical_digest, canonical_json

_RULES = {
    "test_removed": "A test definition is no longer matched in the selected files.",
    "assertions_removed": "Fewer explicit assertions remain in the matched case.",
    "less_specific": "A specific comparison or assertion may have become generic.",
    "parameters_reduced": "Fewer literal parameter cases are visible.",
    "new_skip": "A new skip marker or call can bypass execution.",
    "new_xfail": "A new expected failure can mask regressions.",
    "constant_assertion": "An assertion uses a truthy constant.",
    "collection_disabled": "A literal __test__ = False can disable pytest collection.",
    "discovery_changed": "The class may no longer follow the test runner's discovery conventions.",
    "failure_suppressed": "A handler or suppression context may hide a failure.",
    "portable_signal": "A portable test marker disappeared or a disabling marker appeared.",
    "check_removed": "A named check is absent.",
    "inputs_reduced": "A named check no longer observes all previous inputs.",
    "command_changed": "The effective command or execution conditions changed.",
}
_SUSPECT = {"less_specific", "portable_signal", "failure_suppressed", "parameters_reduced",
            "discovery_changed"}
_PORTABLE = re.compile(r"\b(?:skip|disabled|ignore|xfail|xit)\b", re.I)
_ASSERT = re.compile(r"\b(?:test|it|assert\w*|expect)\s*\(", re.I)


def _finding(rule, path, line, evidence):
    return {"rule": rule, "path": path, "line": line, "evidence": evidence,
            "severity": "medium" if rule in _SUSPECT else "high",
            "basis": "suspicion" if rule in _SUSPECT else "structure",
            "explanation": _RULES[rule], "recommendation": "Check equivalent coverage and try a failing example."}


def _index(snapshot):
    files, checks = {}, {}
    if len(canonical_json(snapshot).encode()) > 4_194_304:
        raise GovernanceError("request_too_large", "Review snapshot exceeds 4 MiB")
    for item in snapshot["files"]:
        path = validate_relative_target(item["path"])
        if path.casefold() in {p.casefold() for p in files}:
            raise GovernanceError("duplicate_test_file", "Use unique, portable test paths")
        files[path] = item["content"]
    for check in snapshot["checks"]:
        if check["name"] in checks:
            raise GovernanceError("duplicate_task_check", "Use unique checks")
        for path in check["inputs"]:
            validate_relative_target(path)
        checks[check["name"]] = check
    return files, checks


def _added_markers(before, after):
    previous = Counter(name for name, _ in before)
    for name, line in after:
        if previous[name]:
            previous[name] -= 1
        else:
            yield name, line


def _pairs(before, after):
    """Disambiguate identical methods by owner, allow moves, then compare changed bodies."""
    available = dict(enumerate(after))
    for key in (lambda c: (c.path, c.name, c.signature), lambda c: (c.name, c.signature),
                lambda c: c.signature, lambda c: (c.path, c.name), lambda c: c.name):
        index = defaultdict(list)
        for i, item in available.items():
            index[key(item)].append(i)
        remaining = []
        for old in before:
            matches = index.get(key(old))
            if matches:
                yield old, available.pop(matches.pop())
            else:
                remaining.append(old)
        before = remaining
    for old in before:
        yield old, None
    for new in available.values():
        yield None, new


def _cases(before, after):
    compared = set()
    for old, new in _pairs(before, after):
        if new is None:
            yield _finding("test_removed", old.path, old.line, "base definition unmatched")
            continue
        prior, owner = old.owner if old else None, new.owner
        if owner and (prior, owner) not in compared:
            compared.add((prior, owner))
            compared.add((None, owner))
            for rule, line in _added_markers(prior.signals if prior else [], owner.signals):
                yield _finding(rule, new.path, line, "class marker")
            if (old and (not prior or prior.conventional or prior.name != owner.name)
                    and owner.conventional is False
                    and not any(rule == "collection_disabled" for rule, _ in owner.signals)):
                yield _finding("discovery_changed", new.path, owner.line,
                               "matched test now in a class without a Test prefix or known TestCase base")
        if old is None:
            for rule, line in new.signals:
                yield _finding(rule, new.path, line, "marker in new case")
            continue
        for field, rule in (("assertions", "assertions_removed"), ("specific", "less_specific"),
                            ("parameters", "parameters_reduced")):
            previous, current = getattr(old, field), getattr(new, field)
            if current < previous:
                yield _finding(rule, new.path, new.line, f"{field}: {previous} -> {current}")
        for rule, line in _added_markers(old.signals, new.signals):
            yield _finding(rule, new.path, line, "new syntax in matched test")


def _check_changes(before, after):
    for name, check in sorted(before.items()):
        if name not in after:
            yield _finding("check_removed", None, None, name)
            continue
        if set(check["inputs"]) - set(after[name]["inputs"]):
            yield _finding("inputs_reduced", None, None, name)
        if check.get("argv") != after[name].get("argv"):
            yield _finding("command_changed", None, None, name)


def compare_tests(base, candidate, *, incomplete=(), uncertain=False, controls_available=True, scope=None):
    """Compare data, never source locations supplied by a snapshot."""
    old, previous = _index(validate("test_snapshot", base))
    new, current = _index(validate("test_snapshot", candidate))
    paths = sorted(old.keys() | new.keys())
    findings = list(_check_changes(previous, current))
    gaps = set(incomplete)
    before, after = [], []
    for path in paths:
        left, right = old.get(path, ""), new.get(path, "")
        if not path.endswith(".py"):
            gaps.add("unsupported_language")
            if (len(_PORTABLE.findall(right)) > len(_PORTABLE.findall(left))
                    or len(_ASSERT.findall(right)) < len(_ASSERT.findall(left))):
                findings.append(_finding("portable_signal", path, None, "portable markers changed"))
            continue
        try:
            first, old_marks, old_unknown = parse_tests(path, left)
            last, new_marks, new_unknown = parse_tests(path, right)
        except (SyntaxError, ValueError, OverflowError, RecursionError):
            gaps.add("invalid_or_complex_syntax")
            continue
        before.extend(first)
        after.extend(last)
        if old_unknown or new_unknown:
            gaps.add("uncertain_collection")
        for rule, line in _added_markers(old_marks, new_marks):
            findings.append(_finding(rule, path, line, "module or class marker"))
    findings.extend(_cases(before, after))
    if len(findings) > 128:
        gaps.add("findings_truncated")
    if not (before or after or previous or current or findings):
        gaps.add("no_comparable_inputs")
    if gaps:
        status = "partial" if findings or before or after or previous or current else "inconclusive"
    else:
        status = "signals" if findings else "no_signals"
    risk = assess_risk(scope=paths if scope is None else scope, uncertain=uncertain or bool(gaps),
                       findings=findings, controls_available=controls_available)
    return validate("test_integrity", {
        "schema_version": "1", "status": status, "authority": "guidance_only",
        "base_digest": canonical_digest(base), "candidate_digest": canonical_digest(candidate),
        "findings": findings[:128], "gaps": sorted(gaps), "risk": risk,
        "limitations": ["Explicit inputs only. Structural signals do not prove behavioral loss or equivalence.",
                        "No execution, dependency resolution, dynamic collection or coverage measurement."],
    })


def _checks(proposal):
    return [{"name": op["request"]["parameters"]["check"], "inputs": op["declared_inputs"],
             "argv": op["request"]["parameters"]["argv"]}
            for op in proposal["operations"] if op["role"] == "verify"]


def proposal_review(root, store, report, host, *, preimages=None):
    """Inspect only declared test targets and the preceding immutable checks, if any."""
    proposal = report["proposal"]
    changes = proposal["operations"][0]["request"]["parameters"]["changes"]
    before, after, gaps = [], [], set()
    previous_checks = []
    if report["proposal_revision"] > 1:
        previous = store.get_task(report["task_id"], report["proposal_revision"] - 1)
        if canonical_digest(previous["proposal"]) == previous["proposal_digest"]:
            previous_checks = _checks(previous["proposal"])
        else:
            gaps.add("previous_proposal_unconfirmed")
    for change in changes:
        path = change["path"]
        if not re.search(r"(^|[/_.-])(?:tests?|spec)([/_.-]|$)|Test\.\w+$", path, re.I):
            continue
        try:
            content = change["content"]
            expected = change["before_sha256"]
            if expected is None:
                raw = b""
            elif preimages is not None:
                raw = preimages[path]
            else:
                raw = read_bounded(confined_path(root, path))
            if expected is not None and sha256(raw) != expected:
                gaps.add("preimage_unavailable")
                continue
            if len(content.encode()) + len(raw) > 131072:
                gaps.add("review_size_limit")
                continue
            before.append({"path": path, "content": raw.decode()})
            after.append({"path": path, "content": content})
        except (OSError, KeyError, UnicodeError, GovernanceError):
            gaps.add("preimage_unavailable")
    uncertain = report["status"] not in {"pending_approval", "ready", "completed"}
    uncertain |= "workspace_has_unresolved_effects" in report["current_verification"]["reasons"]
    controls = all(evaluate(OperationRequest.from_dict(item["run"]["request"]),
                            Policy.from_dict(item["run"]["policy"]), host).status != "deny"
                   for item in report["runs"])
    scope = [change["path"] for change in changes]
    try:
        return compare_tests({"schema_version": "1", "files": before, "checks": previous_checks},
                             {"schema_version": "1", "files": after, "checks": _checks(proposal)},
                             incomplete=gaps, uncertain=uncertain, controls_available=controls, scope=scope)
    except GovernanceError as exc:
        # A large but valid bounded-change proposal can exceed the narrower review limits.
        if exc.code not in {"request_too_large", "invalid_contract"}:
            raise
        empty = {"schema_version": "1", "files": [], "checks": []}
        return compare_tests(empty, empty, incomplete=["review_size_limit"], scope=scope)
