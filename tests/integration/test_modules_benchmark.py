"""Check workload isolation with the real catalog and deterministic response sizes."""

import asyncio

import pytest


def test_modules_matrix_permutation_and_singletons(monkeypatch):
    pytest.importorskip("mcp")
    from benchmarks import modules

    # CI also measures the full 195-resource corpus. Keep this permutation check small.
    monkeypatch.setattr(modules, "KINDS", dict.fromkeys(modules.KINDS, 1))
    profiles = modules.PROFILES
    counts = {"essential": 0, "disabled": 0, "partial": 3, "engineering": 28, "private": 4, "large": 4}

    async def measure(order):
        data = await modules.matrix(ecosystems=(False,), profiles=order)
        rows = {}
        for row in data["cases"]:
            profile = row["case"]
            assert row["enabled"] == counts[profile]
            assert row["calls"] == (6 if counts[profile] else 4)
            assert len(row["body_bytes"]) == (2 if counts[profile] else 0)
            assert row["simple_module_reads"] == 0
            assert (row["source"] == "default") == (profile == "essential")
            fields = ("enabled", "calls", "body_bytes", "metadata_bytes", "module_file_reads",
                      "module_bytes_read", "catalog_bytes", "source")
            rows[profile, row["bound"]] = {k: row[k] for k in fields}
        return rows

    async def scenario():
        baseline = await measure(profiles)
        assert len(baseline) == 2 * len(profiles)
        assert await measure(profiles[::-1]) == baseline
        for case in profiles:
            assert await measure([case]) == {key: row for key, row in baseline.items() if key[0] == case}

    asyncio.run(scenario())
