"""Offline source adapters. Neither repository data nor its links choose any request."""

import hashlib
import io
import json
import os

import pytest

from aag.adapters.skills import filesystem, github
from aag.adapters.skills.filesystem import FilesystemSource
from aag.adapters.skills.github import GitHubSource
from aag.domain.errors import GovernanceError
from aag.domain.skill_paths import MAX_ENTRIES, MAX_RESOURCE_BYTES, MAX_SNAPSHOT_BYTES
from aag.domain.skills import inventory, resource_digest

_COMMIT = "a" * 40
_SOURCE = GitHubSource("sample/repository", _COMMIT, "one")
_PREFIX = "/repos/sample/repository/git/"


def _oid(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()


def _blob(path, data):
    return {"path": path, "type": "blob", "mode": "100644", "sha": _oid(data), "size": len(data)}


def _tree(oid, *entries):
    return {"sha": oid, "tree": list(entries), "truncated": False}


@pytest.fixture
def remote(monkeypatch):
    root, skill = "b" * 40, "c" * 40
    desc, license_text = b"Skill", b"Test license"
    requests = []
    objects = {
        f"commits/{_COMMIT}": {"sha": _COMMIT, "tree": {"sha": root}},
        f"trees/{root}": _tree(root, _blob("LICENSE", license_text),
                               {"path": "one", "mode": "040000", "type": "tree", "sha": skill}),
        f"trees/{skill}": _tree(skill, _blob("SKILL.md", desc), _blob("setup.sh", b"never read")),
        f"blobs/{_oid(desc)}": desc,
        f"blobs/{_oid(license_text)}": license_text,
    }

    class Transport:
        def __init__(self, host, timeout):
            assert host == "api.github.com" and 0 < timeout <= 10

        def request(self, method, path, headers):
            assert method == "GET" and path.startswith(_PREFIX)
            assert set(headers) == {"Accept", "User-Agent"}
            self.key = path[len(_PREFIX):]
            requests.append(self.key)

        def getresponse(self):
            value = objects[self.key]
            response = io.BytesIO(value if isinstance(value, bytes) else json.dumps(value).encode())
            response.status = objects.get("status", 200)
            response.length = objects.get("length")
            response.headers = {"Location": "https://elsewhere.invalid"}
            return response

        def close(self):
            pass

    monkeypatch.setattr(github, "HTTPSConnection", Transport)
    return objects, requests, objects[f"trees/{skill}"]


def test_pinned_commit_and_selected_tree_only(remote):
    objects, requests, selected = remote
    selected["tree"][0]["url"] = "https://elsewhere.invalid"
    selected["tree"].append({"path": "refs", "mode": "040000", "type": "tree", "sha": "d" * 40})
    objects["trees/" + "d" * 40] = _tree("d" * 40, _blob("example.md", b"Doc"))
    objects["blobs/" + _oid(b"Doc")] = b"Doc"
    resolved = _SOURCE.resolve()
    items = _SOURCE.fetch(resolved)
    manifest, files = inventory(items)
    assert files == {"LICENSE": b"Test license", "SKILL.md": b"Skill", "refs/example.md": b"Doc"}
    assert manifest[1]["oid"] == _oid(b"Skill")
    assert manifest[-1]["path"] == "setup.sh" and manifest[-1]["kind"] == "excluded"
    assert len(requests) == len(objects)
    assert resource_digest(manifest) == resource_digest(inventory(_SOURCE.fetch(resolved))[0])
    with pytest.raises(GovernanceError):
        _SOURCE.fetch({**resolved, "path": "other"})


@pytest.mark.parametrize(("repo", "ref", "path"), [
    ("https://elsewhere.invalid", _COMMIT, "one"), ("user/..", _COMMIT, "one"),
    ("owner/name", "main", "one"), ("owner/name", _COMMIT[:8], "one"),
    ("owner/name", _COMMIT, "/one"), ("owner/name", _COMMIT, "../one"),
    ("owner/name", _COMMIT, "C:\\folder"), ("owner/name", _COMMIT, "one/NUL.txt"),
])
def test_invalid_selections_never_contact_the_network(remote, repo, ref, path):
    with pytest.raises(GovernanceError):
        GitHubSource(repo, ref, path).resolve()
    assert not remote[1]


@pytest.mark.parametrize("case", [
    "commit", "truncated", "tree", "blob", "submodule", "link", "collision", "unicode", "escape",
])
def test_remote_object_mismatch_and_nonregular_or_ambiguous_entries(remote, case):
    objects, _, selected = remote
    entry = selected["tree"][0]
    if case == "commit":
        objects[f"commits/{_COMMIT}"]["sha"] = "d" * 40
    elif case == "tree":
        selected["sha"] = "d" * 40
    elif case == "truncated":
        selected["truncated"] = True
    elif case == "blob":
        objects["blobs/" + _oid(b"Skill")] = b"Other"
    elif case == "submodule":
        entry.update(mode="160000", type="commit")
    elif case == "link":
        entry["mode"] = "120000"
    else:
        name = {"collision": "skill.md", "unicode": "ＳKILL.md", "escape": "../SKILL.md"}[case]
        selected["tree"].append({**entry, "path": name})
    with pytest.raises(GovernanceError):
        _SOURCE.fetch(_SOURCE.resolve())


@pytest.mark.parametrize("limit", [
    "MAX_RESPONSE_BYTES", "MAX_NETWORK_BYTES", "MAX_CALLS", "MAX_SECONDS", "redirect",
])
def test_remote_budget_and_redirect_refusal(remote, monkeypatch, limit):
    objects, requests, _ = remote
    if limit == "redirect":
        objects["status"] = 302
    else:
        monkeypatch.setattr(github, limit, 0 if limit == "MAX_SECONDS" else 1)
    with pytest.raises(GovernanceError) as exc:
        _SOURCE.fetch(_SOURCE.resolve())
    assert exc.value.code == ("skill_fetch_failed" if limit == "redirect" else "skill_network_limit")
    assert len(requests) <= 1


@pytest.mark.parametrize("case", ["ancestor", "collision", "redirected_parent", "cumulative",
                                  "incomplete", "oversize", "recursive"])
def test_remote_preflight_budgets_and_intermediate_trees(remote, monkeypatch, case):
    objects, requests, selected = remote
    root = objects["trees/" + "b" * 40]
    if case == "ancestor":
        monkeypatch.setattr(github, "MAX_TREE_ENTRIES", 1)
    elif case == "collision":
        selected["tree"].append(_blob("license", b"other"))
    elif case == "redirected_parent":
        root["tree"][1].update(mode="120000", type="blob")
    elif case == "cumulative":
        first = objects[f"commits/{_COMMIT}"]
        monkeypatch.setattr(github, "MAX_NETWORK_BYTES", len(json.dumps(first)) + 1)
    elif case == "incomplete":
        objects["length"] = 1
    elif case == "oversize":
        objects["length"] = github.MAX_RESPONSE_BYTES + 1
    else:
        selected["tree"].append(root["tree"][1])
    with pytest.raises(GovernanceError):
        _SOURCE.fetch(_SOURCE.resolve())
    assert len(requests) < github.MAX_CALLS
    if case in {"ancestor", "redirected_parent", "cumulative"}:
        assert len(requests) == 2


def test_local_snapshot_is_offline_bounded_and_never_opens_scripts(tmp_path, monkeypatch):
    (tmp_path / "SKILL.md").write_bytes(b"one")
    (tmp_path / "refs").mkdir()
    (tmp_path / "refs/example.md").write_bytes(b"two")
    (tmp_path / "setup.sh").write_bytes(b"never read")
    (tmp_path / "AGENTS.md").write_bytes(b"never read")
    opened = []
    original = filesystem.read_bounded

    def watch(path):
        opened.append(path.name)
        return original(path)

    monkeypatch.setattr(filesystem, "read_bounded", watch)
    monkeypatch.setattr(github, "HTTPSConnection", lambda *a, **kw: pytest.fail("network"))
    source = FilesystemSource(tmp_path)
    selected = source.resolve()
    assert selected["revision"] == "local"
    first, files = inventory(source.fetch(selected))
    assert sorted(opened) == ["SKILL.md", "example.md"]
    assert files == {"SKILL.md": b"one", "refs/example.md": b"two"}
    assert [row["path"] for row in first if row["kind"] == "excluded"] == ["AGENTS.md", "setup.sh"]
    assert resource_digest(first) == resource_digest(inventory(source.fetch(selected))[0])
    (tmp_path / "SKILL.md").write_bytes(b"new")
    assert resource_digest(first) != resource_digest(inventory(source.fetch(selected))[0])


@pytest.mark.parametrize("kind", ["hardlink", "linked_directory", "fifo"])
def test_local_rejects_links_and_special_files(tmp_path, kind):
    root = tmp_path / "skill"
    root.mkdir()
    if kind == "hardlink":
        other = tmp_path / "private"
        other.write_bytes(b"do not read")
        (root / "SKILL.md").hardlink_to(other)
    elif kind == "linked_directory":
        target = tmp_path / "target"
        target.mkdir()
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(target), str(root / "refs"))
        else:
            (root / "refs").symlink_to(target, target_is_directory=True)
        with pytest.raises(GovernanceError):
            FilesystemSource(root / "refs").resolve()
        (target / "nested").mkdir()
        with pytest.raises(GovernanceError):
            FilesystemSource(root / "refs/nested").resolve()
    elif os.name != "nt":
        os.mkfifo(root / "SKILL.md")
    else:
        pytest.skip("POSIX FIFO")
    source = FilesystemSource(root)
    with pytest.raises(GovernanceError):
        source.fetch(source.resolve())


@pytest.mark.parametrize("limit", ["depth", "count", "volume", "size"])
def test_local_limits_apply_to_intermediate_directories_and_excluded_files(tmp_path, limit):
    if limit == "depth":
        (tmp_path / "a/b/c/d/e/f/g").mkdir(parents=True)
    elif limit == "count":
        for index in range(MAX_ENTRIES + 1):
            (tmp_path / str(index)).mkdir()
    elif limit == "volume":
        (tmp_path / "data.bin").write_bytes(b"\0" * (MAX_SNAPSHOT_BYTES + 1))
    else:
        (tmp_path / "SKILL.md").write_bytes(b"a" * (MAX_RESOURCE_BYTES + 1))
    source = FilesystemSource(tmp_path)
    with pytest.raises(GovernanceError):
        source.fetch(source.resolve())
