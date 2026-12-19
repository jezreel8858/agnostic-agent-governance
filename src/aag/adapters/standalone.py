"""Private bootstrap called by Setup, never exposed as an MCP operation."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from aag.adapters import standalone_files as disk
from aag.adapters.hosts import standalone as hosts
from aag.adapters.installation import STATE_CONTRACT, manage
from aag.adapters.standalone_files import digest, ensure, inspect_home, verify, version_root, write
from aag.adapters.storage.locking import WorkspaceLock
from aag.adapters.storage.onboarding import checked, read_file
from aag.adapters.storage.paths import directory_id, resolve_paths
from aag.adapters.storage.schema import inspect_state
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest


def existing(user):
    """Hints only. Do not run programs discovered on PATH or enumerate user workspaces."""
    hints = {"uv": [user / ".local/share/uv/tools/agnostic-agent-governance",
                    user / "AppData/Roaming/uv/tools/agnostic-agent-governance"],
             "pipx": [user / ".local/share/pipx/venvs/agnostic-agent-governance",
                      user / "pipx/venvs/agnostic-agent-governance"],
             "standalone": [user / "AppData/Local/Programs/AAG/state/standalone.json"]}
    for variable, manager in (("UV_TOOL_DIR", "uv"), ("PIPX_HOME", "pipx"),
                              ("VIRTUAL_ENV", "venv")):
        if os.getenv(variable):
            suffix = {"uv": "agnostic-agent-governance", "pipx": "venvs/agnostic-agent-governance",
                      "venv": "Scripts/aag.exe"}[manager]
            hints.setdefault(manager, []).append(Path(os.environ[variable]) / suffix)
    for directory in os.get_exec_path():
        path = Path(directory)
        if path.is_absolute() and not path.drive.startswith("\\\\") and (path / "aag.exe").is_file():
            manager = ("kit" if path.parent.name == "entry" else
                       "venv" if (path.parent / "pyvenv.cfg").exists() else
                       "standalone" if (path.parent / "state/standalone.json").exists() else "PATH")
            hints.setdefault(manager, []).append(path / "aag.exe")
    return [f"{k}: {p}" for k, paths in hints.items() for p in paths
            if p.is_absolute() and not p.drive.startswith("\\\\") and p.exists()]


def _preflight(home):
    config = home / "config/config.toml"
    if config.exists():
        ensure(resolve_paths(None, config, {}).state == home / "runtime/state",
               "Revise runtime_dir. A instalação privada usa o próprio runtime.")
    inspect_state(home / "runtime/state")


def _diagnose(candidate, version, *, full):
    env = {k: v for k, v in os.environ.items() if not k.startswith("AAG_")}
    for args in [["--version"], *([["self-test", "--offline"]] if full else [])]:
        result = subprocess.run([candidate / "python/python.exe", "-I", "-B", "-X", "utf8",
                                 "-m", "aag", *args], cwd=candidate, capture_output=True,
                                timeout=180, env=env)
        ensure(result.returncode == 0, "Validação offline falhou. Verifique TEMP, permissões e MCP.")
        report = json.loads(result.stdout)
        if args[0] == "--version":
            ensure(report["version"] == version)
        else:
            ensure(report["status"] == "passed" and any(item["code"] == "mcp_stdio"
                   and item["status"] == "passed" for item in report["items"]))


def _chosen(home, current, key):
    record = current["versions"][key]
    root = version_root(home, key, record)
    data = verify(root, record["manifest"])
    ensure(data["state_contract"] == STATE_CONTRACT,
           "Contrato de estado incompatível. Preserve os dados e restaure uma versão compatível.")
    return root, data


def plan(home, payload, expected, selected, mode, source):
    ensure(mode in ("install", "repair", "rollback"))
    metadata = verify(payload, expected)
    ensure(metadata["state_contract"] == STATE_CONTRACT)
    current, pending = inspect_home(home, sum(p.stat().st_size for p in payload.rglob("*") if p.is_file()))
    if pending and pending.get("rollback") and current and current["transaction"] == pending["rollback"]:
        ensure(mode in ("rollback", "repair"),
               "Reversão incompleta. Selecione Reverter ou Reparar para concluir.")
        mode = "rollback"
    elif pending:
        return {"mode": "recover", "pending": pending, "current": current}
    removal = disk.removal_state(home, current)
    ensure(not removal or mode == "repair",
           "Desinstalação interrompida. Repita a remoção ou escolha Reparar com o instalador confiável.")
    _preflight(home)
    ensure(not current or (home / "config/config.toml").exists(),
           "Recupere o config.toml antes de trocar de versão.")
    ensure(not current or source is None, "Migração somente para uma nova instalação.")
    transfer = disk.migration(source, home)
    if mode == "rollback":
        ensure(current and current["previous"], "Nenhuma versão anterior disponível.")
        _, metadata = _chosen(home, current, current["previous"])
        selected = []
    elif current and mode == "install":
        active = current["active"]
        if current["versions"][active]["manifest"] == expected:
            try:
                _chosen(home, current, active)
                mode = "reuse"
            except (OSError, ValueError, GovernanceError):
                mode = "repair"
        else:
            mode = "update"
    launcher = home / "bin/aag.exe"
    if launcher.exists():
        ensure(current and (digest(launcher) == current["launcher_sha256"]
                            or pending and digest(launcher) == pending["launcher_sha256"]),
               "Launcher alterado. Preserve o arquivo separadamente antes de reparar.")
    resources = current["versions"][current["active"]].get("resources", {}) if current and not removal else {}
    report = hosts.plan(home, Path.home(), selected, resources)
    if current and mode in {"update", "repair"} and not removal:
        omitted = set(current["versions"][current["active"]].get("hosts", [])) - set(selected)
        if omitted:
            pending_hosts = hosts.plan(home, Path.home(), sorted(omitted), resources)
            ensure(not pending_hosts["changes"] and not pending_hosts["conflicts"],
                   "Selecione também os hosts já gerenciados para atualizar as skills ou resolva os conflitos.")
        ensure(not any(Path(name).is_relative_to(Path(folder))
                       for folder in report["conflicts"] for name in resources),
               "Preserve as edições e reconcilie as skills gerenciadas antes de atualizar.")
    if mode == "rollback":
        tail = current["versions"][current["active"]]["start"]
        report["changes"] = hosts.revert_version(
            home, current["runs"][tail:], current["versions"][current["previous"]].get("resources", {}),
            preview=True)
    return {"mode": mode, "current": current, "metadata": metadata, "host": report, "removal": removal,
            "resume": pending, "resources": resources,
            "transfer": transfer, "config": hashlib.sha256(read_file(home / "config/config.toml") or b"").hexdigest()}


def _undo(home, runs):
    kept = []
    for run in reversed(runs):
        _, conflicts = hosts.rollback(home, run)
        kept.extend(conflicts)
    return kept


def _recover(home, current, pending):
    state = home / "state"
    if current and current["transaction"] == pending["transaction"] and pending.get("repair_removal"):
        (state / "removing.json").unlink(missing_ok=True)
    if not current or current["transaction"] != pending["transaction"]:
        if pending.get("run"):
            _, conflicts = hosts.rollback(home, pending["run"], reconcile=True)
            ensure(not conflicts, "Revise as skills preservadas antes de recuperar.")
        launcher = home / "bin/aag.exe"
        if launcher.exists() and digest(launcher) == pending["launcher_sha256"]:
            if current and not pending.get("repair_removal"):
                old = current["versions"][current["active"]]
                original = version_root(home, current["active"], old) / "aag.exe"
                if current["launcher_sha256"] != pending["launcher_sha256"]:
                    ensure(digest(original) == current["launcher_sha256"])
                    write(launcher, original.read_bytes())
            elif not current:
                launcher.unlink()
        if "candidate" in pending:
            key = pending["candidate"]
            ensure(re_full_id(key) and (not current or key not in current["versions"]))
            root = checked(home / "versions" / key)
            if root.exists() and directory_id(root.stat()) == pending.get("physical"):
                disk.remove_version(root, pending["manifest"])
    (state / "installing.json").unlink()
    return "Transação interrompida encerrada. Dados preservados. Execute o instalador novamente."


def re_full_id(key):
    return isinstance(key, str) and len(key) == 32 and all(c in "0123456789abcdef" for c in key)


def apply(home, payload, expected, selected, mode, source, authorization):
    options = home, payload, expected, selected, mode, source
    preview = plan(*options)
    ensure(canonical_digest(preview) == authorization, "O destino mudou. Volte e confira um novo resumo.")
    home.mkdir(parents=True, exist_ok=True)
    state = home / "state"
    current = preview["current"]
    state.mkdir(exist_ok=True)
    marker = checked(state / "standalone-home.json")
    if not marker.exists():
        with marker.open("x", encoding="ascii") as stream:
            json.dump({"schema": 1, "home": directory_id(home.stat())}, stream)
    receipt = state / "standalone.json"
    journal = state / "installing.json"
    with WorkspaceLock(home / "installation.lock"), (state / "guard").open("a+b"):
        ensure((json.loads(read_file(receipt)) if receipt.exists() else None) == current)
        if preview["mode"] == "recover":
            ensure(json.loads(read_file(journal)) == preview["pending"])
            message = _recover(home, current, preview["pending"])
            raise GovernanceError("installation_recovered", message)
        ensure((json.loads(read_file(journal)) if journal.exists() else None) == preview["resume"])
        removal = preview["removal"]
        ensure(removal == disk.removal_state(home, current))
        item = preview["metadata"]
        mode = preview["mode"]
        report = preview["host"]
        pending = {"schema": 1, "home": directory_id(home.stat()), "transaction": uuid4().hex,
                   "launcher_sha256": item["files"]["aag.exe"], "manifest": expected}
        if removal:
            pending["repair_removal"] = True
        if mode == "rollback":
            pending["rollback"] = current["transaction"]
        write(journal, pending)

        def remember(run):
            pending["run"] = run
            write(journal, pending)

        try:
            if preview["transfer"]:
                ensure(disk.migration(source, home) == preview["transfer"], "A origem mudou. Revise a migração.")
                disk.transfer(preview["transfer"], home)
                ensure(disk.migration(source, home) == preview["transfer"], "A origem mudou durante a migração.")
            manage(command="setup", home=home)
            _preflight(home)
            versions = dict(current["versions"]) if current else {}
            runs = list(current["runs"]) if current else []
            previous = current["active"] if current else None
            if removal:
                # A partially retired version is never a rollback candidate. Keep
                # residual manifests for selective cleanup on a later uninstall.
                previous = None
                for retired in [*removal["done"], removal.get("finishing")]:
                    if retired and (retired in removal["done"] or
                                    not (home / "versions" / retired / "manifest.json").exists()):
                        versions.pop(retired, None)
                report["conflicts"].extend(removal["kept"])
            if mode in ("rollback", "reuse"):
                key = current["previous" if mode == "rollback" else "active"]
                candidate, _ = _chosen(home, current, key)
                if mode == "reuse":
                    previous = current["previous"]
            else:
                key = uuid4().hex
                candidate = checked(home / "versions" / key)
                candidate.mkdir(parents=True)
                pending.update(candidate=key, physical=directory_id(candidate.stat()))
                write(journal, pending)
                shutil.copytree(payload, candidate, dirs_exist_ok=True)
                verify(candidate, expected)
                versions[key] = {"manifest": expected, "physical": pending["physical"],
                                 "start": len(runs)}
            _diagnose(candidate, item["version"], full=mode != "reuse")
            if mode == "rollback":
                tail = versions[current["active"]]["start"]
                hosts.revert_version(home, runs[tail:], versions[key].get("resources", {}), preview=False)
                runs = runs[:tail]
                previous = None
            elif selected:
                run = hosts.apply(home, Path.home(), selected, report["digest"], remember, preview["resources"])
                if run:
                    runs.append(run)
            if mode != "rollback":
                prior_hosts = (current["versions"][current["active"]].get("hosts", [])
                               if current and not removal else [])
                versions[key] = {**versions[key], "resources": report["resources"],
                                 "hosts": sorted(set(prior_hosts).union(selected))}
            _preflight(home)
            verify(candidate, versions[key]["manifest"])
            if preview["transfer"]:
                ensure(disk.migration(source, home) == preview["transfer"], "A origem mudou durante a migração.")
            launcher = checked(home / "bin/aag.exe")
            launcher.parent.mkdir(exist_ok=True)
            if launcher.exists():
                ensure(current and (digest(launcher) == current["launcher_sha256"] or
                                    preview["resume"] and digest(launcher) == pending["launcher_sha256"]))
            if not launcher.exists() or digest(launcher) != pending["launcher_sha256"]:
                write(launcher, (candidate / "aag.exe").read_bytes())
            ensure(digest(launcher) == pending["launcher_sha256"])
            if mode != "reuse" or runs != current["runs"]:
                write(receipt, {"schema": 1, "home": pending["home"], "transaction": pending["transaction"],
                                "launcher_sha256": pending["launcher_sha256"], "active": key,
                                "previous": previous, "versions": versions, "runs": runs})
                if removal:
                    (state / "removing.json").unlink()
        except Exception:
            if mode != "rollback":
                _recover(home, current, pending)
            raise
        journal.unlink()
    return completion(item["version"], mode, report)


def completion(version, mode, report):
    """Summarize the committed skills transaction without claiming a host profile or native load."""
    lines = [f"AAG {version} · " + ("Integridade verificada." if mode == "reuse"
                                   else "Validação offline e MCP stdio concluídos.")]
    for client, status in report["personal_status"].items():
        outcome = "preparadas" if status == "prepared" else "com conflito"
        lines.append(f"{client} · skills pessoais {outcome} · perfil não verificado")
    if not report["personal_status"]:
        lines.append("Skills pessoais sem preparação solicitada.")
    if report["conflicts"]:
        lines.append(f"Revise os itens preservados na prévia · {len(report['conflicts'])}")
    lines.append("Reinicie a IDE. Configure ou confira as instruções do perfil e o vínculo MCP.")
    return "\n".join(lines)


def remove(home, work, *, stage=False):
    current, pending = inspect_home(home)
    progress = disk.removal_state(home, current)
    ensure((current or progress) and not pending, "Conclua o reparo antes de desinstalar.")
    if stage:
        ensure(current)
        candidate, _ = _chosen(home, current, current["active"])
        shutil.copytree(candidate, checked(work / "aag"))
        verify(work / "aag", current["versions"][current["active"]]["manifest"])
        return "OK"
    with WorkspaceLock(home / "installation.lock"), (home / "state/guard").open("a+b"):
        ensure(inspect_home(home) == (current, None))
        ensure(not Path(sys.executable).resolve().is_relative_to(home))
        journal = home / "state/removing.json"
        ensure(progress == disk.removal_state(home, current))
        if not progress:
            progress = {"schema": 1, "home": current["home"], "transaction": current["transaction"],
                        "done": [], "kept": [], "report": uuid4().hex}
            write(journal, progress)
        if not current:
            journal.unlink()
            return "Remoção concluída. Consulte o relatório na pasta de instalação."
        if not progress.get("hosts"):
            progress["kept"].extend(_undo(home, current["runs"]))
            progress["hosts"] = True
            write(journal, progress)
        disk.retire(home, current, progress)
        launcher = checked(home / "bin/aag.exe")
        if not progress.get("launcher"):
            if not launcher.exists() or digest(launcher) != current["launcher_sha256"]:
                progress["kept"].append(str(launcher))
            progress["launcher"] = True
            write(journal, progress)
        kept = progress["kept"]
        text = ("Removidos os componentes íntegros do AAG. Preservados configuração, histórico, "
                "projetos, worktrees e vínculos posteriores de onboarding.\n"
                + "\n".join("Revise: " + p for p in kept))
        ensure(re_full_id(progress["report"]))
        report = checked(home / f"uninstall-{progress['report']}.txt")
        if not report.exists():
            with report.open("xb") as dest:
                dest.write(text.encode())
        ensure(read_file(report) == text.encode())
        if str(launcher) not in kept and launcher.exists():
            ensure(digest(launcher) == current["launcher_sha256"])
            launcher.unlink()
        progress["complete"] = True
        write(journal, progress)
        (home / "state/standalone.json").unlink()
        journal.unlink()
        return text + "\nRelatório: " + str(report)


def execute(action, home, work, *args):
    if action == "detect":
        return ", ".join(hosts.detect(Path.home())) or "nenhum indício"
    if action in ("stage", "remove"):
        return remove(home, work, stage=action == "stage")
    expected, names, mode, path = args
    options = home, work / "aag", expected, names.split(",") if names else [], mode, Path(path) if path else None
    token = work / "preview.sha256"
    if action == "apply":
        return apply(*options, token.read_text("ascii"))
    ensure(action == "plan")
    preview = plan(*options)
    token.write_text(canonical_digest(preview), encoding="ascii")
    if preview["mode"] == "recover":
        return "Operação interrompida. Recuperar e executar novamente antes de instalar."
    report = preview["host"]
    labels = {"install": "Instalar", "reuse": "Conferir", "repair": "Reparar",
              "update": "Atualizar", "rollback": "Reverter"}
    return "\n".join([f"{labels[preview['mode']]} AAG {preview['metadata']['version']} em {home}",
                      *(["Reparar remoção interrompida. Selecione novamente os hosts desejados."]
                        if preview["removal"] else []),
                      "Runtime privado, CLI bin/aag.exe, MCP e todas as skills canônicas.",
                      "Gerenciar versions, state e config/config.toml. Reinicie a IDE após concluir.",
                      "Copiar estado e configuração de " + path if path else "Manter dados separados.",
                      "Hosts: " + (names or "nenhum. Escolha um para descobrir initialize-aag na IDE."),
                      *("Instalação preservada: " + p for p in existing(Path.home())),
                      *("Conflito preservado: " + p for p in report["conflicts"]),
                      *("Preparar: " + p for p in report["changes"])])


if __name__ == "__main__":
    command, target, temporary, *extra = sys.argv[1:]
    output = Path(temporary) / "report.txt"
    try:
        result = execute(command, Path(target), Path(temporary), *extra)
    except (OSError, ValueError, TypeError, RuntimeError, KeyError, subprocess.SubprocessError) as exc:
        result = (exc.code + " - " + str(exc) if isinstance(exc, GovernanceError) else
                  f"{type(exc).__name__} ({getattr(exc, 'winerror', '-')}) "
                  "Feche os processos AAG e confira espaço, acesso e integridade.")
        if command in ("stage", "remove"):
            result += " Remoção incompleta. Feche o AAG e repita. Se necessário, use Reparar no instalador confiável."
        output.write_text(result, encoding="utf-8-sig")
        sys.exit(1)
    output.write_text(result, encoding="utf-8-sig")
