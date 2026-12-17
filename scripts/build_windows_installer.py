"""Build one offline installer from an existing candidate. Never build or install a wheel here."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from scripts.windows_runtime import prepare

SOURCE = Path(__file__).resolve().parents[1] / "packaging/windows"
INNO = "7.1.1"
ROSLYN = "4.14.0"
INNO_SHA = "8a5a6711c3766a6e5fb74f280ba0e3551e719ce94538d901fdbd1f8f9920b3f0"
ROSLYN_SHA = "941a9cf3ea618d88d01a3dd6b1a45a06bcf07716a9f81ce4031caa3edd24a845"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def acquire(path, url, expected):
    if not path.is_file():
        with urllib.request.urlopen(url, timeout=120) as src, path.open("xb") as target:
            shutil.copyfileobj(src, target)
    if digest(path) != expected:
        raise ValueError(f"Unexpected SHA-256 for {path.name}")
    return path


def signature(path, publisher=None):
    script = """
    $s = Get-AuthenticodeSignature -LiteralPath $env:AAG_BINARY
    if ($s.Status -eq 'NotSigned') { exit 0 }
    if ($s.Status -ne 'Valid' -or !$s.TimeStamperCertificate) { exit 1 }
    if ($env:AAG_PUBLISHER -and $s.SignerCertificate.GetNameInfo('SimpleName',$false) -ne $env:AAG_PUBLISHER) { exit 2 }
    Write-Output $s.SignerCertificate.Thumbprint
    """
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    env = dict(os.environ, AAG_BINARY=str(path), AAG_PUBLISHER=publisher or "")
    env["PSModulePath"] = str(shell.parent / "Modules")
    return subprocess.check_output([shell, "-NonInteractive", "-NoProfile", "-Command", script],
                                   text=True, env=env).strip() or None


def compilers(work, cache):
    package = acquire(cache / "is.exe",
                      f"https://github.com/jrsoftware/issrc/releases/download/is-{INNO.replace('.', '_')}/"
                      f"innosetup-{INNO}-x64.exe", INNO_SHA)
    if not signature(package, "Pyrsys B.V."):
        raise ValueError("Unsigned Inno Setup")
    folder = work / "inno"
    subprocess.run([package, "/PORTABLE=1", "/CURRENTUSER", "/VERYSILENT", "/SUPPRESSMSGBOXES",
                    "/SP-", "/NORESTART", f"/DIR={folder}"], check=True, timeout=180)
    archive = acquire(cache / "compiler.zip",
                      f"https://api.nuget.org/v3-flatcontainer/microsoft.net.compilers.toolset/{ROSLYN}/"
                      f"microsoft.net.compilers.toolset.{ROSLYN}.nupkg", ROSLYN_SHA)
    with zipfile.ZipFile(archive) as compiler:
        compiler.extractall(work, [n for n in compiler.namelist() if n.startswith("tasks/net472/")])
    csc = work / "tasks/net472/csc.exe"
    if not signature(csc, ".NET"):
        raise ValueError("Unsigned compiler")
    return folder / "ISCC.exe", csc


def signing(thumbprint, url):
    if not thumbprint and not url:
        return []
    if not re.fullmatch(r"[0-9A-F]{40}", thumbprint or "") or not re.fullmatch(
            r"https://[A-Za-z0-9./_-]+", url or ""):
        raise ValueError("Use a Windows signing identity and HTTPS RFC 3161 service together")
    return ["signtool.exe", "sign", "/sha1", thumbprint, "/fd", "SHA256", "/tr", url, "/td", "SHA256"]


def check_bootstrap(skill):
    """Check the same entry and progressive guide in the wheel and installed profile."""
    entry = (skill / "SKILL.md").read_text(encoding="utf-8")
    if "standalone" not in entry.lower() or "references/installation.md" not in entry:
        raise ValueError("Missing Windows standalone guidance in initialize-aag")
    guide = (skill / "references/installation.md").read_text(encoding="utf-8")
    if not all(term in guide for term in (
            "AAGStandalone_is1", "distribution", "installation.manager", "standalone", "bin\\aag.exe")):
        raise ValueError("Incomplete Windows standalone installation reference")


def build(args, work):
    if not re.fullmatch("[a-f0-9]{40}", args.commit) or digest(args.wheel) != args.wheel_sha:
        raise ValueError("Unexpected candidate or commit")
    with zipfile.ZipFile(args.wheel) as archive:
        check_bootstrap(zipfile.Path(archive) / "aag/packs/software-engineering/skills/initialize-aag")
    sign = signing(args.sign_thumbprint, args.timestamp_url)
    cache = args.cache or work / "downloads"
    cache.mkdir(parents=True, exist_ok=True)
    iscc, csc = compilers(work, cache)
    root = work / "payload"
    metadata = prepare(args.wheel.resolve(), args.commit, root, cache)
    if metadata["wheel_sha256"] != args.wheel_sha or metadata["commit"] != args.commit:
        raise ValueError("The embedded wheel is not the candidate")
    version = metadata["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Expected a stable numeric version")
    launcher = root / "aag.exe"
    framework = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319"
    subprocess.run([csc, "/noconfig", "/nostdlib", "/nologo", "/target:exe", "/platform:x64",
                    "/deterministic", "/optimize+", "/warnaserror", f"/out:{launcher}",
                    *(f"/reference:{framework / name}.dll"
                      for name in ["mscorlib", "System", "System.Core", "System.Web.Extensions"]),
                    SOURCE / "launcher/Aag.cs"], check=True, cwd=work)
    if sign:
        subprocess.run([*sign, launcher], check=True)
        if signature(launcher) != args.sign_thumbprint:
            raise ValueError("Unverified launcher signature")
    files = {p.relative_to(root).as_posix(): digest(p) for p in sorted(root.rglob("*")) if p.is_file()}
    contract = subprocess.check_output([root / "python/python.exe", "-I", "-B", "-c",
                                        "from aag.adapters.installation import STATE_CONTRACT; print(STATE_CONTRACT)"],
                                       cwd=work, text=True).strip()
    metadata.update(schema=1, files=files, state_contract=contract, signer=args.sign_thumbprint,
                    tools={"inno": INNO, "inno_sha256": INNO_SHA, "roslyn": ROSLYN,
                           "roslyn_sha256": ROSLYN_SHA})
    manifest = root / "manifest.json"
    manifest.write_text(json.dumps(metadata, indent=2, sort_keys=True), encoding="ascii")
    args.output.mkdir(parents=True, exist_ok=True)
    name = f"aag-{version}-windows-x64-setup"
    options = ["-dSignedBuild", "-saagsign=" + " ".join(sign) + " $f"] if sign else []
    subprocess.run([iscc, "-ni", "-q", f"-dPayload={root}", f"-dReleaseVersion={version}",
                    f"-dManifestHash={digest(manifest)}", f"-dPayloadSize={sum(p.stat().st_size for p in root.rglob('*') if p.is_file())}",
                    f"-o{args.output.resolve()}", f"-f{name}", *options, SOURCE / "aag-installer.iss"],
                   check=True, cwd=work)
    exe = args.output / f"{name}.exe"
    if signature(exe) != args.sign_thumbprint:
        raise ValueError("Unexpected installer signature")
    print("Signed" if sign else "UNSIGNED DEVELOPMENT", exe.name, digest(exe), flush=True)


if __name__ == "__main__":
    if sys.platform != "win32" or sys.maxsize <= 2**32:
        sys.exit("Windows x64 required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--wheel-sha", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--sign-thumbprint")
    parser.add_argument("--timestamp-url")
    with tempfile.TemporaryDirectory(prefix="aag-build-") as directory:
        build(parser.parse_args(), Path(directory).resolve())
