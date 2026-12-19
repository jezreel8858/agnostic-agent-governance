"""Synthetic personal profiles and the actual onboarding journal, with no live IDE."""

import hashlib
import json
import sys
import tomllib

import pytest

from aag.adapters.hosts import TARGETS, onboarding, standalone
from aag.adapters.installation import installation_origin, manage
from aag.adapters.storage.onboarding import OnboardingFiles
from aag.contracts import distribution
from aag.domain.errors import GovernanceError
from aag.interfaces.cli import main
from aag.packs import load_manifest, projected_name, read_pack_file


def put(path, data=b"operator"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


@pytest.fixture
def paths(tmp_path):
    return tmp_path.resolve() / "AAG privé", tmp_path.resolve() / "operador"


def install(home, user, hosts):
    preview = standalone.plan(home, user, hosts)
    receipts = []
    run_id = standalone.apply(home, user, hosts, preview["digest"], receipts.append)
    assert receipts == ([run_id] if run_id else [])
    return run_id


def test_w21_to_w27_profiles_are_explicit_and_reversible_without_a_workspace(paths):
    home, user = paths
    assert standalone.detect(user) == []
    assert not home.exists() and not user.exists()
    manual = put(user / ".copilot/mcp-config.json", b'{"mcpServers":{"other":{}}}')
    extra = put(user / ".copilot/skills/mine/SKILL.md")
    config = put(user / ".codex/config.toml")
    put(user / "AppData/Roaming/JetBrains/private")
    assert set(standalone.detect(user)) == {"copilot-jetbrains", "copilot-cli", "codex"}
    assert standalone.plan(home, user, [])["files"] == []
    hosts = [target for target in TARGETS if target.startswith("copilot-")]
    preview = standalone.plan(home, user, hosts)
    assert not home.exists() and not (user / ".agents").exists()
    manifest = load_manifest()
    expected = {item["id"]: projected_name(item["id"], "user") for item in manifest["skills"]}
    assert preview["skills"] == expected
    assert len(preview["files"]) == 1 + sum(1 + len(item.get("references", [])) for item in manifest["skills"])
    run_id = install(home, user, hosts)
    assert run_id and install(home, user, hosts) is None
    assert not (user / ".agents").exists() and not (user / ".claude").exists()
    assert not list(home.rglob("*.sqlite3")) and not list(user.rglob(".aag"))
    for item in manifest["skills"]:
        skill = user / ".copilot/skills" / expected[item["id"]]
        body = (skill / "SKILL.md").read_text(encoding="utf-8")
        assert body.splitlines()[1] == "name: " + skill.name
        for reference in item.get("references", []):
            assert (skill / reference.split("/", 2)[2]).read_bytes() == read_pack_file(reference).encode()
    assert manual.read_bytes() == b'{"mcpServers":{"other":{}}}'
    assert config.read_bytes() == extra.read_bytes() == b"operator"
    restored, conflicts = standalone.rollback(home, run_id)
    assert restored and not conflicts
    assert standalone.rollback(home, run_id) == ([], [])
    assert list(user.rglob("SKILL.md")) == [extra]
    assert manual.exists() and config.read_bytes() == extra.read_bytes() == b"operator"


def test_conflicting_skill_is_preserved_as_a_unit_and_same_content_is_not_adopted(paths):
    home, user = paths
    root = user / ".agents/skills"
    personal = put(root / "initialize-aag/SKILL.md")
    original = put(root / "aag-code-review/SKILL.md", b"custom")
    identical = put(root / "aag-planning/references/plan-contract.md",
                    read_pack_file("skills/planning/references/plan-contract.md").encode())
    plan = standalone.plan(home, user, ["codex"])
    assert set(plan["conflicts"]) == {str(personal.parent), str(original.parent)}
    assert not [p for p in plan["changes"] if "initialize-aag" in p]
    run = install(home, user, ["codex"])
    assert not (personal.parent / "references").exists()
    owned = root / "aag-planning/SKILL.md"
    other = put(root / "copy.md", owned.read_bytes())
    other.replace(owned)
    _, conflicts = standalone.rollback(home, run)
    assert str(owned) in conflicts and owned.exists()
    assert identical.exists()
    assert original.read_bytes() == b"custom" and personal.read_bytes() == b"operator"


def test_completion_distinguishes_shared_skills_from_unverified_profiles(paths):
    from aag.adapters.standalone import completion

    home, user = paths
    put(user / ".copilot/skills/initialize-aag/SKILL.md")
    clients = ["copilot-jetbrains", "copilot-cli", "codex", "claude"]
    preview = standalone.plan(home, user, clients)
    assert preview["personal_status"] == dict.fromkeys(clients[:2], "conflict") | dict.fromkeys(
        clients[2:], "prepared")
    install(home, user, clients)
    message = completion("test", "install", preview)
    assert all(message.count(host) == 1 for host in clients)
    assert message.count("perfil não verificado") == len(clients)
    assert str(user) not in message


def test_upgrade_repair_and_reverse_order(paths, monkeypatch):
    home, user = paths
    hosts = ["claude"]
    original = install(home, user, hosts)
    skill = user / ".claude/skills/initialize-aag"
    reference = skill / "references/installation.md"
    before = reference.read_bytes()
    reference.unlink()
    repair = install(home, user, hosts)
    assert reference.read_bytes() == before
    monkeypatch.setattr(onboarding, "read_pack_file", lambda f: read_pack_file(f) + (
        "\nUpdated.\n" if f.endswith("/references/installation.md") else ""))
    preview = standalone.plan(home, user, hosts)
    assert preview["changes"] == [str(reference)]
    upgrade = install(home, user, hosts)
    assert reference.read_bytes() != before
    assert standalone.rollback(home, upgrade) == ([str(reference)], [])
    assert reference.read_bytes() == before
    assert standalone.rollback(home, repair) == ([str(reference)], [])
    assert not reference.exists()
    assert not standalone.rollback(home, original)[1]


def test_w34_interruption_registers_receipt_before_host_effects(paths, monkeypatch):
    home, user = paths
    hosts = ["claude"]
    ids = []
    write = OnboardingFiles.write

    def fail_after_one(files, change):
        assert ids == [files.record["run_id"]]
        write(files, change)
        raise OSError("interrupted")

    monkeypatch.setattr(OnboardingFiles, "write", fail_after_one)
    preview = standalone.plan(home, user, hosts)
    with pytest.raises(OSError):
        standalone.apply(home, user, hosts, preview["digest"], ids.append)
    assert len(list(user.rglob("SKILL.md"))) == 1
    assert standalone.rollback(home, ids[0])[1] == []
    assert not list(user.rglob("SKILL.md"))


def test_stale_host_preview_and_checkouts_cannot_receive_skills(paths):
    home, user = paths
    hosts = ["codex"]
    preview = standalone.plan(home, user, hosts)
    put(user / ".agents/skills/aag-implementation/SKILL.md")
    with pytest.raises(GovernanceError) as exc:
        standalone.apply(home, user, hosts, preview["digest"], lambda _: pytest.fail())
    assert exc.value.code == "onboarding_changed"
    (user / ".git").mkdir()
    with pytest.raises(GovernanceError):
        standalone.plan(home, user, hosts)
    with pytest.raises(GovernanceError):
        standalone.plan(home, user, ["other"])


def test_w26_w28_approved_launcher_reused_after_personal_bootstrap(paths, monkeypatch, capsys):
    home, user = paths
    for key in ("AAG_CONFIG_FILE", "AAG_RUNTIME_DIR"):
        monkeypatch.delenv(key, raising=False)
    entry = put(home / "bin/aag.exe", b"stable")
    entry.chmod(0o700)
    version = home / "versions" / ("a" * 32)
    private = put(version / "python/python.exe")
    package = put(version / "packages/aag/contracts/distribution.py")
    marker = {"schema": 1, "active": version.name, "launcher_sha256": hashlib.sha256(b"stable").hexdigest()}
    put(home / "state/standalone.json", json.dumps(marker).encode())
    assert not distribution.standalone_entry()
    monkeypatch.setattr(sys, "executable", str(private))
    monkeypatch.setattr(distribution, "__file__", str(package))
    assert main(["distribution"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["installation"]["manager"] == "standalone"
    assert info["executable"] == str(entry) and info["interpreter"] == str(private)
    workspace = home.parent / "projeto"
    workspace.mkdir()
    run = install(home, user, ["codex"])
    assert not list(workspace.iterdir())
    assert not (user / ".codex/config.toml").exists()
    flags = ["--host", "codex", "--home", str(home), "--user-home", str(user)]
    base = ["--workspace", str(workspace), "onboard"]
    assert main([*base, "plan", *flags]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert not plan["conflicts"] and plan["environment"]["executable"] == str(entry)
    assert not any(change["kind"] in ("skill", "reference") for change in plan["changes"])
    assert main([*base, "apply", *flags, "--authorize", "--admit", "--plan-digest", plan["plan_digest"]]) == 0
    onboard = json.loads(capsys.readouterr().out)
    assert onboard["status"] == "applied"
    server = tomllib.loads((user / ".codex/config.toml").read_text(encoding="utf8"))["mcp_servers"]["aag"]
    assert server["command"] == str(entry) and server["args"][0] == "--workspace"
    assert standalone.rollback(home, run)[1]  # An admitted profile still uses these files.
    assert main([*base, "rollback", *flags, "--authorize", "--run-id", onboard["run_id"]]) == 0
    assert not standalone.rollback(home, run)[1]
    entry.write_bytes(b"replaced")
    assert not distribution.standalone_entry()
    assert installation_origin(declared=None)["manager"] != "standalone"
    assert main([*base, "plan", *flags]) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "executable_mismatch"


@pytest.mark.parametrize("name", ["bin/aag.exe", "state/standalone.json", "state/installing.json"])
def test_kit_refuses_complete_or_partial_standalone_home(paths, name):
    home, _ = paths
    marker = put(home / name)
    for command in ("install", "upgrade", "rollback", "uninstall"):
        with pytest.raises(GovernanceError) as exc:
            manage(command=command, home=home)
        assert exc.value.code == "installation_conflict"
    assert marker.read_bytes() == b"operator" and not (home / "entry").exists()
