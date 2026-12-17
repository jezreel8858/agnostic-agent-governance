"""Bounded FastMCP connection-local evidence. Never retain an inventory or a session."""

import asyncio
import time
from collections import OrderedDict
from weakref import ref

from aag.domain.errors import GovernanceError


class DiscoveryCache:
    """One instance per transport. Cache only normalized, bounded source rows."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.sources = OrderedDict()

    def invalidate(self, connection, window):
        # A detached slot cannot republish itself if a slow request is still in flight.
        self.sources.pop((ref(connection), window), None)

    async def read(self, connection, window, windows, *, negotiated_roots, force, modules, target):
        scope = (ref(connection), window)
        slot = self.sources.get(scope)
        if slot is None:
            if len(self.sources) >= 8:
                self.sources.popitem(last=False)
            slot = self.sources[scope] = _Source()
        self.sources.move_to_end(scope)
        async with slot.lock:
            # Pop before checking authority. Every failure, cancellation, config change
            # or explicit refresh abandons the old observation.
            prior, slot.evidence = slot.evidence, None
            current = await asyncio.to_thread(windows.selected)
            key = await asyncio.to_thread(windows.observation_key, current)
            roots = negotiated_roots() if current["source"] in {"registry", "roots"} else None
            source_key = (key, roots is not None)
            cached = (not force and prior is not None and key is not None
                      and slot.key == source_key and self.clock() < slot.expiry
                      and (target is None or not windows.unknown_target(current, target)))
            if cached:
                evidence = prior
            else:
                evidence = await _capture(windows, current, roots)
            # Recheck projects, physical identities and generation even on a hit.
            result = await asyncio.to_thread(windows.observe, current, evidence, cached=cached,
                                             modules=modules, target=target)
            if await asyncio.to_thread(windows.observation_key, current) != key:
                raise GovernanceError("inventory_conflict", "The source changed during observation")
            summary = result["observation"]
            if (key is not None and summary["available"] and not result["suspended"]
                    and summary.get("target", {}).get("status") != "identity_changed"
                    and not any(row["status"] == "identity_changed" for row in summary["changes"])):
                if not cached:
                    slot.expiry = self.clock() + 5
                    slot.key = source_key
                slot.evidence = evidence
            return result


class _Source:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.evidence = None
        self.key = None
        self.expiry = 0.0


async def _capture(windows, current, roots):
    folders = None
    if roots is not None:
        windows.check_roots(current)
        try:
            folders = await roots()
        except GovernanceError as exc:
            return {"entries": None, "source": "roots", "issues": [exc.code]}
    return await asyncio.to_thread(windows.capture, current, folders=folders)
