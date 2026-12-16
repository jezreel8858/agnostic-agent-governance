"""Deterministic distribution checks. No external accounts, tags, uploads or network."""
import io
import json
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
from scripts import build_skills, publish, release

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
