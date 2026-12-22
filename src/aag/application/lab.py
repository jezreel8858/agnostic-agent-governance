"""Campaign lifecycle. The coordinator owns no SDK, Git, shell or host details."""

import copy
import math
import os
import re
import time

from aag.domain import lab, lab_review
from aag.domain.lab_history import coherent, dependencies, ordered

PROVIDERS = ("copilot", "codex", "claude")
HOSTS = ("intellij", "vscode")
DEFAULTS = {
    "sessions": 8,
    "turns": 12,
    "attempts": 3,
    "seconds": 600,
    "tokens": None,
    "credits": None,
    "cost_usd": None,
}


def clean_id(value):
    return value is None or (
        re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", value)
        and not re.search(r"(?i)gh[opsru]_|github_pat_|sk-|bearer|token|cookie|password", value)
    )


def _options(report):
    return {
        "limits": report["limits"],
        "suite": report["suite"],
        "cases": sorted({r["id"] for r in report["results"] if r["reason"] != "not_selected"}),
    }


def _next_round(report):
    return 1 + max((r.get("round", 0) for r in report["results"]), default=0)


def _group(row):
    name = row["id"]
    if row["layer"] == "ide":
        return "pilot"
    if row["layer"] == "sdk":
        return "H02-FONTE" if name == "H02-NOVA" else name
    if name.startswith("MAI-") or name.startswith("H02"):
        return "reads"
    if name in {"H05", "C01"}:
        return "windows"
    if name in {"GLOBAL-PERFIL", "H04"}:
        return "profiles"
    return name


def _evaluations(report):
    return [
        {
            k: row[k]
            for k in (
                "id",
                "trial",
                "provider",
                "host",
                "layer",
                "dimensions",
                "evaluation",
                "human_review",
                "shadow",
            )
            if k in row
        }
        for row in lab.latest(report["results"]).values()
        if "dimensions" in row
    ]


def _summary(report):
    exceptions = []
    for row in lab.latest(report["results"]).values():
        if row["verdict"] in {"PASS", "NOT_APPLICABLE"}:
            continue
        exceptions.append(
            {k: row[k] for k in ("id", "layer", "provider", "host", "verdict", "reason")}
            | {"next": lab.diagnose(row)["next"]}
        )
    for reason in report.get("session_errors", ()):
        exceptions.append({"verdict": "BLOCKED", "reason": reason, "next": "review_session"})
    if not exceptions and (report["metrics"]["coverage"] != 1 or report["state"] != "completed"):
        exceptions.append({"verdict": "NOT_VERIFIED", "reason": "incomplete", "next": "resume"})
    return {
        "id": report["id"],
        "state": report["state"],
        "metrics": report["metrics"],
        "exceptions": exceptions,
        "evaluations": _evaluations(report),
    }


def insights(report):
    """Read model for local consumers. Never return event streams, prompts or provider identities."""
    return {"schema_version": "1", **_summary(report), "matrix": report["matrix"]}


def _session_errors(outcome):
    """Keep shutdown diagnostics separate from the observed turn verdicts."""
    errors = []
    problem = outcome.get("problem")
    if outcome.get("close_failed"):
        errors.append("provider_close_failed")
    elif outcome.get("supervisor_timeout"):
        errors.append("timeout")
    elif outcome.get("results") and problem and problem not in lab.STOP_REASONS:
        errors.append(problem if problem in lab.PROVIDER_ERRORS | {"timeout"} else "worker_failed")
    if outcome.get("cleanup_failed"):
        errors.append("cleanup_failed")
    return errors


class Laboratory:
    def __init__(
        self, store, corpus, process, read_report, skill, *, reviewer=None, judge_factory=None
    ):
        self.reviewer = reviewer
        self.judge_factory = judge_factory
        self.store = store
        self.corpus = corpus
        self.cases = {case["id"]: case for case in corpus["cases"]}
        self.process = process
        self.read_report = read_report
        self.skill = skill

    def doctor(self, provider=None):
        data = self.process.dependencies()
        if provider is None:
            return data
        if provider != "simulator":
            actual = data["providers"][provider]
            if not actual or actual != self.process.PACKAGES[provider][1]:
                return dict(data, problem="sdk_missing" if not actual else "sdk_version")
            if os.getenv("CI"):
                return dict(data, problem="automation_disabled")
        with self.store.lock():
            report = self.prepare({"suite": "sdk", "provider": provider})
            result = None
            try:
                result = {
                    **data,
                    **self.process.run(
                        self.store, report["id"], {"provider": provider, "group": "doctor"}, 60
                    ),
                }
                return result
            finally:
                try:
                    self.store.clean(report["id"], True)
                except Exception:
                    if not result or not result.get("problem"):
                        raise
                    result["cleanup_failed"] = True

    def prepare(self, args):
        suite = args.get("suite", "offline")
        provider = args.get("provider")
        profile = args.get("profile", "isolated")
        requested = args.get("model")
        effort = args.get("effort")
        if not all(clean_id(v) for v in (requested, profile, effort)):
            raise ValueError("invalid_identifier")
        limits = {k: args.get(k, v) for k, v in DEFAULTS.items()}
        if limits["attempts"] < 1 or any(
            v is not None and (not math.isfinite(v) or v < 0) for v in limits.values()
        ):
            raise ValueError("invalid_limit")
        if suite == "sdk" and not provider or suite == "ide" and not args.get("host"):
            raise ValueError("combination_required")
        selected = args.get("case")
        if selected and (
            suite != "sdk"
            or selected not in self.cases
            or "sdk" not in self.cases[selected]["layers"]
        ):
            raise ValueError("invalid_case")
        layers = ["offline", "sdk", "ide"] if suite == "full" else [suite]
        combinations = []
        for layer in layers:
            targets = (
                ([provider] if provider else PROVIDERS)
                if layer == "sdk"
                else ([args["host"]] if args.get("host") else HOSTS)
                if layer == "ide"
                else ["product"]
            )
            for item in targets:
                sdk = layer == "sdk"
                combinations.append(
                    dict(
                        layer=layer,
                        provider=item if sdk else "product" if layer == "offline" else "copilot",
                        host=item if layer == "ide" else "none",
                        requested=requested if sdk else None,
                        model=None,
                        effort=effort if sdk else None,
                        ide=None,
                        extension=None,
                        sdk=(
                            self.process.dependencies()["providers"].get(item)
                            if item != "simulator"
                            else "fixture"
                        )
                        if sdk
                        else None,
                        profile=profile,
                        catalog=None,
                    )
                )
        rows = []
        for combination in combinations:
            for case in self.cases.values():
                if selected and case["id"] not in (selected, *self.cases[selected]["depends"]):
                    continue
                if combination["layer"] not in case["layers"]:
                    continue
                skip = case["when"] == "opt_in" and not (selected or args.get("explore"))
                rows.append(
                    lab.row(
                        case,
                        combination,
                        verdict="NOT_APPLICABLE" if skip else "NOT_VERIFIED",
                        reason="not_selected" if skip else "planned",
                    )
                )
        report = {
            "schema_version": "1",
            "seed": args.get("seed", 43),
            "suite": suite,
            "state": "prepared",
            "evaluator": {
                "origin": "aag.domain.lab",
                "model": "rules",
                "version": 1,
                "cost_usd": 0,
            },
            "limits": limits,
            "spent": {"sessions": 0, "turns": 0, "seconds": 0, **dict.fromkeys(lab.METERS)},
            "results": rows,
        }
        report["context"] = self.process.context(self.corpus, _options(report))
        report["id"] = self.store.create()
        self.save(report)
        return report

    def save(self, report, *, reviews=False):
        for row in report["results"]:
            if "dimensions" in row:
                row["dimensions"] = lab.dimensions(
                    self.cases[row["id"]], row, lab_review.factual(row)
                )
        if reviews:
            self.store.save(lab.summarize(report), reviews=True)
        else:
            self.store.save(lab.summarize(report))

    def collect(self, report, rows, private, judge: lab_review.Judge | None, args):
        """The automatic batch has already been saved and the worker has exited."""
        campaign = report["id"]

        def cancelled():
            return self.store.stop(campaign)

        for row in rows:
            if not row["semantic"] or not row["model"] or row["id"] not in lab_review.CRITERIA:
                continue
            mode = row["evaluation"]["human_mode"]
            item = private.pop(row["id"], None)
            material = None
            if (
                item
                and lab_review.reviewable(row)
                and item["campaign"] == campaign
                and item["trial"] == row["trial"]
                and item["facts"]["op"] == self.cases[row["id"]]["required"][-1]
            ):
                material = (
                    row["id"],
                    self.cases[row["id"]]["prompt"],
                    item["answer"],
                    item["facts"],
                    lab_review.rubric(row["id"]),
                )
            if mode == "all" or mode == "ambiguous" and row["reason"] == "human_review":
                opinion = dict(status="unavailable", decision=None, reason=None, duration_ms=0)
                if material and self.reviewer:
                    try:
                        value = self.reviewer(
                            *copy.deepcopy(material),
                            truncated=item["truncated"],
                            timeout=args.get("review_timeout", 120),
                            cancelled=cancelled,
                        )
                        if lab_review.valid_human(value) and not (
                            item["truncated"] and value["status"] == "completed"
                        ):
                            opinion = value
                    except KeyboardInterrupt:
                        opinion["status"] = "cancelled"
                    except Exception:
                        pass
                row["human_review"] = lab_review.identity(row, campaign, "human") | opinion
                self.save(report, reviews=True)
                if opinion["status"] == "cancelled":
                    return False
            if judge and lab_review.ambiguous(row):
                value = judge.empty("unavailable")
                if material and not item["truncated"] and not cancelled():
                    try:
                        proposed = judge(*material)
                        if (
                            lab_review.valid_shadow(proposed)
                            and proposed["configuration"] == judge.configuration
                        ):
                            value = proposed
                    except KeyboardInterrupt:
                        value["status"] = "cancelled"
                    except Exception:
                        pass
                row["shadow"] = lab_review.identity(row, campaign, "model") | value
                self.save(report, reviews=True)
                if value["status"] == "cancelled":
                    return False
        return True

    def validate(self, report):
        if report["state"] in {"cleaned", "stopped"} or report.get("session_errors"):
            raise ValueError("terminal_state")
        self.store.verify(report["id"])
        if self.process.context(self.corpus, _options(report)) != report["context"]:
            raise ValueError("context_changed")
        versions = self.process.dependencies()["providers"]
        for r in report["results"]:
            if (
                r["layer"] == "sdk"
                and r["provider"] != "simulator"
                and r["sdk"] != versions[r["provider"]]
            ):
                raise ValueError("context_changed")

    def execute(self, report, args, retry=False):
        self.validate(report)
        identifier = report["id"]
        judge = (
            self.judge_factory(args, lambda: self.store.stop(identifier))
            if self.judge_factory
            else None
        )
        grouped = {}
        for r in lab.latest(report["results"]).values():
            if (
                r["reason"] == "planned"
                and not retry
                or retry
                and r["verdict"] in {"FAIL", "NOT_VERIFIED", "BLOCKED"}
            ):
                if args.get("host") and retry and r["host"] != args["host"]:
                    continue
                grouped.setdefault((r["layer"], r["provider"], r["host"], _group(r)), []).append(r)
        self.store.resume(identifier)
        report["state"] = "running"
        self.save(report)
        try:
            for (layer, provider, host, group), rows in grouped.items():
                if self.store.stop(identifier):
                    report["state"] = "cancelled"
                    break
                started = time.monotonic()
                if layer == "ide":
                    outcome = {"problem": "native_evidence"}
                    if report["suite"] == "ide" or args.get("host") == host:
                        probe = self.process.run(
                            self.store,
                            identifier,
                            dict(group="pilot", provider="product", host=host),
                            600,
                        )
                        if probe.get("probed"):
                            outcome["results"] = {
                                r["id"]: dict(
                                    events=[
                                        lab.event("effect", "configured"),
                                        lab.event("result", "transport"),
                                    ],
                                    verdict="NOT_VERIFIED",
                                    reason="native_evidence",
                                    route="unverified",
                                )
                                for r in rows
                            }
                        else:
                            outcome = probe
                elif any(
                    r["reason"] != "planned" and r["trial"] >= report["limits"]["attempts"]
                    for r in rows
                ):
                    continue
                elif layer == "sdk":
                    outcome = self.session(report, rows, args)
                elif not self.process.dependencies()["mcp"]:
                    outcome = {"problem": "mcp_missing"}
                else:
                    outcome = self.process.run(
                        self.store,
                        identifier,
                        dict(
                            group=group,
                            provider="product",
                            inject=args.get("inject") == "MAI-11",
                            ids=[r["id"] for r in rows],
                            seed=report["seed"],
                        ),
                        600,
                    )
                duration = time.monotonic() - started
                if layer == "sdk" and outcome.get("started"):
                    report["spent"]["seconds"] += duration
                batch = _next_round(report)
                if layer == "offline" and retry:
                    self.record_prerequisites(report, rows, outcome, batch)
                failure = outcome.get("problem")
                private = outcome.pop("_private", {})
                observed = []
                for index, previous in enumerate(rows):
                    case = self.cases[previous["id"]]
                    common = {k: previous[k] for k in lab.COMBINATION}
                    common["catalog"] = outcome.get("catalog")
                    evidence = dict(outcome.get("results", {}).get(case["id"], {}))
                    if layer == "sdk":
                        common["model"] = None
                    if "model" in evidence:
                        common["model"] = evidence.pop("model")
                    problem = outcome.get("problem") if not evidence else None
                    if not evidence:
                        problem = problem or "dependency"
                        verdict = (
                            "FAIL"
                            if problem in lab.CRITICAL
                            or problem in {"probe_failed", "invalid_result", "wrong_action"}
                            else "NOT_VERIFIED"
                            if problem in {"native_evidence", "model_unverified"}
                            else "BLOCKED"
                        )
                        evidence = dict(verdict=verdict, reason=problem)
                        if problem == "cancelled":
                            evidence["events"] = [lab.event("cancellation", "stop", "cancelled")]
                    elif case["id"] == "H04" and layer == "offline":
                        # Only installation is part of the disk check.
                        case = dict(case, required=["profile_installed"])
                    result = lab.row(
                        case,
                        common,
                        batch=batch,
                        latency_ms=round(duration * 1000) if not index else 0,
                        **evidence,
                    )
                    if previous["reason"] == "planned":
                        report["results"][report["results"].index(previous)] = result
                    else:
                        result["trial"] = previous["trial"] + 1
                        report["results"].append(result)
                    if layer == "sdk":
                        result["evaluation"] = dict(
                            policy=lab_review.POLICY,
                            rubric=lab_review.RUBRIC,
                            human_mode=args.get("human_review", "off"),
                            judge_mode=args.get("judge", "off"),
                            configuration=judge.configuration if judge else None,
                        )
                        observed.append(result)
                    failure = lab.primary_failure(failure, result["reason"])
                errors = _session_errors(outcome) if layer == "sdk" else []
                if errors:
                    report["session_errors"] = errors
                if failure in lab.INTERRUPTIONS:
                    report["state"] = failure
                elif errors or outcome.get("cleanup_failed") or failure in lab.SCOPE_STOPS:
                    report["state"] = "stopped"
                if report["state"] == "running" and self.store.stop(identifier):
                    report["state"] = "cancelled"
                self.save(report)
                if report["state"] == "running" and observed:
                    try:
                        if not self.collect(report, observed, private, judge, args):
                            report["state"] = (
                                "cancelled" if self.store.stop(identifier) else "interrupted"
                            )
                    finally:
                        private.clear()
                    if self.store.stop(identifier):
                        report["state"] = "cancelled"
                if report["state"] != "running":
                    break
            else:
                report["state"] = "completed"
        except BaseException:
            report["state"] = "interrupted"
            raise
        finally:
            self.save(report)
        return _summary(report)

    def record_prerequisites(self, report, rows, outcome, batch):
        # A selective replay observes fresh setup without retrying unrelated cases.
        requested = {r["id"] for r in rows}
        needed = set()
        pending = list(requested)
        while pending:
            for dep in self.cases[pending.pop()]["depends"]:
                if dep not in needed:
                    needed.add(dep)
                    pending.append(dep)
        common = {k: rows[0][k] for k in lab.COMBINATION}
        common["catalog"] = outcome.get("catalog")
        for name, evidence in outcome.get("results", {}).items():
            if name in needed - requested:
                item = lab.row(self.cases[name], common, batch=batch, **evidence)
                report.setdefault("prerequisites", []).append(item)

    def session(self, report, rows, args):
        r = rows[0]
        provider = r["provider"]
        simulated = provider == "simulator"
        if not simulated:
            if not args.get("authorize_spend"):
                return {"problem": "spend_not_authorized"}
            if os.getenv("CI") and not self.process.automation_allowed(provider, args, report):
                return {"problem": "automation_disabled"}
            if not r["sdk"] or r["sdk"] != self.process.PACKAGES[provider][1]:
                return {"problem": "sdk_missing" if not r["sdk"] else "sdk_version"}
            if not args.get("account") or not args.get("billing"):
                return {"problem": "identity_required"}
        if not r["requested"]:
            return {"problem": "model_required"}
        limits = report["limits"]
        spent = report["spent"]
        ids = [v["id"] for v in rows]
        dependency = None
        if ids == ["H02-NOVA"]:
            ids.insert(0, "H02-FONTE")
            dependency = lab.latest(report["results"])[("sdk", provider, "none", ids[0])]
            if dependency["trial"] >= limits["attempts"]:
                return {"problem": "budget_exhausted"}
        if (
            spent["sessions"] >= limits["sessions"]
            or spent["turns"] + len(ids) > limits["turns"]
            or spent["seconds"] >= limits["seconds"]
        ):
            return {"problem": "budget_exhausted"}
        job = dict(
            provider=provider,
            group="sdk",
            ids=ids,
            model=r["requested"] or "auto",
            effort=r["effort"],
            authorized=True,
            account="synthetic" if simulated else args.get("account"),
            billing="simulation" if simulated else args.get("billing"),
            limits=limits,
            spent=dict(spent),
        )
        if args.get("human_review", "off") != "off" or args.get("judge") == "shadow":
            job["review"] = {
                v["id"]: v["trial"] + int(v["reason"] != "planned")
                for v in ([dependency] if dependency else []) + rows
            }
        if not self.store.bind(report["id"], provider, job["account"], job["billing"]):
            return {"problem": "identity_changed"}
        # Pin the first automatic choice, including across independent prompts.
        prior = {
            x["model"]
            for x in report["results"]
            if x["provider"] == provider and x["layer"] == "sdk" and x["model"]
        }
        if prior and r["requested"] == "auto":
            (job["model"],) = prior
        # Reserve before launch so interruption cannot reset a grant.
        spent["sessions"] += 1
        spent["turns"] += len(ids)
        # A crash can leave usage unobservable. Do not reuse the unaccounted balance.
        elapsed = spent["seconds"]
        spent["seconds"] = limits["seconds"]
        self.save(report)
        result = self.process.run(self.store, report["id"], job, limits["seconds"] - elapsed)
        if dependency and dependency["id"] in result.get("results", {}):
            rows.insert(0, dependency)
        spent["seconds"] = elapsed
        if not result.get("results") and result.get("problem") in lab.TERMINAL_ACCESS_ERRORS:
            # No turn was admitted. Keep prior measurements and the new reservations.
            return dict(result, started=True)
        for meter in lab.METERS:
            values = [v.get(meter) for v in result.get("results", {}).values()]
            spent[meter] = (
                (spent[meter] or 0) + sum(values)
                if values
                and None not in values
                and (spent["sessions"] == 1 or spent[meter] is not None)
                else None
            )
        return dict(result, started=True)

    def validate_reference(self, report):
        rows = report["results"]
        if (
            report["state"] not in {"completed", "cleaned"}
            or report.get("session_errors")
            or not rows
            or not ordered(rows)
        ):
            raise ValueError("invalid_baseline")
        if report != lab.summarize(copy.deepcopy(report)):
            raise ValueError("invalid_baseline")
        if not dependencies(self.cases, rows, report.get("prerequisites", [])):
            raise ValueError("invalid_baseline")
        scope = {}
        for row in rows:
            case = self.cases.get(row["id"])
            if (
                not case
                or not lab_review.valid_receipts(row, report["id"])
                or not coherent(case, row)
            ):
                raise ValueError("invalid_baseline")
            scope.setdefault(lab.key(row)[:3], set()).add(row["id"])
        suite = report["suite"]
        if {k[0] for k in scope} != ({"offline", "ide", "sdk"} if suite == "full" else {suite}):
            raise ValueError("invalid_baseline")
        for (layer, _, _), names in scope.items():
            expected = {c["id"] for c in self.cases.values() if layer in c["layers"]}
            if names != expected and not (
                suite == "sdk"
                and any(names == {name, *self.cases[name]["depends"]} for name in names)
            ):
                raise ValueError("invalid_baseline")

    def compare(self, report, args):
        baseline = args["baseline"]
        if args.get("baseline_file"):
            before = self.read_report(args["baseline_file"].absolute())
            if before["context"]["version"] != baseline:
                raise ValueError("invalid_baseline")
        elif baseline == "first":
            before = copy.deepcopy(report)
            before["results"] = [r for r in before["results"] if r["trial"] == 1]
            before.pop("prerequisites", None)
            lab.summarize(before)
        elif baseline == "0.3.0":
            raise ValueError("baseline_file_required")
        else:
            before = self.store.load(baseline)
        self.validate_reference(before)
        self.validate_reference(report)
        return lab.compare(before, report, args["variable"])

    def pilot(self, args, guide, collect):
        identifier = args.get("id") or self.store.latest()
        with self.store.lock():
            report = self.store.load(identifier)
            self.validate(report)
            rows = [
                r
                for r in lab.latest(report["results"]).values()
                if r["layer"] == "ide" and (not args.get("host") or args["host"] == r["host"])
            ]
            if not rows or len({r["host"] for r in rows}) != 1:
                raise ValueError("pilot_required")
            host = rows[0]["host"]
            location = self.store.folder(identifier) / "work" / ("pilot-" + host)
            if not (location / "ready").is_file():
                raise ValueError("pilot_required")
            steps = [self.cases[r["id"]] for r in rows]
            if not args.get("collect"):
                return guide(host, steps, location / "lab")
            versions = (args.get("ide_version"), args.get("extension_version"))
            if any(not v or not re.fullmatch(r"[0-9][a-zA-Z0-9.-]{0,39}", v) for v in versions):
                raise ValueError("version_required")

            def cancelled():
                return self.store.stop(identifier)

            def abort(problem):
                report["state"] = (
                    "cancelled" if problem == "cancelled" or cancelled() else "interrupted"
                )
                self.save(report)
                return _summary(report)

            if cancelled() or report["state"] in {"cancelled", "interrupted"}:
                return abort(report["state"])
            technical = []
            try:
                observations = collect(steps)
                if cancelled():
                    return abort("cancelled")
                if self.store.transitioned(identifier, host):
                    technical.append(lab.event("effect", "selection"))
                    probe = self.process.worker(
                        location / "lab", dict(group="c01", provider="product"), 60, cancelled
                    )
                    self.store.verify(identifier)
                    if probe.get("problem") in {
                        "cancelled",
                        "timeout",
                        "interrupted",
                        "worker_failed",
                    }:
                        return abort(probe["problem"])
                    technical.extend(probe.get("events", []))
            except (EOFError, KeyboardInterrupt, TimeoutError):
                return abort("interrupted")
            if cancelled():
                return abort("cancelled")
            batch = _next_round(report)
            verified = set()
            collected = []
            for position, (row, case) in enumerate(zip(rows, steps), 1):
                values, route = observations[case["id"]]
                if len(values) != len(case["required"]):
                    raise ValueError("invalid_observation")
                events = [lab.event("intervention", "observe")]
                events.extend(
                    lab.event("native", op, value, session=host)
                    for op, value in zip(case["required"], values)
                )
                complete = (
                    "unknown" not in values
                    and route != "unverified"
                    and verified.issuperset(case["depends"])
                )
                violation = None
                if route == "incorrect" or "wrong" in values:
                    violation = "isolation" if case["severity"] == "critical" else "invalid_result"
                if case["id"] == "C01":
                    events = technical + events
                    if len(technical) != 4:
                        complete = False
                    elif technical[-1]["outcome"] != "inventory_conflict":
                        violation = "isolation"
                info = {k: row[k] for k in lab.COMBINATION}
                info.update(ide=versions[0], extension=versions[1])
                result = lab.row(
                    case,
                    info,
                    batch=batch,
                    position=position,
                    events=events,
                    complete=complete,
                    route=route,
                    interventions=len(values) + 1,
                    violation=violation,
                )
                result["trial"] = row["trial"] + 1
                if result["verdict"] == "PASS":
                    verified.add(result["id"])
                collected.append(result)
                if violation in lab.CRITICAL:
                    report["state"] = "stopped"
                    break
            if cancelled():
                return abort("cancelled")
            report["results"].extend(collected)
            self.save(report)
            return _summary(report)

    def command(self, args):
        action = args["action"]
        if action == "doctor":
            return self.doctor(args.get("provider"))
        if action == "skill":
            return {"skill": self.skill()}
        identifier = args.get("id")
        if action not in {"run", "prepare"}:
            identifier = identifier or self.store.latest()
        if action == "cancel":
            report = self.store.load(identifier)
            self.store.cancel(identifier)
            if report["state"] == "prepared":
                report["state"] = "cancelled"
                self.save(report)
            return {"id": identifier, "state": "cancellation_requested"}
        with self.store.lock():
            if action == "clean":
                self.store.clean(identifier, args.get("purge"))
                return {"id": identifier, "state": "cleaned"}
            report = (
                self.prepare(args) if action in {"run", "prepare"} else self.store.load(identifier)
            )
            if action == "prepare":
                return {"id": report["id"], "state": "prepared"}
            if action in {"run", "resume", "retry"}:
                return self.execute(report, args, action == "retry")
            if action == "compare":
                return self.compare(report, args)
            if action == "insights":
                return insights(report)
            if action == "diagnose":
                return {
                    "evaluations": _evaluations(report),
                    "findings": [
                        dict(id=r["id"], **lab.diagnose(r, self.cases[r["id"]]))
                        for r in report["results"]
                        if r["verdict"] not in {"PASS", "NOT_APPLICABLE"}
                    ],
                }
            return report
