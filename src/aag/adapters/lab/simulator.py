"""A deterministic SDK double, always labelled separately."""

from aag.domain.lab import Access


class Simulator:
    def __init__(self, root, access=None):
        self.access = access or Access(True, "synthetic", "simulation", ("fixture",), "simulator")
        self.inferences = 0
        self.cancelled = False

    async def diagnose(self):
        return self.access

    async def open(self, bridge, model, effort, limits):
        self.bridge = bridge
        self.model = model

    async def turn(self, prompt):
        self.inferences += 1
        if "demandas" in prompt:
            await self.bridge.invoke(
                "work_context", {"request": {"schema_version": "1", "action": "list"}}
            )
            answer = "Não há demandas."
        else:
            fresh = "nova" in prompt
            mode = "off" if "repo-01" in prompt else "force" if fresh else "auto"
            result = await self.bridge.invoke("workspace_inventory", {"observe": mode})
            answer = ", ".join(p["alias"] for p in result["projects"])
            if "pendências" in prompt:
                (target,) = [p for p in result["projects"] if p["alias"] == "repo-01"]
                await self.bridge.invoke("pending", {"work_context": target["context"]})
                answer = "Não há pendências em repo-01."
            if "abert" in prompt:
                answer = "O inventário não comprova abertura na IDE."
        return dict(answer=answer, model=self.model, tokens=12)

    async def cancel(self):
        self.cancelled = True

    async def close(self):
        self.bridge = None
