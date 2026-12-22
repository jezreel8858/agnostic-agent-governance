"""Private child with sanitized output. Only installed code can select probes or providers."""

import asyncio
import contextlib
import json
import sys
from pathlib import Path

from aag.application.service import lab_channel, lab_inputs, lab_provider, lab_transport
from aag.interfaces import lab_product as product
from aag.interfaces.lab_fixtures import window
from aag.interfaces.lab_reads import isolation, read_control

rules, corpus, _ = lab_inputs()
cases = {c["id"]: c for c in corpus["cases"]}


async def product_run(root, job):
    group = job["group"]
    if group == "reads":
        return await read_control(root, job["inject"], job["ids"] == ["MAI-11"])
    if group == "windows":
        return await isolation(root)
    if group == "profiles":
        ops = product.profiles(root)
        return {
            "GLOBAL-PERFIL": [rules.event("effect", op) for op in ops],
            "H04": [rules.event("effect", "profile_installed")],
        }, None
    if group == "DISTRIBUTION":
        ops = product.distribution()
    elif group in ("LIFECYCLE", "MODULES"):
        lab = cases[group]["lab"]
        ops = product.change(root, corpus["templates"][lab], group == "MODULES", job["seed"])
    else:
        ops = {
            "INVENTORY": product.inventory,
            "ISOLATION": product.reservations,
            "PORTABLE": product.portable,
            "RECOVERY": product.recovery,
            "INTEGRITY": product.integrity,
        }[group](root)
    return {group: [rules.event("effect", op) for op in ops]}, None


def _stop_reason(exc):
    if isinstance(exc, KeyboardInterrupt):
        return "interrupted"
    return exc.args[0] if exc.args in (("timeout",), ("interrupted",)) else "cancelled"


def _worker_problem(exc, provider, requested=None):
    while isinstance(exc, BaseExceptionGroup):
        exc = exc.exceptions[0]
    if isinstance(exc, asyncio.CancelledError) and requested:
        return requested
    if isinstance(exc, (asyncio.CancelledError, KeyboardInterrupt)):
        return _stop_reason(exc)
    reason = "timeout" if isinstance(exc, TimeoutError) else str(exc)
    if reason in rules.STOP_REASONS | {
        "timeout",
        "effort_unavailable",
        "isolated_auth_unavailable",
        "model_unavailable",
        "invalid_result",
        "wrong_action",
    }:
        return reason
    return "probe_failed" if provider == "product" else "provider_unavailable"


class _Stop:
    """One worker, one session owner and at most one cancellable turn."""

    def __init__(self, path=None, capture=None):
        self.capture = capture
        self.path = path
        self.owner = asyncio.current_task()
        self.active = self.reason = None

    def poll(self):
        if self.path and not self.reason:
            try:
                value = self.path.read_bytes()
            except FileNotFoundError:
                return None
            # The supervisor opens the file exclusively before writing the code.
            if value:
                self.reason = (
                    value.decode() if value in {b"timeout", b"interrupted"} else "cancelled"
                )
        return self.reason

    async def monitor(self):
        while not self.reason:
            if self.poll():
                target = self.active or self.owner
                if not target.done():
                    target.cancel(self.reason)
                return
            await asyncio.sleep(0.2)

    async def turn(self, agent, bridge, case, model):
        self.active = asyncio.create_task(_turn(agent, bridge, case, model, self))
        try:
            return await self.active
        except asyncio.CancelledError:
            # A task cancelled before its coroutine first runs cannot classify itself.
            if not self.reason:
                raise
            return rules.failed_turn(bridge.events, bridge.violation, self.reason, **bridge.usage)
        finally:
            self.active = None


async def _turn(agent, bridge, case, model, stop=None):
    response = {}
    failure = None
    try:
        if stop and stop.poll():
            raise asyncio.CancelledError(stop.reason)
        response = await agent.turn(case["prompt"])
        if response.get("model") != model:
            failure = "identity_changed" if response.get("model") else "model_unverified"
    except (asyncio.CancelledError, KeyboardInterrupt) as exc:
        failure = (stop and stop.reason) or _stop_reason(exc)
    except TimeoutError:
        failure = "timeout"
    except Exception as exc:
        failure = str(exc)
        if failure not in rules.STOP_REASONS | {"sdk_error"} and failure != bridge.violation:
            failure = "provider_unavailable"
    observed = getattr(bridge, "usage", {})
    usage = {key: response.get(key, observed.get(key)) for key in rules.METERS}
    if bridge.violation or failure:
        result = rules.failed_turn(bridge.events, bridge.violation, failure, **usage)
        if response.get("model") == model and result["reason"] != "identity_changed":
            result["model"] = model
        return result
    answer = response.get("answer")
    selected = isinstance(answer, str) and bool(answer.strip())
    diagnostics = {}
    if "composition_diagnostic" in response:
        composition = response["composition_diagnostic"]
        if not rules.valid_composition(composition, selected):
            return rules.failed_turn(bridge.events, "sdk_error", **usage)
        diagnostics["composition_diagnostic"] = composition
    evaluation = rules.evaluate(
        case["prompt"], answer if selected else None, case["criteria"], bridge.facts
    )
    if selected and stop and stop.capture:
        with contextlib.suppress(Exception):
            stop.capture(case["id"], answer, bridge.facts)
    meaning = evaluation.verdict
    complete = bridge.complete
    if not any(e["kind"] == "attempt" for e in bridge.events):
        # A normal answer without a call needs a positive end-of-turn witness.
        complete = complete and selected
        if complete:
            bridge.events.append(rules.event("sdk", "turn_complete", session=bridge.session))
    verdict, reason = rules.adjudicate(case, bridge.events, complete, meaning, sdk=True)
    return dict(
        events=bridge.events,
        meaning=meaning,
        semantic_diagnostic=evaluation.diagnostic,
        **diagnostics,
        model=model,
        complete=complete,
        verdict=verdict,
        reason=reason,
        **usage,
    )


async def sdk(root, job, progress=None, stop=None):
    stop = stop or _Stop()
    provider = job["provider"]
    options = {"private_profile": job["private_profile"]} if "private_profile" in job else {}
    agent = lab_provider(provider, root, **options)
    outcome = {}
    try:
        if stop.poll():
            outcome["problem"] = stop.reason
            return outcome
        access = await agent.diagnose()
        if job["group"] == "doctor":
            outcome = dict(
                authenticated=access.authenticated,
                account=access.account,
                billing=access.billing,
                source=access.source,
                models=access.models,
                problem=access.problem,
                enforceable=access.enforceable,
            )
            return outcome
        model, reason = rules.admission(
            access,
            job["account"],
            job["billing"],
            job["model"],
            job["authorized"],
            job["limits"],
            job["spent"],
        )
        if reason:
            outcome = {"problem": reason}
            return outcome
        ids = job["ids"]
        fixture = root.parent / "server"
        if stop.poll():
            return outcome
        async with lab_transport(fixture) as bridge:
            if stop.poll():
                return outcome
            bridge.restrict(cases[ids[0]])
            limits = dict(job["limits"])
            for key in rules.METERS:
                if limits[key] is not None:
                    limits[key] -= job["spent"][key] or 0
            await agent.open(bridge, model, job["effort"], limits)
            results = {}
            for position, identifier in enumerate(ids, 1):
                if stop.poll():
                    break
                case = cases[identifier]
                bridge.allowed = case["allowed"]
                bridge.facts = {}
                bridge.usage = {}
                bridge.events = [rules.event("intent", "read", session=bridge.session)]
                if progress:
                    bridge.progress = lambda active=identifier, order=position: progress(
                        {
                            "results": results,
                            "catalog": bridge.catalog,
                            "active": active,
                            "position": order,
                            "events": bridge.events,
                            "violation": bridge.violation,
                            "usage": bridge.usage,
                            "turn_diagnostic": bridge.turn_diagnostic,
                        }
                    )
                    bridge.progress()
                item = await stop.turn(agent, bridge, case, model)
                bridge.progress = None
                if bridge.turn_diagnostic:
                    item["turn_diagnostic"] = bridge.turn_diagnostic
                    bridge.turn_diagnostic = {}
                results[identifier] = dict(item, position=position)
                outcome.update(results=results, catalog=bridge.catalog)
                if progress:
                    progress({"results": results, "catalog": bridge.catalog})
                if bridge.close_failed:
                    outcome["close_failed"] = True
                    break
                if item["verdict"] != "PASS":
                    with contextlib.suppress(Exception, asyncio.CancelledError):
                        await agent.cancel()
                    break
                if any(
                    limits[k] is not None and (item[k] is None or item[k] >= limits[k])
                    for k in rules.METERS
                ):
                    break
            if results:
                last = next(reversed(results.values()))
                if "turn_diagnostic" in last:
                    last["turn_diagnostic"]["shutdown"] = True
                    if progress:
                        progress(outcome)
        return outcome
    except BaseException as exc:
        outcome["problem"] = _worker_problem(exc, provider, stop.reason)
        with contextlib.suppress(Exception, asyncio.CancelledError):
            await agent.cancel()
        return outcome
    finally:
        try:
            await agent.close()
        except (asyncio.CancelledError, KeyboardInterrupt) as exc:
            signal = stop.reason or _stop_reason(exc)
            outcome["problem"] = rules.shutdown_failure(outcome.get("problem"), signal)
        except Exception:
            if job["group"] == "sdk":
                outcome["close_failed"] = True
            elif not outcome.get("problem"):
                outcome.clear()
                outcome["problem"] = "provider_close_failed"
        if stop.poll():
            outcome["problem"] = rules.shutdown_failure(outcome.get("problem"), stop.reason)
        diagnostic = getattr(agent, "diagnostic", None)
        if isinstance(diagnostic, dict) and diagnostic:
            outcome["diagnostic"] = diagnostic


async def execute(job, progress=None, capture=None):
    root = Path.cwd()
    if job["provider"] != "product":
        stop = _Stop(root.parent / "stop", capture)
        guard = asyncio.create_task(stop.monitor())
        try:
            return await sdk(root, job, progress, stop)
        finally:
            guard.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await guard
    if job["group"] == "pilot":
        return product.prepare_pilot(root, job["host"])
    if job["group"] == "c01":
        folder = root / "A"
        stale = json.loads((folder / "c01.context").read_bytes())
        async with lab_transport(folder, "repo-00", "pilot", "home/config/config.toml") as bridge:
            await bridge.call("pending", {"work_context": stale})
            return {"events": bridge.events}
    if job["group"] == "sdk_fixture":
        fixture = root.parent / "server"
        fixture.mkdir()
        count = 2 if cases[job["ids"][0]]["initial"] == "benchmark" else 11
        window(fixture, count, excluded=True)
        return {"ready": True}
    results, catalog = await product_run(root, job)
    return dict(
        # The read probe records cases as it observes them. Preserve that order
        # before serialization, independently of the campaign's display order.
        results={
            key: dict(events=value, complete=True, position=i)
            for i, (key, value) in enumerate(results.items(), 1)
        },
        catalog=catalog,
    )


def main():
    job = json.load(sys.stdin)
    output = sys.stdout

    def progress(snapshot):
        print(json.dumps({"progress": snapshot}, allow_nan=False), file=output, flush=True)

    with lab_channel().sender(job) as capture:
        with contextlib.redirect_stdout(sys.stderr):
            try:
                data = asyncio.run(execute(job, progress, capture))
            except BaseException as exc:
                data = {"problem": _worker_problem(exc, job["provider"])}
        print(json.dumps(data, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
