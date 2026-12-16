"""The bootstrap must not need the installed AAG, pip's internals or package imports."""

import hashlib
import json
import stat
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import pytest

from scripts import install

TARGET = {"platform": "windows", "architecture": "x64", "python": "3.12", "abi": "cp312"}


def wheel(folder, name, requirement="", build=None):
    dist = name.replace("-", "_")
    path = folder / f"{dist}-1.0.0-py3-none-any.whl"
    with ZipFile(path, "w") as archive:
        archive.writestr(f"{dist}-1.0.0.dist-info/METADATA",
                         f"Name: {name}\nVersion: 1.0.0\n{requirement}\n")
        if name == install.NAME:
            archive.writestr("aag/__init__.py", "raise RuntimeError('imported the wheel')")
        if build:
            archive.writestr("aag/contracts/build.json", json.dumps(build))
    return path


@pytest.fixture
def payload(tmp_path, monkeypatch):
    monkeypatch.setattr(install, "target", lambda: TARGET)
    root = tmp_path.resolve() / "pacote íntegro"
    wheels = root / "wheels"
    wheels.mkdir(parents=True)
    for name in install.SCRIPTS:
        (root / name).write_text(name)
    wheel(wheels, install.NAME, "Requires-Dist: first")
    wheel(wheels, "first", "Requires-Dist: transitive")
    wheel(wheels, "transitive")
    write_documents(root)
    return root


def write_documents(root, profile="minimal"):
    for name, data in install.documents(root, profile)[1].items():
        (root / name).write_bytes(data)


def packed(root, extra=None):
    path = root.parent / "kit.zip"
    with ZipFile(path, "w") as output:
        for file in root.rglob("*"):
            if file.is_file():
                output.write(file, file.relative_to(root).as_posix())
        if extra:
            output.writestr(extra, b"other bytes")
    return path


@pytest.mark.parametrize("profile", ["minimal", "mcp"])
def test_private_snapshot_pins_all_wheels_and_survives_replacement(payload, tmp_path, profile):
    if profile == "mcp":
        wheel(payload / "wheels", "mcp")
        write_documents(payload, profile)
    manifest = json.loads((payload / "manifest.json").read_bytes())
    assert manifest["distribution"]["commit"] is None
    source = payload if profile == "minimal" else packed(payload)
    package, mcp = install.snapshot(source, tmp_path)
    assert mcp == (profile == "mcp")
    (payload / "wheels" / package.name).write_bytes(b"replacement")
    assert package.read_bytes() != b"replacement"
    lines = (tmp_path / "requirements.lock").read_text().splitlines()
    assert len(lines) == (4 if mcp else 3)
    for item in (tmp_path / "wheels").iterdir():
        name = item.name.split("-")[0].replace("_", "-")
        suffix = "[mcp]" if mcp and name == install.NAME else ""
        digest = hashlib.sha256(item.read_bytes()).hexdigest()
        assert f"{name}{suffix}==1.0.0 --hash=sha256:{digest}" in lines


@pytest.mark.parametrize(("key", "value"), [
    ("platform", "linux"), ("architecture", "arm64"), ("python", "3.14"),
    ("abi", "cp313t"), ("profile", "mcp"), ("schema", True),
    ("unknown", "field"), ("distribution", {"commit": "injected"}),
])
def test_foreign_or_incompatible_manifest_fails(payload, tmp_path, key, value):
    path = payload / "manifest.json"
    contents = json.loads(path.read_bytes())
    contents[key] = value
    path.write_bytes((json.dumps(contents, sort_keys=True) + "\n").encode())
    with pytest.raises(ValueError):
        install.snapshot(packed(payload), tmp_path)


@pytest.mark.parametrize("mutation", [
    "malformed", "excess", "duplicate-key", "missing", "tampered", "sums", "remote", "extra",
])
def test_invalid_kit_is_rejected_before_import(payload, tmp_path, mutation):
    path = payload / "manifest.json"
    if mutation == "malformed":
        path.write_bytes(b"{")
    elif mutation == "excess":
        path.write_bytes(b" " * (257 << 10))
    elif mutation == "duplicate-key":
        path.write_bytes(b'{"schema":1,' + path.read_bytes()[1:])
    elif mutation == "missing":
        next((payload / "wheels").glob("transitive*")).unlink()
    elif mutation == "tampered":
        next((payload / "wheels").glob("agnostic*")).write_bytes(b"corrupt")
    elif mutation == "sums":
        (payload / "SHA256SUMS").write_bytes(b"forged")
    elif mutation == "remote":
        (payload / "requirements.lock").write_bytes(b"--find-links https://example.invalid/")
    else:
        (payload / "wheels" / "catalog.html").write_bytes(b"forbidden")
    with pytest.raises(ValueError):
        install.snapshot(payload, tmp_path)


@pytest.mark.parametrize("member", [
    "../outside", "/absolute", "D:/drive", "wheels/../x.whl", "wheels/nested/x.whl",
    "wheels/first:stream.whl", "wheels/FIRST-1.0.0-py3-none-any.whl", "wheels/disguised.tar.gz",
    "wheels/CON.whl",
])
def test_zip_extraction_rejects_foreign_and_colliding_paths(payload, tmp_path, member):
    with pytest.raises(ValueError):
        install.snapshot(packed(payload, member), tmp_path)
    assert not (tmp_path.parent / "outside").exists()


def test_duplicate_and_redirected_zip_members_fail(payload, tmp_path):
    with pytest.warns(UserWarning, match="Duplicate"):
        bundle = packed(payload, "manifest.json")
    with pytest.raises(ValueError):
        install.snapshot(bundle, tmp_path)
    link = ZipInfo("wheels/link.whl")
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    destination = tmp_path / "another"
    destination.mkdir()
    with pytest.raises(ValueError):
        install.snapshot(packed(payload, link), destination)


def test_extracted_file_with_an_external_hardlink_is_not_accepted(payload, tmp_path):
    (tmp_path / "alias").hardlink_to(payload / "install.py")
    with pytest.raises(ValueError, match="Non-regular"):
        install.snapshot(payload, tmp_path)


def test_direct_requirement_refused_even_on_transitive_wheel(payload):
    wheel(payload / "wheels", "first", "Requires-Dist: dep @ https://example.invalid/x.whl")
    with pytest.raises(ValueError, match="direct dependency"):
        write_documents(payload)


def test_release_identity_is_bound_to_wheel_and_metadata(payload):
    data = dict(schema=1, name=install.NAME, version="1.0.0", tag="v1.0.0",
                kind="release", commit="a" * 40)
    wheel(payload / "wheels", install.NAME, build=data)
    write_documents(payload)
    assert json.loads((payload / "manifest.json").read_bytes())["distribution"] == data
    wheel(payload / "wheels", install.NAME, build=dict(data, tag="v1.0.1"))
    with pytest.raises(ValueError):
        write_documents(payload)


@pytest.mark.parametrize("upgrade", [True, False])
def test_invalid_bootstrap_preserves_active_selection_and_never_falls_back(payload, tmp_path, upgrade):
    script = payload / "install.py"
    bootstrap = Path(install.__file__).read_bytes().replace(b"PACKAGED = False", b"PACKAGED = True")
    script.write_bytes(bootstrap)
    home = tmp_path / "operator"
    command = [sys.executable, "-I", "-B", script, "--home", home]
    if upgrade:
        active = home / "entry" / "Lib" / "site-packages" / "aag.pth"
        active.parent.mkdir(parents=True)
        active.write_bytes(b"original")
        write_documents(payload)
        next((payload / "wheels").glob("agnostic*")).write_bytes(b"corrupt")
        command.append("--upgrade")
    else:
        (payload / "manifest.json").unlink()
    result = subprocess.run(command, cwd=tmp_path, capture_output=True)
    assert result.returncode == 2
    assert json.loads(result.stderr)["error"]["code"] == "invalid_kit"
    if upgrade:
        assert active.read_bytes() == b"original"
        assert not (home / "installation.lock").exists()
    else:
        assert not home.exists()
