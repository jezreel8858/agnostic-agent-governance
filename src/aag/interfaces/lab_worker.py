"""Private child with sanitized output. Only installed code can select probes or providers."""

import asyncio
import contextlib
import json
import sys
from pathlib import Path

from aag.application.service import lab_inputs, lab_provider, lab_transport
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


async def sdk(root, job):
    provider = job["provider"]
    agent = lab_provider(provider, root)
    try:
        access = await agent.diagnose()
        if job["group"] == "doctor":
            return dict(
                authenticated=access.authenticated,
                account=access.account,
                billing=access.billing,
                source=access.source,
                models=access.models,
                problem=access.problem,
                enforceable=access.enforceable,
            )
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
            return {"problem": reason}
        ids = job["ids"]
        fixture = root.parent / "server"
        async with lab_transport(fixture) as bridge:
            bridge.restrict(cases[ids[0]])
            limits = dict(job["limits"])
            for key in rules.METERS:
                if limits[key] is not None:
                    limits[key] -= job["spent"][key] or 0
            await agent.open(bridge, model, job["effort"], limits)
            results = {}
            for identifier in ids:
                case = cases[identifier]
                bridge.allowed = case["allowed"]
                bridge.observation = {}
                bridge.events = [rules.event("intent", "read", session=bridge.session)]
                try:
                    response = await agent.turn(case["prompt"])
                except Exception:
                    if bridge.violation:
                        return {"problem": bridge.violation}
                    raise
                if bridge.violation:
                    return {"problem": bridge.violation}
                effective = response.pop("model")
                if effective != model:
                    return {"problem": "identity_changed" if effective else "model_unverified"}
                evidence = bridge.observation or (
                    {"received": True} if any(e["kind"] == "result" for e in bridge.events) else {}
                )
                meaning = rules.semantic(
                    case["prompt"], response.pop("answer"), case["criteria"], evidence
                )
                verdict, why = rules.adjudicate(
                    case, bridge.events, bridge.complete, meaning, bridge.violation
                )
                results[identifier] = dict(
                    events=bridge.events,
                    meaning=meaning,
                    model=model,
                    complete=bridge.complete,
                    verdict=verdict,
                    reason=why,
                    **response,
                )
                if verdict != "PASS" or any(
                    limits[k] is not None and (response.get(k) is None or response[k] >= limits[k])
                    for k in rules.METERS
                ):
                    break
            return {"results": results, "catalog": bridge.catalog}
    except BaseException:
        with contextlib.suppress(Exception):
            await agent.cancel()
        raise
    finally:
        await agent.close()


async def execute(job):
    root = Path.cwd()
    if job["provider"] != "product":
        running = asyncio.current_task()

        async def monitor():
            while not (root.parent / "stop").exists():
                await asyncio.sleep(0.2)
            running.cancel()

        guard = asyncio.create_task(monitor())
        try:
            return await sdk(root, job)
        finally:
            guard.cancel()
    if job["group"] == "pilot":
        return product.prepare_pilot(root, job["host"])
    if job["group"] == "sdk_fixture":
        fixture = root.parent / "server"
        fixture.mkdir()
        count = 2 if cases[job["ids"][0]]["initial"] == "benchmark" else 11
        window(fixture, count, excluded=True)
        return {"ready": True}
    results, catalog = await product_run(root, job)
    return dict(
        results={key: dict(events=value, complete=True) for key, value in results.items()},
        catalog=catalog,
    )


def main():
    job = json.load(sys.stdin)
    with contextlib.redirect_stdout(sys.stderr):
        try:
            data = asyncio.run(execute(job))
        except BaseException as exc:
            while isinstance(exc, BaseExceptionGroup):
                exc = exc.exceptions[0]
            reason = str(exc)
            if reason not in rules.CRITICAL | {
                "effort_unavailable",
                "isolated_auth_unavailable",
                "model_unavailable",
                "invalid_result",
                "wrong_action",
            }:
                reason = "probe_failed" if job["provider"] == "product" else "provider_unavailable"
            data = {"problem": reason}
    print(json.dumps(data, allow_nan=False))


if __name__ == "__main__":
    main()
