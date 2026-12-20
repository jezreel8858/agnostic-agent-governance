"""Explicit pytest target for the pinned SDK job. No account or inference calls."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import tomllib
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import pytest

from aag.adapters.lab import codex_skills, process
from aag.adapters.lab.codex import Codex, configuration
from aag.adapters.lab.storage import Store, remove_owned, snapshot


def synthetic_skill(personal, index):
    name = f"lab-synthetic-{index}"
    document = personal / ".agents" / "skills" / name / "SKILL.md"
    document.parent.mkdir(parents=True)
    document.write_text(f"---\nname: {name}\ndescription: Fixture {index}\n---\nDo nothing.\n")
    return str(document)


async def probe():
    from openai_codex.client import CodexClient, _resolve_codex_bin
    from openai_codex.generated.v2_all import SkillsConfigWriteResponse, SkillsExtraRootsSetResponse

    scenario, proof, personal = json.load(sys.stdin)
    personal = Path(personal)
    root = Path.cwd()
    home = root / ".codex"
    assert not any(home.iterdir())
    assert os.environ["CODEX_HOME"] == str(home)
    assert all(os.environ[key] == str(root / "tmp") for key in ("TEMP", "TMP", "TMPDIR"))
    assert Path(tempfile.gettempdir()) == root / "tmp"
    assert not {"CODEX_API_KEY", "OPENAI_API_KEY"} & os.environ.keys()
    assert process.version("openai-codex") == process.version("openai-codex-cli-bin") == "0.179.0"
    binary = _resolve_codex_bin(configuration(root, api_key=True))
    # --version alone can leave arg0 symlinks on Linux. Give this helper its own
    # temporary lifetime, separate from the SDK home and Store's link policy.
    with tempfile.TemporaryDirectory(dir=root, prefix="version-") as version_home:
        version = subprocess.check_output(
            [binary, "--version"],
            text=True,
            timeout=10,
            env=dict(os.environ, CODEX_HOME=version_home),
        ).strip()
    assert not Path(version_home).exists()
    assert version == "codex-cli 0.179.0"
    print("openai-codex 0.179.0", version, flush=True)
    request = CodexClient.request
    calls = []
    inventories = []
    writes = []
    expected = set()
    if scenario == "synthetic":
        expected = {synthetic_skill(personal, i) for i in range(5)}
        before = snapshot(personal)

    def checked(client, method, params, **kwargs):
        assert method in {"initialize", "config/read", "skills/list", "skills/config/write"}
        assert _resolve_codex_bin(client.config) == binary
        if method == "skills/config/write":
            assert len(inventories) == 1 and params["path"] in inventories[0][1]
            assert params == {"path": params["path"], "enabled": False}
            assert kwargs["response_model"] is SkillsConfigWriteResponse
            assert params["path"] not in writes
            writes.append(params["path"])
        calls.append(method)
        result = request(client, method, params, **kwargs)
        if method == "initialize" and scenario == "synthetic":
            request(
                client,
                "skills/extraRoots/set",
                {"extraRoots": [str(personal / ".agents" / "skills")]},
                response_model=SkillsExtraRootsSetResponse,
            )
        if method == "skills/config/write":
            assert result.effective_enabled is False
        if method == "config/read":
            config = result.config.model_dump(mode="json")
            assert config["skills"].get("config", []) == [
                {"path": p, "enabled": False} for p in writes
            ]
            assert config["cli_auth_credentials_store"] == "ephemeral"
            assert config["model_provider"] == "openai"
            assert config["project_doc_max_bytes"] == 0
            assert config["analytics"]["enabled"] is False
            assert config["history"]["persistence"] == "none"
            assert config["web_search"] == "disabled"
            for feature in (
                "shell_tool",
                "multi_agent",
                "apps",
                "plugins",
                "hooks",
                "unified_exec",
            ):
                assert config["features"][feature] is False
            assert config["skills"]["bundled"]["enabled"] is False
            assert config["skills"]["include_instructions"] is False
            assert config["cloud"]["skills"]["enabled"] is False
        if method == "skills/list":
            assert params == {"forceReload": True, "cwds": [str(root)]}
            (entry,) = result.data
            assert Path(entry.cwd) == root and entry.errors == []
            paths = {skill.path.root for skill in entry.skills}
            assert len(paths) == len(entry.skills)
            enabled = {skill.path.root for skill in entry.skills if skill.enabled}
            inventories.append((paths, enabled))
            print(f"discovered={len(paths)} enabled={len(enabled)} errors=0", flush=True)
        print(method, "OK", flush=True)
        return result

    agent = Codex(root, private_profile=proof)
    with ExitStack() as stack:
        stack.enter_context(patch.object(CodexClient, "request", checked))
        if scenario == "synthetic":
            stack.enter_context(patch.object(codex_skills, "user_home", return_value=personal))
        try:
            problem = await agent.initialize(api_key=True)
            if problem:
                print(problem, agent.diagnostic.get("reason"), flush=True)
            assert problem is None, problem
            initial, enabled = inventories[0]
            if scenario == "clean":
                assert not enabled
            if scenario == "synthetic":
                assert initial == enabled == expected
            assert calls == ["initialize", "config/read", "skills/list"] + (
                ["skills/config/write"] * len(enabled) + ["config/read", "skills/list"]
                if enabled
                else []
            )
            assert inventories[-1] == (initial, set())
            assert set(writes) == enabled
            config = home / "config.toml"
            if enabled:
                rules = tomllib.loads(config.read_text(encoding="utf-8"))
                assert rules == {
                    "skills": {"config": [{"path": p, "enabled": False} for p in writes]}
                }
            else:
                assert not config.exists()
            if scenario == "synthetic":
                assert snapshot(personal) == before
                sixth = synthetic_skill(personal, 5)
                after = snapshot(personal)
                with pytest.raises(ValueError, match="^isolation$"):
                    await agent._require_isolation()
                assert inventories[-1] == (initial | {sixth}, {sixth})
                assert calls[-2:] == ["config/read", "skills/list"] and len(writes) == 5
                assert agent.diagnostic["reason"] == "inventory_changed"
                print("sixth blocked", flush=True)
        finally:
            await agent.close()
    assert not (home / "auth.json").exists()
    if scenario == "synthetic":
        assert snapshot(personal) == after
        remove_owned(personal, after)
        assert not personal.exists()
        print("synthetic source preserved and removed", flush=True)
    if not writes:
        assert not (home / "config.toml").exists()
    print("close OK", flush=True)


def run_probe(tmp_path, scenario):
    store = Store(tmp_path.resolve())
    identifier = store.create()
    target = store.folder(identifier) / "work" / "compatibility"
    target.mkdir(mode=0o700)
    identity = store.start(identifier, target)
    root = target / "lab"
    try:
        root.mkdir(mode=0o700)
        env = process.environment(root, "product")
        profile, proof = process.private_codex_profile(root)
        env.update(profile)
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve())],
            env=env,
            cwd=root,
            input=json.dumps([scenario, proof, str(tmp_path / "synthetic-profile")]),
            timeout=60,
            capture_output=True,
            text=True,
        )
        print(result.stdout)
        if result.returncode:
            raise AssertionError("Isolated Codex probe failed")
    finally:
        store.finish(identifier, target, identity, discard=True)
    assert not target.exists()
    assert not (tmp_path / "synthetic-profile").exists()
    print("discard OK")


@pytest.mark.parametrize("scenario", ["clean", "synthetic"])
def test_codex_without_credentials(tmp_path, scenario):
    run_probe(tmp_path, scenario)


@pytest.mark.skipif(os.name != "nt", reason="Native Known Folder resolution on Windows")
def test_windows_user_profile(tmp_path):
    run_probe(tmp_path, "windows")


if __name__ == "__main__":
    asyncio.run(probe())
