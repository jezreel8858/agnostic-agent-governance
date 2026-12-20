"""Deterministic distribution checks. No external accounts, tags, uploads or network."""
import io
import json
import platform
import re
import tomllib
import zipfile
from pathlib import Path
from urllib.error import HTTPError

import pytest
import yaml

from aag.contracts import distribution
from aag.interfaces.cli import main
from aag.packs import load_manifest, read_pack_file
from scripts import build_skills, lab_candidate, publish, release

ROOT = Path(__file__).resolve().parents[2]
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]
SHA = "a" * 40
ENV = {"GITHUB_REPOSITORY": release.REPO, "GITHUB_REF": release.REF,
       "GITHUB_WORKFLOW_REF": release.WORKFLOW, "GITHUB_EVENT_NAME": "workflow_dispatch",
       "GITHUB_REF_PROTECTED": "true", "GITHUB_WORKFLOW_SHA": SHA, "GITHUB_SHA": SHA,
       "GITHUB_RUN_ID": "123", "RELEASE_TAG": "v" + PROJECT["version"]}
INFO = release.authorize(ENV, PROJECT)


@pytest.mark.parametrize(("field", "value"), [
    ("GITHUB_EVENT_NAME", "pull_request"), ("GITHUB_REPOSITORY", "fork/repo"),
    ("GITHUB_REF", "refs/heads/feat"), ("GITHUB_REF_PROTECTED", "false"),
    ("GITHUB_WORKFLOW_REF", "other.yml"), ("GITHUB_WORKFLOW_SHA", "b" * 40),
    ("RELEASE_TAG", "v0.0.0"), ("GITHUB_SHA", "a" * 7),
])
def test_dispatch_requires_trusted_context(field, value):
    with pytest.raises(ValueError):
        release.authorize({**ENV, field: value}, PROJECT)


def test_wrong_tag_commit(monkeypatch):
    monkeypatch.setattr(release.subprocess, "check_output",
                        lambda args, **kw: ("b" * 40 if "tags/" in args[-1] else SHA))
    with pytest.raises(ValueError, match="Wrong commit"):
        release.check_refs(INFO)


def test_resume_after_main_advances_requires_ancestry_and_same_tag(monkeypatch):
    tag = {"type": "commit", "sha": SHA}
    comparison = {"status": "ahead", "merge_base_commit": {"sha": SHA}}
    monkeypatch.setattr(publish, "gh", lambda _, path: json.dumps(
        comparison if "/compare/" in path else {"object": tag}))
    publish.check_remote(INFO)
    comparison["merge_base_commit"]["sha"] = "b" * 40
    with pytest.raises(ValueError, match="not on main"):
        publish.check_remote(INFO)
    tag["sha"] = "c" * 40
    with pytest.raises(ValueError, match="tag moved"):
        publish.check_remote(INFO)


def test_new_dispatch_refuses_published_version(monkeypatch):
    monkeypatch.setattr(publish, "candidate", lambda: INFO)
    monkeypatch.setattr(publish, "check_remote", lambda info: None)
    monkeypatch.setattr(publish, "index_metadata", lambda info: {"urls": []})
    with pytest.raises(ValueError, match="original run"):
        publish.promote("preflight")


def test_installed_identity_without_git_or_an_index(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(distribution, "files", lambda _: tmp_path)
    monkeypatch.setenv("PATH", "")
    with pytest.raises(SystemExit) as status:
        main(["--version"])
    assert status.value.code == 0
    assert json.loads(capsys.readouterr().out) == {"version": PROJECT["version"]}
    assert main(["distribution"]) == 0
    local = json.loads(capsys.readouterr().out)
    assert local["kind"] == "development" and local["tag"] is local["commit"] is None
    resource = tmp_path / "build.json"
    release.save(resource, INFO)
    assert main(["distribution", "--manager", "pipx"]) == 0
    official = json.loads(capsys.readouterr().out)
    assert INFO.items() <= official.items()
    assert not official["source_authenticated"]
    release.save(resource, dict(INFO, version="9.9.9"))
    with pytest.raises(ValueError):
        distribution.provenance()


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    dist = tmp_path / "dist"
    dist.mkdir()
    wheel = dist / release.wheel_name(INFO)
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("test.dist-info/METADATA", f"Name: {INFO['name']}\nVersion: {INFO['version']}\n")
        archive.writestr("aag/contracts/build.json", json.dumps(INFO))
        for folder in ("contracts/v1", "adapters/skills/seeds"):
            archive.writestr(f"aag/{folder}/file.json", "{}")
        paths = ["manifest.json"]
        for skill in load_manifest()["skills"]:
            paths.extend((skill["path"], *skill.get("references", [])))
        for path in paths:
            archive.writestr("aag/packs/software-engineering/" + path, read_pack_file(path))
    sha = release.digest(wheel)
    for os_name, py in release.MATRIX:
        folder = tmp_path / f"proof-{os_name}-{py}"
        folder.mkdir()
        kits = {}
        if os_name == "windows":
            for profile in release.PROFILES:
                kit = folder / release.kit_name(INFO, py, profile)
                with zipfile.ZipFile(kit, "w") as archive:
                    archive.write(wheel, "wheels/" + wheel.name)
                kits[kit.name] = release.digest(kit)
        skills = build_skills.build(folder / "skills")
        release.save(folder / "report.json", release.proof(INFO, os_name, py, sha, kits, skills))
    return dist, tmp_path, sha


def test_only_promote_original_run_and_exact_bytes(inputs, monkeypatch):
    dist, _, sha = inputs
    sums = release.seal(INFO, *inputs)
    wheel = release.verify_bundle(INFO, dist, sums, sha)
    assert release.digest(wheel) == sha
    assert len(list(dist.glob("*.zip"))) == 6
    for name in build_skills.names(INFO["version"]):
        digest = release.digest(dist / name)
        assert json.loads((dist / "release.json").read_bytes())["files"][name] == digest
        assert f"{digest}  {name}\n" in (dist / "SHA256SUMS").read_text("utf-8")
    with monkeypatch.context() as m:
        m.setenv("GITHUB_RUN_ID", "124")
        with pytest.raises(ValueError, match="workflow run"):
            release.verify_bundle(INFO, dist, sums, sha)
    wheel.write_bytes(b"replacement")
    with pytest.raises(ValueError, match="SHA-256"):
        release.verify_bundle(INFO, dist, sums, sha)


def test_kit_failure_blocks_sealing(inputs):
    dist, folder, _ = inputs
    report = folder / "proof-windows-3.13/report.json"
    release.save(report, {})
    with pytest.raises(ValueError, match="proof"):
        release.seal(INFO, *inputs)
    assert not (dist / "SHA256SUMS").exists()


@pytest.mark.parametrize("all_jobs", [False, True])
def test_skill_archives_must_match_wheel_even_if_reports_agree(inputs, all_jobs):
    dist, folder, _ = inputs
    for os_name, py in release.MATRIX:
        job = folder / f"proof-{os_name}-{py}"
        kit = job / "skills" / build_skills.names(INFO["version"])[0]
        kit.write_bytes(b"different bootstrap")
        report = job / "report.json"
        data = json.loads(report.read_bytes())
        data["skills"][kit.name] = release.digest(kit)
        release.save(report, data)
        if not all_jobs:
            break
    with pytest.raises(ValueError, match="proof"):
        release.seal(INFO, *inputs)
    assert not (dist / "SHA256SUMS").exists()


def test_resume_partial_draft_without_overwrite(inputs, monkeypatch):
    dist = inputs[0]
    release.seal(INFO, *inputs)
    files = {path.name: {"name": path.name, "digest": "sha256:" + release.digest(path),
                         "state": "uploaded"} for path in dist.iterdir()}
    record = {"draft": True, "prerelease": False, "assets": [files["SHA256SUMS"]],
              "body": (dist / "release-notes.md").read_text("utf-8")}
    calls = []

    def remote(*args):
        calls.append(args)
        assert args[:2] == ("release", "upload")
        assert {Path(name).name for name in args[5:]} == files.keys() - {"SHA256SUMS"}
        record["assets"] = list(files.values())

    monkeypatch.setattr(publish, "find_release", lambda info: record)
    monkeypatch.setattr(publish, "gh", remote)
    publish.github(INFO, dist, announce=False, published=False)
    publish.github(INFO, dist, announce=False, published=True)
    assert len(calls) == 1
    with pytest.raises(ValueError, match="destinations"):
        publish.github(INFO, dist, announce=True, published=False)
    files["SHA256SUMS"]["digest"] = "sha256:" + "0" * 64
    with pytest.raises(ValueError, match="conflicting"):
        publish.github(INFO, dist, announce=False, published=True)
    assert len(calls) == 1


def test_index_idempotence_and_conflict(inputs, monkeypatch):
    wheel = inputs[0] / release.wheel_name(INFO)
    data = {"info": INFO, "urls": [{"filename": wheel.name, "digests": {"sha256": inputs[2]},
                                    "yanked": False}]}

    def response(url, timeout):
        result = io.BytesIO(json.dumps(data).encode())
        result.url, result.status = url, 200
        return result

    monkeypatch.setattr(publish, "urlopen", response)
    assert publish.pypi_exists(INFO, wheel)
    wheel.write_bytes(b"wrong")
    with pytest.raises(ValueError, match="Conflicting"):
        publish.pypi_exists(INFO, wheel)

    def absent(url, timeout):
        raise HTTPError(url, 404, "missing", {}, None)

    monkeypatch.setattr(publish, "urlopen", absent)
    assert not publish.pypi_exists(INFO, wheel)


def test_no_credential_no_publication(inputs, monkeypatch):
    dist, tmp, sha = inputs
    sums = release.seal(INFO, *inputs)
    monkeypatch.chdir(tmp)
    monkeypatch.setenv("WHEEL_SHA", sha)
    monkeypatch.setenv("SUMS_SHA", sums)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN", raising=False)
    monkeypatch.setattr(publish, "candidate", lambda: INFO)
    with pytest.raises(ValueError, match="credential"):
        publish.promote("stage")
    monkeypatch.setattr(publish, "check_remote", lambda info: None)
    monkeypatch.setattr(publish, "pypi_exists", lambda *args: False)
    with pytest.raises(ValueError, match="OIDC"):
        publish.promote("pypi")
    assert not Path("pypi").exists()


def test_release_permissions_and_graph():
    workflows = ROOT / ".github/workflows"
    ci = (workflows / "ci.yml").read_text("utf-8")
    source = (workflows / "release.yml").read_text("utf-8")
    data = yaml.load(source, Loader=yaml.BaseLoader)
    assert set(data["on"]) == {"workflow_dispatch"}
    assert data["permissions"] == {"contents": "read"}
    assert "id-token:" not in ci and "contents: write" not in ci and "scripts.publish" not in ci
    assert "skip-existing" not in source
    assert source.count("scripts.release build") == 1
    for line in re.findall(r"uses: (\S+)", source):
        assert line.startswith("./") or re.fullmatch(r"[^@]+@[a-f0-9]{40}", line)
    jobs = data["jobs"]
    assert jobs["prove"]["needs"] == "build"
    assert "prove" in jobs["seal"]["needs"]
    for name, job in jobs.items():
        if name in ("stage", "pypi", "announce"):
            assert "github.ref_protected" in job["if"] and "workflow_dispatch" in job["if"]
            assert "seal" in job["needs"] and job["environment"]
            assert job["permissions"] == ({"contents": "read", "id-token": "write"}
                                          if name == "pypi" else {"contents": "write"})
        else:
            assert "permissions" not in job
    assert "stage" in jobs["pypi"]["needs"] and "pypi" in jobs["announce"]["needs"]
    assert data["on"]["workflow_dispatch"]["inputs"]["profile"]["default"] == "standard"
    assert "windows-signed" in jobs["sign"]["if"] and "github.ref_protected" in jobs["sign"]["if"]
    assert jobs["sign"]["environment"] == "windows-signing"
    assert jobs["sign"]["runs-on"]["group"] == "aag-windows-signing"
    assert "prove" in jobs["sign"]["needs"]
    assert "sign" in jobs["prove-installer"]["needs"]
    assert jobs["prove-installer"]["runs-on"] == "windows-2025"
    assert "prove-installer" in jobs["seal"]["needs"]
    assert "needs.prove-installer.result == 'success'" in jobs["seal"]["if"]
    assert "needs.prove-installer.result == 'skipped'" in jobs["seal"]["if"]
    assert "secrets." not in ci and "windows-signing" not in ci
    development = yaml.load(ci, Loader=yaml.BaseLoader)["jobs"]["windows-installer"]
    assert development["runs-on"] == "windows-2025" and "environment" not in development
    assert "unsigned-development-" in ci
    action = ROOT / ".github/actions/windows-installer/action.yml"
    steps = yaml.load(action.read_text("utf-8"), Loader=yaml.BaseLoader)["runs"]["steps"]
    assert "Get-AuthenticodeSignature" in steps[1]["run"]
    for step in steps:
        if step["shell"] == "python":
            compile(step["run"], str(action), "exec")


def test_lab_candidate_only_after_windows_313_proofs():
    ci = yaml.load((ROOT / ".github/workflows/ci.yml").read_text("utf-8"), Loader=yaml.BaseLoader)
    assert ci["permissions"] == {"contents": "read"}
    jobs = ci["jobs"]
    quality = jobs["windows-quality"]
    assert "permissions" not in quality and "environment" not in quality
    steps = quality["steps"]
    assert quality["needs"] == "windows-build"
    assert sum("python -m build" in s.get("run", "") for s in jobs["windows-build"]["steps"]) == 1
    assert all(s["if"] == "runner.os != 'Windows'" for s in steps
               if "python -m build" in s.get("run", ""))
    assert any(s.get("run") == "python -m scripts.ci install" for s in steps)
    final = jobs["candidate"]
    assert set(final["needs"]) == set(jobs) - {"candidate"}
    assert final["runs-on"] == "windows-latest"
    assert final["steps"][1]["with"]["python-version"] == "3.13"
    assert not any("python -m build" in s.get("run", "") for s in final["steps"])
    gate, prepare, upload = final["steps"][-3:]
    assert gate["run"] == "python -m scripts.ci gate"
    assert all("if" not in step for step in final["steps"])
    assert prepare["run"] == "python -m scripts.lab_candidate"
    assert prepare["env"]["TESTED_WHEEL_SHA256"] == "${{ needs.windows-build.outputs.sha313 }}"
    assert ci["env"]["PR_HEAD_SHA"] == "${{ github.event.pull_request.head.sha }}"
    assert re.fullmatch("actions/upload-artifact@[0-9a-f]{40}", upload["uses"])
    assert upload["with"]["if-no-files-found"] == "error"
    assert upload["with"]["name"] == (
        "aag-${{ steps.lab.outputs.version }}-lab-candidate-${{ github.run_id }}-${{ github.run_attempt }}"
    )
    assert upload["with"]["path"].splitlines() == [
        "dist/${{ steps.lab.outputs.wheel }}", "dist/SHA256SUMS", "dist/candidate.json"
    ]


@pytest.mark.parametrize("event", ["pull_request", "push"])
def test_lab_candidate_binds_unchanged_wheel_to_run(tmp_path, event):
    wheel = tmp_path / release.wheel_name(PROJECT)
    extras = sorted(PROJECT["optional-dependencies"])
    metadata = f"Name: {PROJECT['name']}\nVersion: {PROJECT['version']}\n"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("test.dist-info/METADATA", metadata + "".join(
            f"Provides-Extra: {name}\n" for name in extras
        ))
    sha = release.digest(wheel)
    env = dict(ENV, GITHUB_EVENT_NAME=event, PR_HEAD_SHA="b" * 40, GITHUB_RUN_ATTEMPT="2",
               TESTED_WHEEL_SHA256=sha)
    lab_candidate.prepare(tmp_path, PROJECT, env)
    assert release.digest(wheel) == sha
    assert (tmp_path / "SHA256SUMS").read_bytes() == f"{sha}  {wheel.name}\n".encode()
    assert json.loads((tmp_path / "candidate.json").read_bytes()) == {
        "name": PROJECT["name"], "version": PROJECT["version"],
        "kind": "development", "purpose": "qualification",
        "wheel": wheel.name, "sha256": sha, "tested_sha": SHA,
        "pr_head_sha": "b" * 40 if event == "pull_request" else None,
        "run_id": "123", "run_attempt": "2", "os": platform.platform(),
        "python": platform.python_version(), "extras": extras,
    }
    with pytest.raises(ValueError, match="metadata"):
        lab_candidate.prepare(tmp_path, {**PROJECT, "optional-dependencies": {}}, env)
    with zipfile.ZipFile(wheel, "a") as archive:
        archive.writestr("aag/contracts/build.json", json.dumps(INFO))
    with pytest.raises(ValueError, match="changed"):
        lab_candidate.prepare(tmp_path, PROJECT, env)
    with pytest.raises(ValueError, match="development"):
        lab_candidate.prepare(tmp_path, PROJECT, dict(env, TESTED_WHEEL_SHA256=release.digest(wheel)))


def test_distribution_profiles_fail_closed(monkeypatch):
    monkeypatch.setenv("RELEASE_PROFILE", "windows-unsigned")
    with pytest.raises(ValueError, match="profile"):
        release.release_profile()
    monkeypatch.setenv("RELEASE_PROFILE", "windows-signed")
    monkeypatch.delenv("WINDOWS_SIGN_THUMBPRINT", raising=False)
    with pytest.raises(ValueError, match="certificate"):
        release.release_profile()


def test_standard_excludes_windows_setup_and_its_proof(inputs):
    dist, tmp, sha = inputs
    folder = tmp / release.INSTALLER_PROOF
    folder.mkdir()
    with pytest.raises(ValueError, match="proof set"):
        release.seal(INFO, *inputs)
    folder.rmdir()
    sums = release.seal(INFO, *inputs)
    (dist / release.installer_name(INFO)).write_bytes(b"unexpected")
    with pytest.raises(ValueError, match="release files"):
        release.verify_bundle(INFO, dist, sums, sha)


@pytest.fixture
def signed_inputs(monkeypatch):
    monkeypatch.setenv("RELEASE_PROFILE", "windows-signed")
    monkeypatch.setenv("WINDOWS_SIGN_THUMBPRINT", "A" * 40)


def signed_proof(tmp, sha, monkeypatch):
    folder = tmp / release.INSTALLER_PROOF
    folder.mkdir()
    # A fixture for the proof contract. The Windows job checks the real signature.
    exe = folder / release.installer_name(INFO)
    exe.write_bytes(b"fixture")
    exe_sha = release.digest(exe)
    monkeypatch.setenv("INSTALLER_SHA", exe_sha)
    metrics = dict.fromkeys(release.INSTALLER_METRICS, 1)
    metrics["installer_bytes"] = exe.stat().st_size
    checks = {"schema": 1, "commit": SHA, "wheel_sha256": sha, "installer_sha256": exe_sha,
              "launcher_sha256": "b" * 64, "manifest_sha256": "c" * 64, "signer": "A" * 40,
              "checks": [f"W{i:02}" for i in range(1, 41)],
              "python": release.EMBEDDED_PYTHON, "metrics": metrics}
    proof = release.installer_proof(INFO, folder, sha, exe_sha, checks)
    release.save(folder / "report.json", proof)
    return exe, proof


def test_signed_profile_requires_original_installer_and_evidence(signed_inputs, inputs, monkeypatch):
    dist, tmp, sha = inputs
    with pytest.raises(ValueError, match="proof set"):
        release.seal(INFO, *inputs)
    exe, proof = signed_proof(tmp, sha, monkeypatch)
    checks = proof["standalone"]
    exe_sha = release.digest(exe)
    release.check_installer(exe, dict(checks, signer=None), SHA, sha, exe_sha, None)
    for changed in ({"signer": None}, {"signer": "B" * 40}, {"wheel_sha256": "0" * 64},
                    {"commit": "e" * 40}, {"checks": checks["checks"][:-1]},
                    {"installer_sha256": "0" * 64}, {"python": "3.13.17"}, {"metrics": {}},
                    {"metrics": dict(checks["metrics"], installer_bytes=1)}, {"extra": 1}):
        with pytest.raises(ValueError):
            release.installer_proof(INFO, exe.parent, sha, exe_sha, checks | changed)
    exe.write_bytes(b"altered")
    with pytest.raises(ValueError, match="installer bytes"):
        release.seal(INFO, *inputs)
    assert not (dist / "SHA256SUMS").exists()


def test_signed_profile_preserves_partial_promotion_and_pypi_is_wheel_only(
        signed_inputs, inputs, monkeypatch):
    dist, tmp, sha = inputs
    exe, proof = signed_proof(tmp, sha, monkeypatch)
    checks = proof["standalone"]
    exe_sha = release.digest(exe)
    sums = release.seal(INFO, *inputs)
    wheel = release.verify_bundle(INFO, dist, sums, sha)
    assert f"{exe_sha}  {exe.name}" in (dist / "SHA256SUMS").read_text("utf-8")
    assert json.loads((dist / "compatibility.json").read_bytes())[-1] == proof
    assert json.loads((dist / "release.json").read_bytes())["files"][exe.name] == exe_sha
    assert checks["signer"] in (dist / "release-notes.md").read_text("utf-8")
    files = [{"name": p.name, "digest": "sha256:" + release.digest(p), "state": "uploaded"}
             for p in dist.iterdir() if p.name != exe.name]
    notes = (dist / "release-notes.md").read_text("utf-8")
    draft = {"draft": True, "prerelease": False, "body": notes, "assets": files}
    assert publish.missing_assets(draft, notes, dist) == [exe.name]
    monkeypatch.chdir(tmp)
    for k, v in {"WHEEL_SHA": sha, "SUMS_SHA": sums, "ACTIONS_ID_TOKEN_REQUEST_URL": "fixture",
                 "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "fixture", "GITHUB_OUTPUT": str(tmp / "output")}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(publish, "candidate", lambda: INFO)
    monkeypatch.setattr(publish, "check_remote", lambda info: None)
    monkeypatch.setattr(publish, "pypi_exists", lambda *args: False)
    publish.promote("pypi")
    assert list((tmp / "pypi").iterdir()) == [tmp / "pypi" / wheel.name]
    with monkeypatch.context() as context:
        context.setenv("RELEASE_PROFILE", "standard")
        with pytest.raises(ValueError, match="release files"):
            release.verify_bundle(INFO, dist, sums, sha)
    (dist / exe.name).unlink()
    with pytest.raises(ValueError, match="release files"):
        release.verify_bundle(INFO, dist, sums, sha)
