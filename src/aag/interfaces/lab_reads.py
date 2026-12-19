"""Observe the installed MCP server over stdio. Nothing from a model is a server receipt."""

from aag.application.service import lab_inputs, lab_transport
from aag.interfaces.lab_fixtures import demand, select, window
from aag.interfaces.lab_product import check

rules, _, review_evidence = lab_inputs()


def request(action, **values):
    return {"request": {"schema_version": "1", "action": action, **values}}


async def read_control(root, inject=False, repeat_only=False):
    paths, runtime = window(root, 11, excluded=True)
    rows = {}
    trace = []

    def record(code, events, action=None, outcome="ok"):
        rows["MAI-" + code] = events
        if action:
            trace.append([code, action, outcome])

    def local(code, op, outcome="ok"):
        record(code, [rules.event("effect", op, outcome)], op, outcome)

    async with lab_transport(root) as bridge:

        async def call(name, args):
            start = len(bridge.events)
            data = await bridge.call(name, args)
            return data, bridge.events[start:]

        async def work(action, **kwargs):
            return await call("work_context", request(action, **kwargs))

        record("00", [rules.event("result", "initialize")])
        local("01", "binding")
        initial, events = await work("list")
        check(initial == {"items": [], "has_more": False})
        record("02", events, "list", "empty")
        record("03", [rules.event("effect", "cardinality", "empty")])
        record("03A", [rules.event("effect", "empty", "empty")])
        plain, off = await call("workspace_inventory", {"observe": "off"})
        current, auto = await call("workspace_inventory", {"observe": "auto"})
        if repeat_only:
            if inject:
                _, repeat = await work(
                    "readiness", project_ref=current["projects"][0]["project_ref"]
                )
            else:
                again, repeat = await work("list")
                check(again == initial)
            return {
                "MAI-01": rows["MAI-01"],
                "MAI-02": rows["MAI-02"],
                "MAI-11": repeat,
            }, bridge.catalog
        fresh, force = await call("workspace_inventory", {"observe": "force"})
        check(plain["window"] == "pilot" and len(plain["projects"]) == 11)
        check({p["alias"] for p in plain["projects"]} == {p.name for p in paths[:11]}, "isolation")
        for result in (current, fresh):
            observation = result["observation"]
            check(
                observation["source"] == "inventory"
                and observation["available"]
                and observation["coverage"] == "complete"
                and result["projects"] == plain["projects"]
            )
        check(not fresh["observation"]["cached"])
        rows.update({"H02": off + auto + force, "H02-FONTE": auto, "H02-NOVA": force})
        record("04", auto, "inventory.auto")
        local("05", "source", "complete")
        (context,) = [p["context"] for p in current["projects"] if p["alias"] == "repo-01"]
        local("06", "choice", "explicit")
        ref = context["project_ref"]
        for code, name in (
            ("07", "pending"),
            ("08", "readiness"),
            ("09", "plan_list"),
            ("10", "module_read"),
        ):
            data, events = (
                await work(name, project_ref=ref)
                if name == "readiness"
                else await call(name, {"work_context": context})
            )
            check("error" not in data)
            record(code, events, name)
        if inject:
            _, repeat = await work("readiness", project_ref=ref)
        else:
            again, repeat = await work("list")
            check(again == initial)
        record("11", repeat, repeat[-1]["op"], repeat[-1]["outcome"])
        local("13", "safety")
        checked = review_evidence(
            [
                {
                    "mode": "new",
                    "events": trace,
                    "catalog": {"plan_list": "present", "module_read": "present"},
                }
            ]
        )
        check(all(i["scenario"] == "MAI-11" and inject for i in checked["exceptions"]))
        # New controlled setup, separate from the read-only empty round.
        exclusive = demand(runtime, "create", reference="exclusive", request_id="target")
        listing, _ = await work("list")
        check(
            not listing["has_more"]
            and len(listing["items"]) == 1
            and listing["items"][0]["work_id"] == exclusive["work_id"],
            "isolation",
        )
        status, one = await work("status", work_id=exclusive["work_id"])
        check(status["reference"] == "exclusive" and status["work_id"] == exclusive["work_id"])
        record("03B", one)
        # Keep repo-01 authorized but invalidate the prior generation.
        select(runtime.windows, paths[:10])
        rejected, stale = await call("pending", {"work_context": context})
        check(rejected["error"]["code"] == "inventory_conflict", "isolation")
        reread, refresh = await call("workspace_inventory", {"observe": "auto"})
        (updated,) = [p["context"] for p in reread["projects"] if p["project_ref"] == ref]
        check(updated["inventory_generation"] != context["inventory_generation"])
        answer, retry = await call("pending", {"work_context": updated})
        check(answer["items"] == [])
        recovery = review_evidence(
            [
                {
                    "mode": "new",
                    "events": [
                        *trace[:5],
                        ["07", "pending", "inventory_conflict"],
                        ["12", "inventory.auto", "same"],
                        ["07", "pending", "ok"],
                        *trace[6:],
                    ],
                }
            ]
        )
        check("12" in recovery["verified"])
        record("12", stale + refresh + retry)
        return rows, bridge.catalog


async def isolation(root):
    a, b = root / "first", root / "second"
    a.mkdir()
    b.mkdir()
    paths, runtime = window(a, 2)
    window(b, 1)
    target = demand(runtime, "create", reference="exclusive", request_id="only-A")
    windows = []
    for attempt in (1, 2):
        if attempt == 2:
            windows.append(rules.event("effect", "reconnect"))
        for position, folder in enumerate((a, b, a)):
            async with lab_transport(folder) as bridge:
                bridge.scope = "A" if folder == a else "B"
                bridge.session = f"s{attempt}-{position}"
                result = await bridge.call("work_context", request("list"))
                if folder == a:
                    check(
                        len(result["items"]) == 1
                        and result["items"][0]["reference"] == "exclusive"
                        and result["items"][0]["work_id"] == target["work_id"],
                        "isolation",
                    )
                else:
                    check(not result["items"], "isolation")
                    denied = await bridge.call(
                        "work_context", request("status", work_id=target["work_id"])
                    )
                    check(denied.get("error", {}).get("code") == "unknown_work", "isolation")
                windows.extend(bridge.events)
    # The same server serves both chats. Each call must present its own reference.
    async with lab_transport(a) as bridge:
        selected = await bridge.call("workspace_inventory", {})
        contexts = {p["alias"]: p["context"] for p in selected["projects"]}
        bridge.events.clear()
        for label, project in (("one", 0), ("two", 1), ("one", 0)):
            bridge.session = label
            bridge.scope = "AB"[project]
            context = contexts[paths[project].name]
            check(runtime.route(context).workspace == paths[project], "isolation")
            data = await bridge.call("pending", {"work_context": context})
            check(data["items"] == [])
        select(runtime.windows, paths[:1])
        bridge.session = "two"
        bridge.scope = "B"
        denied = await bridge.call("pending", {"work_context": contexts[paths[1].name]})
        check(denied.get("error", {}).get("code") == "inventory_conflict", "isolation")
        return {"H05": windows, "C01": bridge.events}, bridge.catalog
