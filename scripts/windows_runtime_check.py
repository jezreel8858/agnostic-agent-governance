"""Exercise an installed copy with system Python and all managers off PATH."""

import json
import subprocess
import time
from pathlib import Path

from scripts.windows_runtime import PYTHON

# Run without -I. The embedded ._pth must independently exclude ambient paths.
INSPECT = """
import importlib.metadata as md
import importlib.resources as resources
import importlib.util
import json, shutil, sqlite3, subprocess, sys
from pathlib import Path
import aag, yaml, jsonschema, mcp, pydantic_core, win32api, pywintypes
from aag.adapters.execution.local import execute
from aag.application.project import check_parameters
from aag.domain.models import OperationRequest
from aag.packs import load_manifest, read_pack_file

root = Path(sys.argv[1])
assert Path(sys.executable) == root / 'python/python.exe'
assert sys.flags.isolated and sys.flags.no_site and sys.flags.ignore_environment
assert all(Path(p).is_absolute() and Path(p).resolve().is_relative_to(root) for p in sys.path)
assert all(Path(m.__file__).resolve().is_relative_to(root)
           for m in (aag, yaml, jsonschema, mcp, pydantic_core, win32api, pywintypes, sqlite3))
for tool in ('python', 'py', 'uv', 'pip', 'pipx'):
    assert not shutil.which(tool), tool
    assert importlib.util.find_spec(tool) is None, tool
for dist in md.distributions():
    assert not dist.read_text("direct_url.json")
manifest = load_manifest()
assert "initialize-aag" in {s["id"] for s in manifest["skills"]}
for skill in manifest["skills"]:
    for path in [skill["path"], *skill.get("references", [])]:
        assert read_pack_file(path)
assert resources.files("aag.contracts").joinpath("v1/authorization.schema.json").is_file()

# A named check can explicitly load project code in the child only.
project = {"checks": {"sample": {"argv": ["{python}", "-B", "-X", "utf8", "check.py"]}}}
params = check_parameters(project, "0" * 64, "sample")
request = OperationRequest("fixture", "process.execute", "execute", ("check.py",), params)
result = execute(Path.cwd(), request, Path.cwd())
assert result["outcome"] == "succeeded", result
assert Path(result["evidence"][0]["output"].strip()) == Path(sys.executable)
run = subprocess.run([sys.executable, "-I", "-B", "-m", "aag", "--version"],
                     check=True, capture_output=True)
assert json.loads(run.stdout)["version"] == md.version("agnostic-agent-governance")
print(json.dumps({"python": sys.version.split()[0], "skills": len(manifest["skills"])}))
"""

# Connect to the actual launcher. Doctor also checks the private interpreter.
CLIENT = """
import asyncio, json, sys, time
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def probe():
    entry = Path(sys.argv[1])
    assert entry.is_absolute()
    params = StdioServerParameters(command=str(entry), cwd=str(Path.cwd()),
        args=["--workspace", str(Path.cwd() / "synthetic"), "mcp"])
    async with asyncio.timeout(90):
        start = time.monotonic_ns()
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as client:
                result = await client.initialize()
                elapsed = (time.monotonic_ns() - start) // 1_000_000
                assert result.capabilities.tools
                assert "plan_list" in {tool.name for tool in (await client.list_tools()).tools}
                receipt = await client.call_tool("plan_list", {})
                assert not receipt.isError and receipt.structuredContent["plans"] == []
    print(json.dumps(elapsed))

asyncio.run(probe())
"""


def check_git_tree(entry: Path, work: Path, env: dict[str, str]) -> None:
    """Run one production deadline through the isolated, unmodified launcher."""
    fixture = work / "git-fixture"
    fixture.mkdir()
    # No Git installation, SDK, shell or Python on PATH. The fixture exits
    # while its child owns stdout and an exclusive file handle for 120 s.
    source = fixture / "fixture.cs"
    source.write_text("""
using System;
using System.Diagnostics;
using System.IO;
using System.Threading;
class Fixture {
    static void Main(string[] args) {
        string exe = Environment.GetCommandLineArgs()[0];
        if (args.Length != 0) {
            Process.Start(new ProcessStartInfo(exe) { UseShellExecute = false }).Dispose();
            return;
        }
        using (File.Create(Path.Combine(Path.GetDirectoryName(exe), "child"))) {
            Console.WriteLine("holding inherited stdout");
            Thread.Sleep(120000);
        }
    }
}
""", encoding="ascii")
    compiler = Path(env["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([compiler, "/nologo", "/out:git.exe", source], cwd=fixture, env=env,
                   check=True, timeout=45)
    project = work / "git-target"
    (project / ".git").mkdir(parents=True)
    (project / ".git/HEAD").write_text("ref: refs/heads/test\n", encoding="ascii")
    config = work / "git-operator.toml"
    config.write_bytes(b"")
    options = [entry, "--workspace", project, "--runtime-dir", work / "git-runtime",
               "--config", config, "workspace"]
    isolated = dict(env, PATH=str(fixture) + ";" + env["PATH"])
    subprocess.run([*options, "setup"], cwd=work, env=isolated, timeout=60,
                   capture_output=True, check=True)
    result = subprocess.run([*options, "sync", "--dry-run"], cwd=work, env=isolated,
                            timeout=75, capture_output=True, check=True)
    assert json.loads(result.stdout)["projects"][0]["reason"] == "git_timeout"
    # FileShare.None is released by process exit, also when the parent
    # ended well before the deadline. The child did not get to sleep 120 s.
    (fixture / "child").unlink()


def check(home: Path, work: Path, env: dict[str, str]) -> tuple[int, int]:
    """W01–W03, W11–W23, W26. Time CLI version and MCP initialization separately."""
    entry = home / "bin/aag.exe"
    active = json.loads((home / "state/standalone.json").read_bytes())["active"]
    root = home / "versions" / active
    python = root / "python/python.exe"
    env = dict(env, PYTHONPATH=str(work), PYTHONHOME=str(work), PYTHONUSERBASE=str(work))
    for name in ("aag", "mcp", "sitecustomize", "usercustomize"):
        (work / f"{name}.py").write_text("raise RuntimeError('ambient import')\n", encoding="ascii")
    (work / "consumer.py").write_text("value = 42\n", encoding="ascii")
    (work / "check.py").write_text(
        "import sys, pathlib\nsys.path.insert(0, str(pathlib.Path.cwd()))\n"
        "import consumer\nassert consumer.value == 42\nprint(sys.executable)\n", encoding="ascii"
    )

    def run(*args):
        result = subprocess.run(args, env=env, cwd=work, timeout=180, capture_output=True)
        if result.returncode:
            raise RuntimeError((args[:2], result.returncode, result.stdout[-2000:], result.stderr[-2000:]))
        return json.loads(result.stdout)

    start = time.monotonic_ns()
    version = run(entry, "--version")["version"]
    cli_ms = (time.monotonic_ns() - start) // 1_000_000
    identity = run(entry, "distribution")
    assert version == identity["version"] and identity["python"] == PYTHON
    assert Path(identity["executable"]) == entry and Path(identity["interpreter"]) == python
    assert identity["installation"]["manager"] == "standalone"
    assert run(python, "-B", "-c", INSPECT, root)["python"] == PYTHON
    assert run(entry, "setup", "--home", home)["status"] == "passed"
    assert run(entry, "doctor")["status"] != "failed"
    doctor = run(entry, "doctor", "--mcp", "--probe")
    assert doctor["probe"]["status"] == "passed"
    assert any(i["code"] == "mcp_stdio" and i["status"] == "passed" for i in doctor["items"])
    offline = run(entry, "self-test", "--offline")
    assert offline["status"] == "passed"
    assert {"sqlite_v4", "resume_new_process", "mcp_stdio"} <= {
        i["code"] for i in offline["items"] if i["status"] == "passed"
    }
    synthetic = work / "synthetic"
    synthetic.mkdir()
    assert run(entry, "--workspace", synthetic, "init")["status"] == "created"
    check_git_tree(entry, work, env)
    return cli_ms, run(python, "-I", "-B", "-X", "utf8", "-c", CLIENT, entry)
