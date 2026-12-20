"""Explicit pytest target for the pinned SDK job. No account or inference calls."""

import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from aag.adapters.lab import process
from aag.adapters.lab.codex import Codex, configuration
from aag.adapters.lab.storage import Store


async def probe():
    from openai_codex.client import CodexClient, _resolve_codex_bin

    root = Path.cwd()
    home = root / ".codex"
    assert not any(home.iterdir())
    assert os.environ["CODEX_HOME"] == str(home)
    assert all(os.environ[key] == str(root / "tmp") for key in ("TEMP", "TMP", "TMPDIR"))
    assert Path(tempfile.gettempdir()) == root / "tmp"
    assert not {"CODEX_API_KEY", "OPENAI_API_KEY"} & os.environ.keys()
    assert process.version("openai-codex") == process.version("openai-codex-cli-bin") == "0.179.0"
    binary = _resolve_codex_bin(configuration(root, api_key=True))
    version = subprocess.check_output([binary, "--version"], text=True, timeout=10).strip()
    assert version == "codex-cli 0.179.0"
    print("openai-codex 0.179.0", version, flush=True)
    request = CodexClient.request
    calls = []

    def checked(client, method, params, **kwargs):
        assert method in {"initialize", "config/read", "skills/list"}
        assert _resolve_codex_bin(client.config) == binary
        calls.append(method)
        result = request(client, method, params, **kwargs)
        if method == "config/read":
            config = result.config.model_dump(mode="json")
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
            assert all(skill.enabled is False for skill in entry.skills)
        print(method, "OK", flush=True)
        return result

    agent = Codex(root)
    with patch.object(CodexClient, "request", checked):
        try:
            problem = await agent.initialize(api_key=True)
            assert problem is None, problem
        finally:
            await agent.close()
    assert calls == ["initialize", "config/read", "skills/list"]
    assert not (home / "auth.json").exists()
    assert not (home / "config.toml").exists()
    print("close OK", flush=True)


def test_codex_without_credentials(tmp_path):
    store = Store(tmp_path.resolve())
    identifier = store.create()
    target = store.folder(identifier) / "work" / "compatibility"
    target.mkdir(mode=0o700)
    identity = store.start(identifier, target)
    root = target / "lab"
    try:
        root.mkdir(mode=0o700)
        env = process.environment(root, "product")
        env.update(process.private_codex_profile(root))
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve())],
            env=env,
            cwd=root,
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


if __name__ == "__main__":
    asyncio.run(probe())
