"""Run the skill's Windows examples with disposable homes and no real shell profiles."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from aag import packs
from aag.interfaces.cli import main


def test_recover_misplaced_home_via_action_help(tmp_path, capsys, monkeypatch):
    for key in ("AAG_CONFIG_FILE", "AAG_RUNTIME_DIR"):
        monkeypatch.delenv(key, raising=False)
    anchor = tmp_path / "API café"
    anchor.mkdir()
    home = str(tmp_path / "AAG ação")
    action = ["onboard", "inspect"]
    with pytest.raises(SystemExit) as misplaced:
        main(["--home", home, *action, "--help"])
    assert misplaced.value.code == 2
    capsys.readouterr()
    with pytest.raises(SystemExit) as help_result:
        main([*action, "--help"])
    assert help_result.value.code == 0 and "--home" in capsys.readouterr().out
    assert main(["--workspace", str(anchor), *action, "--home", home,
                 "--host", "copilot-jetbrains", "--user-home", str(tmp_path / "user")]) == 0
    assert json.loads(capsys.readouterr().out)["action"] == "inspect"
    assert list(tmp_path.iterdir()) == [anchor] and not list(anchor.iterdir())


def _examples(shell):
    guide = packs.read_pack_file("skills/initialize-aag/references/installation.md")
    lookup, command = re.findall(rf"~~~{shell}\n([^\n]+)\n~~~", guide)
    # Only literal CLI tokens and quoted, fixture-owned variables may reach a shell.
    key = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\AAGStandalone_is1"
    if shell == "cmd":
        assert lookup == f'"%REG_EXE%" query "{key}" /v InstallLocation'
    else:
        assert lookup == f"""MSYS2_ARG_CONV_EXCL='*' "$REG_EXE" query '{key}' /v InstallLocation"""
    keys = "ENTRY|ANCHOR|PROFILE|AAG_HOME|WINDOW|MCP_FILE|SCOPE"
    variable = rf'"%(?:{keys})%"' if shell == "cmd" else rf'"\$(?:{keys})"'
    assert re.fullmatch(rf'{variable}(?: (?:{variable}|[a-z-]+))+', command)
    assert command.split()[1] == "--workspace"
    assert " onboard inspect --host " in command and "--authorize" not in command
    return lookup, command, key


def _invocation(shell, line):
    system = Path(os.environ["SystemRoot"]) / "System32"
    if shell == "cmd":
        return f'"{system / "cmd.exe"}" /d /s /v:off /c "{line}"'
    git = shutil.which("git")
    bash = Path(git).parent.parent / "bin/bash.exe" if git else None
    if not bash or not bash.is_file():
        pytest.skip("Git Bash unavailable")
    return [bash, "--noprofile", "--norc", "-c", line]


@pytest.mark.skipif(os.name != "nt", reason="Windows terminal profiles")
@pytest.mark.parametrize("shell", ["cmd", "bash"])
@pytest.mark.parametrize("scope", ["user", "project"])
@pytest.mark.parametrize("on_path", [False, True])
def test_read_only_preview_without_powershell(tmp_path, shell, scope, on_path):
    root = tmp_path.resolve()
    anchor, user, home = root / "API café", root / "perfil", root / "custom Ação"
    tools = root / "uv" / "bin"
    tools.mkdir(parents=True)
    user.mkdir()
    anchor.mkdir()
    for name in ("powershell.exe", "pwsh.exe", *(["aag.exe"] if on_path else [])):
        (tools / name).write_bytes(b"discoverable but forbidden")

    # Include failed launches and probes routed through cmd, without retaining arguments.
    (root / "preview.py").write_text(
        """import sys
from pathlib import Path
def audit(event, args):
    if event in {"subprocess.Popen", "os.system", "os.spawn", "os.startfile"}:
        command = str(args[:2]).casefold()
        if any(name in command for name in ("powershell", "pwsh", "aag.exe")):
            Path("attempt").touch()
            raise RuntimeError("Forbidden launcher")
sys.addaudithook(audit)
from aag.interfaces.cli import main
raise SystemExit(main())
""", encoding="utf-8")
    # Substitute the registry reader. Never invoke reg.exe or read real keys.
    lookup, command, key = _examples(shell)
    (root / "registration.py").write_text(
        f"import sys\nassert sys.argv[1:] == {['query', key, '/v', 'InstallLocation']!r}\n"
        f"print('InstallLocation    REG_SZ    ' + {home.as_posix()!r})\n", encoding="utf-8")
    env = {key: os.environ[key] for key in ("SystemRoot", "COMSPEC", "PATHEXT")}
    env.update({
        "PATH": str(tools), "PYTHONPATH": str(Path(packs.__file__).resolve().parents[2]),
        "PYTHONNOUSERSITE": "1", "HOME": str(user), "USERPROFILE": str(user),
        "TEMP": str(root), "TMP": str(root), "ENTRY": Path(sys.executable).as_posix(),
        "REG_EXE": Path(sys.executable).as_posix(), "PYTHONIOENCODING": "utf-8",
        "ANCHOR": anchor.as_posix(), "SCOPE": scope,
        "WINDOW": "local", "PROFILE": "test", "MCP_FILE": (user / "mcp.json").as_posix(),
    })
    def run(line):
        return subprocess.run(_invocation(shell, line), cwd=root, env=env,
                              capture_output=True, encoding="utf-8", timeout=60)

    registration = run(lookup.replace(" query ", " -B registration.py query "))
    assert registration.returncode == 0, registration.stderr
    env["AAG_HOME"] = registration.stdout.split(maxsplit=2)[2].strip()
    assert Path(env["AAG_HOME"]) == home
    result = run(command.replace(" --workspace ", " -B preview.py --workspace "))
    assert not (root / "attempt").exists()
    assert result.returncode == 0, result.stderr or result.stdout[-500:]
    preview = json.loads(result.stdout)
    assert preview["action"] == "inspect" and Path(preview["anchor"]) == anchor
    assert preview["profile"] == "test" and preview["window"] == "local"
    assert preview["scope"] == scope
    observed = preview["environment"]
    assert {"powershell", "pwsh"} <= set(observed["tools"])
    assert observed["path_status"] == ("mismatch" if on_path else "missing")
    assert not home.exists() and not list(anchor.iterdir()) and not list(user.iterdir())
