"""Assemble a relocatable Windows x64 payload from pinned archives at build time."""

import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen
from zipfile import ZipFile

from scripts.install import NAME, local, wheel_data

LOCK = Path(__file__).resolve().parents[1] / "packaging/windows/runtime-lock.json"
PYTHON = "3.14.11"
INTERPRETER = {
    "version": PYTHON,
    "license": "PSF-2.0 and Windows binary terms in python/LICENSE.txt",
    "url": f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip",
    "sha256": "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964",
    "sbom": {
        "url": f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip.spdx.json",
        "sha256": "7183fc1df472e219e802993ea8d0bd71349e9abda58e4af4cee200f8d4c5b40a",
    },
}
# Build-only. The inspector executes on the target interpreter, so markers and
# ABI tags reflect the embedded Python even when the builder runs another minor.
PACKAGING = {
    "version": "26.4",
    "url": "https://files.pythonhosted.org/packages/ba/7b/5504f91c9c2733f693d7759e50ede5d2"
           "7119d4da7e5836c46d3b5ff81d56/packaging-26.4-py3-none-any.whl",
    "sha256": "81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2",
}
SEARCH = """python314.zip
.
../packages
../packages/win32
../packages/win32/lib
"""


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _notices(destination: Path, dependencies: list[dict]) -> None:
    lines = [
        f"CPython {PYTHON} x64 — Copyright © Python Software Foundation e colaboradores.",
        "Consulte python/LICENSE.txt (inclui condições do código Microsoft).",
        "Alteração local: python314._pth limita os caminhos à distribuição privada.",
        "As DLLs pythoncom e pywintypes do pywin32 também acompanham o interpretador.",
        "O pacote inclui OpenSSL (Apache-2.0), SQLite (domínio público) e libffi (MIT).",
        "Inventário original da PSF: " + INTERPRETER["sbom"]["url"],
        "Consulte manifest.json para origens e hashes. Preserve todos os avisos.",
        "O código de certifi é fornecido sem alterações nos termos da MPL-2.0.",
        "Fontes: https://pypi.org/project/certifi/ (selecione a versão abaixo).",
        "",
        "Licenças das dependências em packages/ (caminhos relativos):",
    ]
    packages = destination / "packages"
    for item in dependencies:
        name, version = item["name"], item["version"]
        directory = packages / f"{name.replace('-', '_')}-{version}.dist-info"
        licenses = sorted(
            p.relative_to(packages).as_posix() for p in directory.rglob("*")
            if p.is_file() and p.name.lower().startswith(("license", "copying", "notice"))
        )
        if not licenses:
            raise ValueError(f"Missing redistribution notices for {name}")
        lines.append(f"{name} {version} ({item['license']}): " + ", ".join(licenses))
    (destination / "AVISOS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _acquire(item: dict, cache: Path) -> Path:
    url = item["url"]
    source = urlsplit(url)
    filename = source.path.rsplit("/", 1)[-1]
    if (source.scheme != "https" or source.netloc not in {"www.python.org", "files.pythonhosted.org"}
            or not re.fullmatch(r"[a-zA-Z0-9_.+-]+\.(whl|zip)", filename)):
        raise ValueError("Unsupported archive origin")
    path = cache / filename
    local(path)
    if path.exists():
        if not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError("Expected an ordinary cached archive")
        data = path.read_bytes()
    else:
        with urlopen(url, timeout=90) as response:
            if response.url != url:
                raise ValueError("Unexpected archive redirect")
            data = response.read(64 << 20)
    if _digest(data) != item["sha256"]:
        raise ValueError(f"SHA-256 mismatch for {filename}")
    if not path.exists():
        with path.open("xb") as output:
            output.write(data)
    return path


def _signed(python_dir: Path) -> None:
    # No user-defined PowerShell profile or caller-controlled command fragments.
    command = r"""
$ErrorActionPreference = "Stop"
$env:PSModulePath = "$PSHOME\Modules"
foreach ($file in 'python.exe','python314.dll','vcruntime140.dll','vcruntime140_1.dll') {
  $org = if ($file.StartsWith('python')) {'Python Software Foundation'} else {'Microsoft Corporation'}
  $sig = Get-AuthenticodeSignature -LiteralPath (Join-Path (Get-Location) $file)
  if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notlike "*, O=$org,*") {
    throw "Invalid Authenticode publisher or signature for $file"
  }
}
"""
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", command],
                   check=True, cwd=python_dir)


def _unpack(path: Path, target: Path, name: str) -> None:
    """Extract audited wheels directly, without generating non-relocatable entry points."""
    with ZipFile(path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            key = info.orig_filename
            parts = key.split("/")
            if (key != info.filename or "\\" in key or ":" in key
                    or any(not p or p.endswith((".", " ")) for p in parts)
                    or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
                    or info.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise ValueError("Unexpected archive member")
            # Do not install pywin32's post-install scripts, services or GUI.
            if name == "pywin32" and (key == "pywin32.pth" or key.endswith(".exe")
                                     or parts[0].endswith(".data")):
                continue
            if (parts[0].endswith(".data") or key.lower().endswith(".pth")
                    or parts[-1].lower() in {"direct_url.json", "sitecustomize.py", "usercustomize.py"}):
                raise ValueError("Unsupported wheel layout")
            output = target.joinpath(*parts)
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("xb") as stream:
                stream.write(archive.read(info))


def _check(python: Path, inspector: Path, names: list[str]) -> None:
    code = """
import importlib.metadata as md
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from packaging.requirements import Requirement
from packaging.tags import sys_tags
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version

tags = set(sys_tags())
installed = {}
for filename in sys.argv[2:]:
    name, version, _, supported = parse_wheel_filename(filename)
    dist = md.distribution(name)
    if name in installed or version != Version(dist.version) or tags.isdisjoint(supported):
        raise ValueError(f"Wrong wheel or ABI: {filename}")
    required = dist.metadata.get("Requires-Python")
    if required and not Requirement("python"+required).specifier.contains(sys.version.split()[0]):
        raise ValueError(f"Unsupported Python: {filename}")
    installed[name] = dist
pending = [("agnostic-agent-governance", "mcp")]
seen = set()
while pending:
    name, extra = pending.pop()
    if (name, extra) in seen:
        continue
    seen.add((name, extra))
    for text in installed[name].requires or []:
        req = Requirement(text)
        if req.marker and not req.marker.evaluate({"extra": extra}):
            continue
        dep = canonicalize_name(req.name)
        if dep not in installed or installed[dep].version not in req.specifier:
            raise ValueError(f"Missing or incompatible dependency of {name}: {req}")
        pending.append((dep, ""))
        pending.extend((dep, e) for e in req.extras)
if set(installed) != {name for name, _ in seen}:
    raise ValueError("Unexpected wheels outside MCP dependency closure")
"""
    subprocess.run([python, "-I", "-B", "-c", code, inspector, *names], check=True)
    # Run without the build inspector or any other path additions.
    probe = """
import sys, sqlite3, ssl, importlib.util
import win32api, win32job, win32con, pywintypes
import yaml, jsonschema, pydantic_core, cryptography.hazmat.bindings._rust
import aag, mcp, mcp.client.stdio
from aag.adapters.storage.preflight import inspect_pack
from pathlib import Path
base = Path(sys.executable).resolve().parents[1]
if (not sys.flags.isolated or not sys.flags.no_site or importlib.util.find_spec("pip")
        or any(not Path(p).resolve().is_relative_to(base) for p in sys.path)
        or not Path(pywintypes.__file__).resolve().is_relative_to(base)
        or sys.version.split()[0] != sys.argv[1]
        or not inspect_pack()["record_hashes"]):
    raise ValueError("Embedded runtime failed isolation or resource checks")
sqlite3.connect(":memory:").execute("select 1")
"""
    subprocess.run([python, "-I", "-B", "-c", probe, PYTHON], check=True)


def prepare(wheel: Path, commit: str, destination: Path, cache: Path) -> dict:
    """Return inventory for the enclosing installer manifest, without writing a selector."""
    for path in (wheel, destination, cache):
        local(path)
    if (sys.platform != "win32" or not re.fullmatch("[0-9a-f]{40}", commit)
            or not wheel.is_file() or wheel.stat().st_nlink != 1):
        raise ValueError("Expected Windows x64, commit and regular candidate wheel")
    name, version, identity = wheel_data(wheel)
    if (name != NAME or identity["commit"] not in (None, commit)
            or wheel.name != f"agnostic_agent_governance-{version}-py3-none-any.whl"):
        raise ValueError("Unexpected candidate wheel")
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise ValueError("Payload directory must be empty")
    cache.mkdir(parents=True, exist_ok=True)
    dependencies = json.loads(LOCK.read_bytes())
    python_dir = destination / "python"
    packages = destination / "packages"
    _unpack(_acquire(INTERPRETER, cache), python_dir, "cpython")
    _signed(python_dir)
    (python_dir / "python314._pth").write_text(SEARCH, encoding="ascii", newline="\n")
    inspector = _acquire(PACKAGING, cache)
    sources = cache / "deps"
    local(sources)
    sources.mkdir(exist_ok=True)
    names = [wheel.name]
    for item in dependencies:
        path = _acquire(item, sources)
        if wheel_data(path)[:2] != (item["name"], item["version"]):
            raise ValueError("Unexpected dependency metadata")
        _unpack(path, packages, item["name"])
        names.append(path.name)
    _unpack(wheel, packages, NAME)
    _notices(destination, dependencies)
    # Load app-local libraries before any system copies, without pywin32.pth.
    for filename in ("pythoncom314.dll", "pywintypes314.dll"):
        with (python_dir / filename).open("xb") as stream:
            stream.write((packages / "pywin32_system32" / filename).read_bytes())
    _check(python_dir / "python.exe", inspector, names)
    return {
        "version": version, "commit": commit, "wheel_sha256": _digest(wheel.read_bytes()),
        "architecture": "x64", "profile": "mcp", "python": PYTHON, "interpreter": INTERPRETER,
        "dependencies": dependencies, "build_python": sys.version.split()[0],
        "build_packaging": PACKAGING, "runtime_lock_sha256": _digest(LOCK.read_bytes()),
    }
