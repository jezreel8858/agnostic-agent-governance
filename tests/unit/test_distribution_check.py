"""Exercise release-consumer fixtures without accounts or published packages."""

import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


@pytest.fixture
def check(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import distribution_check
    return distribution_check


@pytest.fixture
def wheel(tmp_path):
    artifact = tmp_path / "agnostic_agent_governance-1.2.3-py3-none-any.whl"
    prefix = "agnostic_agent_governance-1.2.3.dist-info/"
    with ZipFile(artifact, "w") as archive:
        archive.writestr(prefix + "METADATA", "Name: agnostic-agent-governance\nVersion: 1.2.3\n")
        archive.writestr("aag/contracts/build.json", json.dumps({
            "schema": 1, "name": "agnostic-agent-governance", "version": "1.2.3",
            "kind": "release", "commit": "a" * 40, "tag": "v1.2.3",
        }))
    return artifact


def test_only_selected_package_served_and_hashed_by_normalized_project(check, tmp_path, wheel):
    other = tmp_path / "packages"
    other.mkdir()
    (other / wheel.name).write_bytes(b"wrong AAG")
    (other / "Example_dep-2-py3-none-any.whl").write_bytes(b"sample")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with check.index(tmp_path / "server", wheel, other) as (url, requests):
        with opener.open(url + check.NAME + "/", timeout=5) as page:
            assert hashlib.sha256(wheel.read_bytes()).hexdigest().encode() in page.read()
        with opener.open(url + check.NAME + "/" + wheel.name, timeout=5) as response:
            assert response.read() == wheel.read_bytes()
        with opener.open(url + "example-dep/", timeout=5) as page:
            assert b"Example_dep-2" in page.read()
        assert f"/simple/{check.NAME}/{wheel.name}" in requests


def test_consumer_isolated_from_parent_env_and_cache(check, tmp_path, monkeypatch):
    for key in ("PIP_EXTRA_INDEX_URL", "PIP_FIND_LINKS", "UV_INDEX", "UV_DEFAULT_INDEX",
                "PYTHONPATH", "AAG_RUNTIME_DIR", "PIPX_SHARED_LIBS", "RUNNER_TEMP"):
        monkeypatch.setenv(key, "forbidden")
    monkeypatch.setenv("PROCESSOR_ARCHITECTURE", "x86")
    monkeypatch.setenv("PROCESSOR_ARCHITEW6432", "AMD64")
    child = check.environment(tmp_path)
    assert "forbidden" not in child.values()
    assert {"PROCESSOR_ARCHITECTURE", "PROCESSOR_ARCHITEW6432"}.isdisjoint(child)
    assert child["PIP_CONFIG_FILE"] == os.devnull
    assert child["TMPDIR"] == child["TEMP"] == child["TMP"] == str(tmp_path / "tmp")
    assert not list((tmp_path / "cache").iterdir())
    user = check.runner(tmp_path, child)(
        sys.executable, "-I", "-B", "-c", "import getpass; print(getpass.getuser())", raw=True
    )
    assert user.strip() == "fixture"


def test_clean_bootstrap_is_private_and_disposable(check, tmp_path, monkeypatch, capsys):
    for key in ("PYTHONHOME", "PYTHONPATH", "PIP_CONFIG_FILE", "PIP_FIND_LINKS", "PIP_INDEX_URL"):
        monkeypatch.setenv(key, "forbidden")
    work = tmp_path / "instalação isolada"
    env = check.environment(work)
    with check.clean_python(work, env) as python:
        assert python != Path(sys.executable)
        assert "forbidden" not in env.values()
        assert env["PIP_NO_INDEX"] == env["PIP_NO_CACHE_DIR"] == "1"
        prefix = check.runner(work, env)(
            python, "-I", "-B", "-c", "import json, sys; print(json.dumps(sys.prefix))"
        )
        assert Path(prefix) == python.parent.parent
        assert python.parent.parent.parent == work.resolve()
    assert not python.parent.parent.exists()
    before, after = capsys.readouterr().out.splitlines()
    assert "before" in before and "after" in after and str(tmp_path) not in before + after
    report = json.loads(before.split(": ", 1)[1])
    assert report == json.loads(after.split(": ", 1)[1])
    assert list(report["distributions"]) == ["pip"]
    assert report["isolated_prefix"] and not report["system_site_packages"]


@pytest.mark.parametrize("stray", ["yaml.py", "transitive-1.dist-info/METADATA"])
def test_contaminated_consumer_fails_and_is_removed(check, tmp_path, capfd, stray):
    env = check.environment(tmp_path)
    with pytest.raises(subprocess.CalledProcessError):
        with check.clean_python(tmp_path, env) as python:
            site = check.runner(tmp_path, env)(
                python,
                "-I",
                "-B",
                "-c",
                "import json, sysconfig; print(json.dumps(sysconfig.get_path('purelib')))",
            )
            marker = Path(site) / stray
            assert marker.is_relative_to(python.parent.parent)
            marker.parent.mkdir(exist_ok=True)
            marker.write_text("Name: transitive\nVersion: 1\n" if "/" in stray else "")
    assert "Contaminated bootstrap interpreter" in capfd.readouterr().err
    assert not python.parent.parent.exists()


@pytest.mark.parametrize("wrapper", [True, False])
def test_wheelhouse_uses_the_consumer_even_through_powershell(
    check, tmp_path, wheel, monkeypatch, wrapper
):
    import install_check

    consumer = tmp_path / "Python limpo" / "python"
    args = SimpleNamespace(
        wheel=wheel, wheelhouse=tmp_path, powershell=wrapper, shell=None, with_mcp=True
    )
    monkeypatch.setenv("PYTHONHOME", "forbidden")
    monkeypatch.setenv("PYTHONPATH", "forbidden")
    monkeypatch.setenv("PIP_EXTRA_INDEX_URL", "forbidden")

    def capture(args, scripts, home, env, *, interpreter):
        assert interpreter == consumer
        assert "forbidden" not in env.values()
        command, witness = bootstrap(args, scripts, home, env, interpreter=interpreter)
        if wrapper:
            assert command[0] == "powershell.exe" and witness == scripts / "shell.txt"
            assert env["CHECK_ARG_0"] == str(scripts / "install.ps1")
            assert env["CHECK_ARG_1"] == "-Python" and env["CHECK_ARG_2"] == str(consumer)
            assert "-Python $env:CHECK_ARG_2" in command[-1]
        else:
            assert command[:4] == [consumer, "-I", "-B", scripts / "install.py"]
        raise StopIteration

    bootstrap = install_check._bootstrap
    monkeypatch.setattr(install_check, "clean_python", lambda *args: nullcontext(consumer))
    monkeypatch.setattr(install_check, "_bootstrap", capture)
    with pytest.raises(StopIteration):
        install_check.exercise(args, tmp_path)


def test_transferred_zip_never_runs_with_builder_python(check, tmp_path, wheel, monkeypatch):
    kit = tmp_path / "kit-minimal.zip"
    with ZipFile(kit, "w") as archive:
        archive.write(wheel, "wheels/" + wheel.name)
    consumer = tmp_path / "clean" / "python"
    entry = tmp_path / "entry"
    calls = []

    def shell_command(command, scripts, env, shell):
        witness = scripts / "shell.txt"
        witness.write_text(shell, encoding="ascii")
        return command, witness

    def run(*command):
        assert command[:3] == (consumer, "-I", "-B")
        assert command[3] == tmp_path / "bootstrap" / kit.name
        calls.append(command[6:])
        if "--apply" in command:
            entry.unlink()
            return {"status": "passed"}
        if "--uninstall" in command:
            return {"status": "planned"}
        entry.touch()
        return {
            "executable": str(entry),
            "changed": len(calls) == 1,
            "active": {"mcp": False, "sha256": check._digest(wheel)},
        }

    monkeypatch.setattr(check, "clean_python", lambda *args: nullcontext(consumer))
    monkeypatch.setattr(check, "shell_command", shell_command)
    monkeypatch.setattr(check, "runner", lambda *args: run)
    monkeypatch.setattr(check, "verify", lambda *args: None)
    monkeypatch.setattr(check, "exercise_projects", lambda *args: {})
    check.offline(tmp_path, wheel, kit, check._digest(kit), "cmd")
    assert calls == [(), (), ("--uninstall",), ("--uninstall", "--apply")]


def test_restricted_windows_plans_require_known_architecture_and_stable_identity(check):
    plan = {
        "environment": {"architecture": "AMD64", "interpreter": "python.exe"},
        "inputs_digest": "a" * 64,
        "plan_digest": "b" * 64,
    }
    check._check_repeated_plan(plan, json.loads(json.dumps(plan)))
    for architecture in ("", "unknown"):
        invalid = dict(plan, environment={"architecture": architecture})
        with pytest.raises(AssertionError):
            check._check_repeated_plan(invalid, invalid)
    for change in (
        {"environment": dict(plan["environment"], architecture="ARM64")},
        {"environment": dict(plan["environment"], interpreter="other.exe")},
        {"inputs_digest": "c" * 64},
        {"plan_digest": "d" * 64},
    ):
        with pytest.raises(AssertionError):
            check._check_repeated_plan(plan, dict(plan, **change))


def test_matrix_exercises_pinned_and_unpinned_installs(check):
    for manager in ("uv", "pipx", "pip"):
        assert check.requirement(manager, False, "1.2.3", (3, 12)) == check.NAME
        assert check.requirement(manager, True, "1.2.3", (3, 12)) == check.NAME + "[mcp]==1.2.3"
        expected = check.NAME + ("[mcp]==1.2.3" if manager == "pip" else "[mcp]")
        assert check.requirement(manager, True, "1.2.3", (3, 13)) == expected


def test_synthetic_versions_do_not_inherit_official_claims(check, tmp_path, wheel):
    from install_check import _release

    assert check.identity(wheel)["kind"] == "release"
    candidate = _release(wheel, tmp_path)
    info = check.identity(candidate)
    assert info["version"] == "1.2.3+candidate" and info["kind"] == "development"
    assert info["commit"] is None and info["tag"] is None
    with ZipFile(candidate) as archive:
        assert "aag/contracts/build.json" not in archive.namelist()


def test_zip_rejected_before_reading_or_running_bootstrap(check, tmp_path, wheel):
    kit = tmp_path / "candidate.zip"
    kit.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="trusted SHA-256"):
        check.offline(tmp_path, wheel, kit, "0" * 64, "cmd")
    assert not (tmp_path / "home").exists()


def test_second_kit_requires_its_own_external_digest_and_exact_candidate(check, tmp_path, wheel):
    from install_check import _release

    candidate = _release(wheel, tmp_path)
    destination = tmp_path / "consumer"
    destination.mkdir()
    second = tmp_path / "second.zip"
    member = "wheels/" + candidate.name
    with ZipFile(second, "w") as kit:
        kit.write(candidate, member)
    trusted = check._digest(second)
    received = check.transfer(destination, candidate, second, trusted)
    assert received.read_bytes() == second.read_bytes()
    with ZipFile(second, "w") as kit:
        kit.write(wheel, member)
    with pytest.raises(ValueError, match="trusted SHA-256"):
        check.transfer(destination, candidate, second, trusted)
    with pytest.raises(ValueError, match="expected wheel"):
        check.transfer(destination, candidate, second, check._digest(second))
