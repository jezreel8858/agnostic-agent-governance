"""Build one tagged wheel and bind tested assets to a single Actions run.

Run from the repository root. Only the build step needs Git or a build frontend.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from email.parser import BytesParser
from pathlib import Path

from scripts import build_skills
from scripts.windows_runtime import PYTHON as EMBEDDED_PYTHON

REPO = "jezreel8858/agnostic-agent-governance"
REF = "refs/heads/main"
WORKFLOW = f"{REPO}/.github/workflows/release.yml@{REF}"
MATRIX = [(os_name, py) for os_name in ("ubuntu", "macos", "windows") for py in ("3.12", "3.13")]
PROFILES = ("minimal", "mcp")
SHELLS = {"3.12": ("cmd", "windows-powershell"), "3.13": ("pwsh", "git-bash")}
INSTALLER_PROOF = "proof-windows-installer"
INSTALLER_METRICS = {"installer_bytes", "runtime_bytes", "install_ms", "cli_ms",
                     "mcp_ms", "update_ms", "rerun_ms", "components"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")


def output(key, value):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        print(f"{key}={value}", file=stream)


def authorize(env, project):
    expected = {"GITHUB_REPOSITORY": REPO, "GITHUB_EVENT_NAME": "workflow_dispatch",
                "GITHUB_REF": REF, "GITHUB_REF_PROTECTED": "true", "GITHUB_WORKFLOW_REF": WORKFLOW}
    require(all(env.get(k) == v for k, v in expected.items()), "Unauthorized release context")
    commit = env["GITHUB_SHA"]
    require(re.fullmatch("[0-9a-f]{40}", commit) and env["GITHUB_WORKFLOW_SHA"] == commit
            and re.fullmatch("[1-9][0-9]*", env["GITHUB_RUN_ID"]), "Invalid workflow revision/run")
    version = project["version"]
    require(project["name"] == "agnostic-agent-governance"
            and re.fullmatch(r"(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2}", version, re.ASCII)
            and env["RELEASE_TAG"] == f"v{version}", "Tag must match stable package version")
    return {"schema": 1, "name": project["name"], "version": version, "commit": commit,
            "tag": env["RELEASE_TAG"], "kind": "release"}


def candidate():
    release_profile()
    return authorize(os.environ, tomllib.loads(Path("pyproject.toml").read_text("utf-8"))["project"])


def release_profile():
    profile = os.environ.get("RELEASE_PROFILE", "standard")
    require(profile in ("standard", "windows-signed"), "Invalid distribution profile")
    if profile == "windows-signed":
        require(re.fullmatch("[A-F0-9]{40}", os.environ.get("WINDOWS_SIGN_THUMBPRINT", "")),
                "Expected a pinned Windows signing certificate")
    return profile


def revision(info):
    return dict(info, run=os.environ["GITHUB_RUN_ID"], workflow=WORKFLOW,
                distribution_profile=release_profile())


def wheel_name(info):
    return f"{info['name'].replace('-', '_')}-{info['version']}-py3-none-any.whl"


def kit_name(info, py, profile):
    return f"aag-{info['version']}-windows-x64-py{py.replace('.', '')}-{profile}.zip"


def installer_name(info):
    return f"aag-{info['version']}-windows-x64-setup.exe"


def verify_wheel(directory, info, expected):
    path = directory / wheel_name(info)
    require(list(directory.glob("*.whl")) == [path] and digest(path) == expected,
            "Unexpected wheel or SHA-256")
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        require(len(names) == len(set(names)), "Repeated wheel entry")
        metadata, = [s for s in names if s.endswith(".dist-info/METADATA")]
        msg = BytesParser().parsebytes(archive.read(metadata))
        require(msg.get_all("Name") == [info["name"]] and msg.get_all("Version") == [info["version"]]
                and json.loads(archive.read("aag/contracts/build.json")) == info,
                "Inconsistent wheel metadata or provenance")
        for prefix in ("aag/contracts/v1/", "aag/packs/software-engineering/",
                       "aag/adapters/skills/seeds/"):
            require(any(n.startswith(prefix) and n.endswith(".json") for n in names),
                    f"Missing packaged resources in {prefix}")
    return path


def check_refs(info):
    for ref in ("HEAD", "refs/remotes/origin/main", "refs/tags/" + info["tag"]):
        sha = subprocess.check_output(["git", "rev-parse", "--verify", ref + "^{commit}"],
                                      text=True).strip()
        require(sha == info["commit"], f"Wrong commit for {ref}")


def build(info, dist):
    check_refs(info)
    require(os.environ["GITHUB_RUN_ATTEMPT"] == "1",
            "Do not rebuild a candidate. Re-run failed jobs only or issue a new version.")
    dist.mkdir()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        tar = root / "source.tar"
        subprocess.run(["git", "archive", "--format=tar", "-o", str(tar), info["commit"],
                        "src", "pyproject.toml", "README.md"], check=True)
        with tarfile.open(tar) as archive:
            archive.extractall(root, filter="data")
        save(root / "src/aag/contracts/build.json", info)
        subprocess.run([sys.executable, "-m", "build", "--wheel", "--no-isolation",
                        "--outdir", str(dist.absolute())],
                       cwd=root, check=True)
    sha = digest(dist / wheel_name(info))
    verify_wheel(dist, info, sha)
    output("wheel_sha", sha)


def proof(info, os_name, py, wheel_sha, kits, skills):
    return {**revision(info), "os": os_name, "python": py, "wheel_sha256": wheel_sha,
            "managers": ["uv", "pipx", "pip"], "profiles": list(PROFILES),
            "kit_shells": list(SHELLS[py]) if os_name == "windows" else [], "kits": kits,
            "skills": skills}


def skill_hashes(info, wheel):
    """Check the expected canonical bytes without executing or extracting the wheel."""
    prefix = "aag/packs/software-engineering/"
    with zipfile.ZipFile(wheel) as package:
        def read(path):
            return package.read(prefix + path).decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")

        resources = build_skills.contents(info["version"], json.loads(read("manifest.json")), read)
    return {name: hashlib.sha256(build_skills.archive(files)).hexdigest()
            for name, files in resources.items()}


def check_installer(path, checks, commit, wheel_sha, expected_sha, signer):
    """Validate the evidence produced by the Windows job, including the final EXE bytes."""
    required = [f"W{i:02}" for i in range(1, 41)]
    require(path.is_file() and not path.is_symlink() and digest(path) == expected_sha,
            "Unexpected installer bytes")
    require(isinstance(checks, dict) and checks.keys() == {
        "schema", "commit", "wheel_sha256", "installer_sha256", "launcher_sha256",
        "manifest_sha256", "python", "checks", "metrics", "signer",
    } and type(checks["schema"]) is int and checks["schema"] == 1
        and checks["commit"] == commit and checks["wheel_sha256"] == wheel_sha
        and checks["installer_sha256"] == expected_sha and checks["signer"] == signer
        and checks["python"] == EMBEDDED_PYTHON
        and all(isinstance(checks[k], str) and re.fullmatch("[a-f0-9]{64}", checks[k]) for k in
                ("launcher_sha256", "manifest_sha256"))
        and (checks["checks"] == required or
             (signer is None and checks["checks"] == [w for w in required if w != "W04"])),
        "Incomplete or mismatched installer proof")
    metrics = checks["metrics"]
    require(isinstance(metrics, dict) and metrics.keys() == INSTALLER_METRICS
            and all(type(m) is int and m >= 0 for m in metrics.values())
            and metrics["installer_bytes"] == path.stat().st_size > 0
            and metrics["runtime_bytes"] > 0 and metrics["components"] > 0,
            "Invalid Windows installer measurements")


def installer_proof(info, folder, wheel_sha, installer_sha, checks):
    require(release_profile() == "windows-signed", "Unexpected installer proof")
    path = folder / installer_name(info)
    check_installer(path, checks, info["commit"], wheel_sha, installer_sha,
                    os.environ["WINDOWS_SIGN_THUMBPRINT"])
    return {**revision(info), "os": "windows", "artifact": path.name, "standalone": checks}


def seal(info, dist, proofs, wheel_sha):
    signed = release_profile() == "windows-signed"
    expected = {f"proof-{os_name}-{py}" for os_name, py in MATRIX}
    if signed:
        expected.add(INSTALLER_PROOF)
    require({p.name for p in proofs.glob("proof-*")} == expected,
            "Unexpected distribution proof set")
    require({p.name for p in dist.iterdir()} == {wheel_name(info)}, "Unexpected seal inputs")
    wheel = verify_wheel(dist, info, wheel_sha)
    skills = skill_hashes(info, wheel)
    rows = []
    for os_name, py in MATRIX:
        folder = proofs / f"proof-{os_name}-{py}"
        kits = {}
        if os_name == "windows":
            for profile in PROFILES:
                name = kit_name(info, py, profile)
                kit = folder / name
                kits[name] = digest(kit)
                with zipfile.ZipFile(kit) as archive:
                    with archive.open("wheels/" + wheel.name) as entry:
                        require(hashlib.file_digest(entry, "sha256").hexdigest() == wheel_sha,
                                "Kit contains a different wheel")
        report = json.loads((folder / "report.json").read_bytes())
        require(report == proof(info, os_name, py, wheel_sha, kits, skills)
                and {p.name for p in folder.iterdir()} == {"report.json", "skills", *kits}
                and {p.name: digest(p) for p in (folder / "skills").iterdir()} == skills,
                "Incomplete or mismatched proof")
        if not rows:
            for name in skills:
                shutil.copyfile(folder / "skills" / name, dist / name)
        for name in kits:
            shutil.copyfile(folder / name, dist / name)
        rows.append(report)
    windows = ""
    if signed:
        folder = proofs / INSTALLER_PROOF
        name = installer_name(info)
        require({p.name for p in folder.iterdir()} == {name, "report.json"},
                "Unexpected installer proof files")
        report = json.loads((folder / "report.json").read_bytes())
        require(report == installer_proof(info, folder, wheel_sha, os.environ["INSTALLER_SHA"],
                                          report.get("standalone")),
                "Installer proof belongs to another run")
        rows.append(report)
        shutil.copyfile(folder / name, dist / name)
        windows = (f" [Instalador Windows x64](https://github.com/{REPO}/blob/"
                   f"{info['commit']}/docs/how-to/windows-installer.md) "
                   f"com Authenticode ({report['standalone']['signer']}).")
    save(dist / "compatibility.json", rows)
    notes = (f"AAG {info['tag']} · {info['commit']}\n\n"
             f"Wheel Python, skill initialize-aag, pacote de skills e kits Windows x64 "
             f"3.12/3.13 (minimal e MCP).{windows} "
             f"Confira SHA256SUMS por canal independente antes de executar.\n\n"
             f"[Instalação](https://github.com/{REPO}/blob/{info['commit']}/docs/how-to/installation.md)"
             f" · [Inicialização](https://github.com/{REPO}/blob/{info['commit']}/docs/how-to/initialize-aag.md)"
             f" · [Mudanças](https://github.com/{REPO}/blob/{info['commit']}/CHANGELOG.md)"
             f" · [Provas](https://github.com/{REPO}/actions/runs/{os.environ['GITHUB_RUN_ID']})")
    (dist / "release-notes.md").write_text(notes, encoding="utf-8", newline="\n")
    save(dist / "release.json", {**revision(info), "files": hashes(dist)})
    (dist / "SHA256SUMS").write_bytes(checksums(dist))
    return digest(dist / "SHA256SUMS")


def hashes(dist):
    return {p.name: digest(p) for p in sorted(dist.iterdir()) if p.name != "SHA256SUMS"}


def checksums(dist):
    return "".join(f"{sha}  {name}\n" for name, sha in hashes(dist).items()).encode()


def verify_bundle(info, dist, sums_sha, wheel_sha):
    expected = {"release.json", "release-notes.md", "compatibility.json", "SHA256SUMS",
                *build_skills.names(info["version"]),
                wheel_name(info), *(kit_name(info, py, p) for py in SHELLS for p in PROFILES)}
    signed = release_profile() == "windows-signed"
    if signed:
        expected.add(installer_name(info))
    require({p.name for p in dist.iterdir()} == expected and
            all(p.is_file() and not p.is_symlink() for p in dist.iterdir()), "Unexpected release files")
    sums = dist / "SHA256SUMS"
    require(digest(sums) == sums_sha and sums.read_bytes() == checksums(dist),
            "Release SHA-256 mismatch")
    manifest = json.loads((dist / "release.json").read_bytes())
    files = hashes(dist)
    del files["release.json"]
    require(manifest == {**revision(info), "files": files}, "Release does not match workflow run")
    rows = json.loads((dist / "compatibility.json").read_bytes())
    require(len(rows) == len(MATRIX) + int(signed), "Unexpected compatibility matrix")
    if signed:
        row = rows[-1]
        require(row == installer_proof(info, dist, wheel_sha, files[installer_name(info)],
                                       row.get("standalone")),
                "Invalid installer compatibility proof")
    return verify_wheel(dist, info, wheel_sha)


if __name__ == "__main__":
    command, = sys.argv[1:]
    info = candidate()
    dist = Path("dist")
    if command == "build":
        build(info, dist)
    elif command == "verify-wheel":
        verify_wheel(dist, info, os.environ["WHEEL_SHA"])
    elif command == "seal":
        sha = seal(info, dist, Path("proofs"), os.environ["WHEEL_SHA"])
        verify_bundle(info, dist, sha, os.environ["WHEEL_SHA"])
        output("sums_sha", sha)
        print("SHA256SUMS", sha)
    else:
        raise SystemExit("Expected build, verify-wheel or seal")
