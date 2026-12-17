"""Offline checks of the Windows payload contract, also exercised on Unix builders."""

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

import pytest


@pytest.fixture
def runtime(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from scripts import windows_runtime

    return windows_runtime


def test_runtime_lock_is_explicit_and_mcp_complete(runtime):
    dependencies = json.loads(runtime.LOCK.read_bytes())
    names = {item["name"] for item in dependencies}
    assert len(names) == len(dependencies)
    assert {"mcp", "pywin32", "pydantic-core", "pyyaml", "jsonschema", "rpds-py"} <= names
    assert not names.intersection({"pip", "uv", "pipx", "pytest", "setuptools"})
    for item in [*dependencies, runtime.PACKAGING, runtime.INTERPRETER]:
        assert re.fullmatch("[0-9a-f]{64}", item["sha256"])
        url = urlsplit(item["url"])
        assert url.scheme == "https" and not url.query
        assert item["version"] in Path(url.path).name
        if item is runtime.INTERPRETER:
            assert url.hostname == "www.python.org" and url.path.endswith("-embed-amd64.zip")
        else:
            assert url.hostname == "files.pythonhosted.org"
            assert url.path.endswith(("-none-any.whl", "-win_amd64.whl"))
        if item is not runtime.PACKAGING:
            assert item["license"]


def test_isolation_uses_explicit_relative_paths(runtime):
    paths = runtime.SEARCH.splitlines()
    assert paths == ["python314.zip", ".", "../packages", "../packages/win32", "../packages/win32/lib"]


def test_notices_require_packaged_license_for_each_dependency(runtime, tmp_path):
    dependency = {"name": "sample-source", "version": "1.0", "license": "BSD-3-Clause"}
    with pytest.raises(ValueError, match="Missing redistribution notices"):
        runtime._notices(tmp_path, [dependency])
    source = tmp_path / "packages/sample_source-1.0.dist-info/licenses/LICENSE"
    source.parent.mkdir(parents=True)
    source.write_text("test", encoding="ascii")
    runtime._notices(tmp_path, [dependency])
    text = (tmp_path / "AVISOS.txt").read_text(encoding="utf-8")
    assert "python/LICENSE.txt" in text and runtime.INTERPRETER["sbom"]["url"] in text
    assert "sample-source 1.0 (BSD-3-Clause): sample_source-1.0.dist-info/licenses/LICENSE" in text
    assert str(tmp_path) not in text


def test_cached_file_must_match_hash_without_network(runtime, monkeypatch, tmp_path):
    monkeypatch.setattr(runtime, "urlopen", lambda *a, **kw: pytest.fail("unexpected download"))
    archive = tmp_path / "checked.whl"
    archive.write_bytes(b"verified")
    item = {"url": "https://files.pythonhosted.org/checked.whl",
            "sha256": hashlib.sha256(b"verified").hexdigest()}
    assert runtime._acquire(item, tmp_path) == archive
    archive.write_bytes(b"modified")
    with pytest.raises(ValueError, match="SHA-256"):
        runtime._acquire(item, tmp_path)
    with pytest.raises(ValueError, match="origin"):
        runtime._acquire(dict(item, url="https://example.org/checked.whl"), tmp_path)


@pytest.mark.parametrize("name", ["../outside", "other.pth", "foo.data/scripts/python",
                                  "a.dist-info/direct_url.json", "c:foo", "sitecustomize.py"])
def test_refuse_unexpected_layout(runtime, tmp_path, name):
    path = tmp_path / "data.whl"
    with ZipFile(path, "w") as z:
        z.writestr(name, "invalid")
    with pytest.raises(ValueError):
        runtime._unpack(path, tmp_path / "packages", "other")
    assert not (tmp_path / "outside").exists()


def test_pywin32_is_data_only_no_automatic_startup(runtime, tmp_path):
    path = tmp_path / "pywin32.whl"
    with ZipFile(path, "w") as z:
        for file in ("pywin32.pth", "pywin32.data/scripts/post.py", "win32/service.exe",
                     "win32/win32api.pyd", "pywin32.dist-info/licenses/LICENSE"):
            z.writestr(file, "payload")
    packages = tmp_path / "packages"
    runtime._unpack(path, packages, "pywin32")
    assert {p.relative_to(packages).as_posix() for p in packages.rglob("*") if p.is_file()} == {
        "win32/win32api.pyd", "pywin32.dist-info/licenses/LICENSE"
    }
    with pytest.raises(FileExistsError):
        runtime._unpack(path, packages, "pywin32")


@pytest.mark.parametrize("missing", ["SKILL.md", "references/installation.md"])
def test_windows_builder_rejects_incomplete_bootstrap_before_acquiring_tools(runtime, tmp_path, missing):
    from types import SimpleNamespace

    from scripts import build_windows_installer as installer

    wheel = tmp_path / "candidate.whl"
    root = "aag/packs/software-engineering/skills/initialize-aag/"
    with ZipFile(wheel, "w") as archive:
        for name in ("SKILL.md", "references/installation.md"):
            raw = (Path(__file__).parents[2] / "src" / root / name).read_bytes()
            archive.writestr(root + name, raw.replace(b"standalone", b"") if name == missing else raw)
    args = SimpleNamespace(wheel=wheel, wheel_sha=installer.digest(wheel), commit="c" * 40)
    with pytest.raises(ValueError, match="standalone"):
        installer.build(args, tmp_path)


def test_installer_awaits_its_own_temporary_runtime(runtime, tmp_path, monkeypatch):
    from unittest.mock import Mock

    from scripts import windows_installer_check as proof

    staging = tmp_path / "is-ABC.tmp/aag"
    staging.mkdir(parents=True)
    other = tmp_path / "is-XYZ-uninstall.tmp"
    other.mkdir()
    temporary = Mock()
    temporary.name = str(tmp_path)
    with pytest.raises(TimeoutError):
        proof.cleanup(temporary, timeout=0)
    temporary.cleanup.assert_not_called()
    busy = PermissionError("Inno still owns _unins-done.tmp")
    busy.winerror = 32
    temporary.cleanup.side_effect = [busy, None]
    monkeypatch.setattr(proof.time, "sleep", lambda _: staging.rmdir() if staging.exists() else None)
    proof.cleanup(temporary)
    assert temporary.cleanup.call_count == 2
    assert other.is_dir()
    temporary.cleanup.side_effect = ValueError("unrelated failure")
    with pytest.raises(ValueError):
        proof.cleanup(temporary)


def test_installer_retains_failed_check_when_recovery_also_fails(runtime, tmp_path):
    from scripts import windows_installer_check as proof

    def unregister(base):
        raise proof.subprocess.CalledProcessError(1, ["unins000.exe"])

    def cleanup(base):
        raise TimeoutError

    with pytest.raises(AssertionError, match="skill") as raised:
        with proof.recover(cleanup, tmp_path), proof.recover(unregister, tmp_path):
            raise AssertionError("skill")
    first, second = raised.value.__notes__
    assert "unregister" in first and "exit 1" in first
    assert "cleanup" in second and "TimeoutError" in second
    with pytest.raises(proof.subprocess.CalledProcessError):
        with proof.recover(unregister, tmp_path):
            pass
