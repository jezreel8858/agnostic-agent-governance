"""Physical ownership of an embedded distribution. Never follow a receipt-supplied path."""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path

from aag.adapters.storage.onboarding import checked, read_file
from aag.adapters.storage.paths import directory_id, parse_settings, private_path, resolve_paths
from aag.adapters.storage.schema import inspect_state
from aag.domain.work import require


def ensure(ok, message="Arquivos alterados ou redirecionados. Verifique a instalação e o destino."):
    require(ok, "unsafe_installation", message)


def digest(path):
    info = path.lstat()
    ensure(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not redirected(info))
    with path.open("rb") as stream:
        ensure(os.path.samestat(info, os.fstat(stream.fileno())))
        return hashlib.file_digest(stream, "sha256").hexdigest()


def redirected(info):
    return getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


def inventory(root):
    result = {}
    checked(root)

    def visit(directory):
        for path in directory.iterdir():
            info = path.lstat()
            ensure(not redirected(info))
            if stat.S_ISDIR(info.st_mode):
                visit(path)
            else:
                result[path.relative_to(root).as_posix()] = digest(path)
    visit(root)
    return result


def verify(root, expected):
    manifest = checked(root / "manifest.json")
    ensure(digest(manifest) == expected, "Manifesto incorreto. Obtenha o instalador verificado.")
    data = json.loads(manifest.read_bytes())
    ensure(data["schema"] == 1 and data["profile"] == "mcp" and data["architecture"] == "x64"
           and inventory(root) == {**data["files"], "manifest.json": expected},
           "O conteúdo da versão diverge do manifesto. Repare com o instalador verificado.")
    return data


def write(path, value):
    private_path(checked(path))
    data = value if isinstance(value, bytes) else json.dumps(value, sort_keys=True).encode()
    if path.exists():
        digest(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        tmp.replace(checked(path))
    finally:
        tmp.unlink(missing_ok=True)


def local_root(path):
    private_path(checked(path))
    ensure(path.parent != path, "Use um diretório pessoal fora de projetos.")
    if os.name == "nt":
        ensure(ctypes.windll.kernel32.GetDriveTypeW(path.anchor) == 3,
               "Escolha uma unidade local fixa.")


def inspect_home(home, needed=0):
    local_root(home)
    for parent in home.parents:
        ensure(not any((parent / name).exists() for name in
                       ("state/standalone.json", "entry/Scripts/aag.exe", "pyvenv.cfg",
                        "config/config.toml", "state/workspaces", "state/coordination.sqlite3")),
               "Escolha um destino separado de outras instalações e runtimes.")
    ancestor = next(p for p in (home, *home.parents) if p.exists())
    ensure(ancestor.is_dir() and shutil.disk_usage(ancestor).free > needed,
           "Verifique o destino e o espaço livre.")
    ensure(os.access(ancestor, os.W_OK), "Confirme a permissão de escrita no destino.")
    state = home / "state"
    receipt = read_file(state / "standalone.json")
    pending = read_file(state / "installing.json")
    owner = read_file(state / "standalone-home.json")
    if home.exists() and any(home.iterdir()):
        ensure(receipt or pending or owner, "Pasta não gerenciada. Use uma pasta vazia fora do uv, pipx, venv ou kit.")
    if owner:
        ensure(json.loads(owner) == {"schema": 1, "home": directory_id(home.stat())})
    for name in ("bin", "bin/aag.exe", "runtime", "runtime/state", "runtime/tmp", "runtime/logs",
                 "runtime/cache", "versions", "installation.lock",
                 "state/guard", "config/config.toml", "backups", "bundles"):
        private_path(checked(home / name))
    ensure(not (home / "entry").exists() and not (home / "pyvenv.cfg").exists())
    for name in ("installation.lock", "state/guard"):
        if (home / name).exists():
            # WorkspaceLock owns byte 0 on Windows, including during revalidation.
            info = (home / name).lstat()
            ensure(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not redirected(info))
    current = json.loads(receipt) if receipt else None
    progress = json.loads(pending) if pending else None
    for item in (current, progress):
        if item:
            ensure(item["schema"] == 1 and item["home"] == directory_id(home.stat()))
    if current:
        for key in [current["active"], current["previous"], *current["versions"]]:
            ensure(key is None or re.fullmatch("[a-f0-9]{32}", key))
        ensure(current["active"] in current["versions"])
    return current, progress


def version_root(home, key, item):
    root = checked(home / "versions" / key)
    ensure(root.is_dir() and directory_id(root.stat()) == item["physical"],
           "Versão ausente ou substituída sem registro de remoção. Preserve e confira os arquivos.")
    return root


def remove_version(root, expected, *, finishing=None):
    """Use the actual directory enumeration, preserving foreign files and edited leaves."""
    manifest = checked(root / "manifest.json")
    if not manifest.exists() or digest(manifest) != expected:
        return [str(root)]
    managed = json.loads(manifest.read_bytes())["files"]
    entries = inventory(root)
    preserved = []
    for path in sorted(root.rglob("*"), key=lambda p: -len(p.parts)):
        key = path.relative_to(root).as_posix()
        if path == manifest:
            continue
        if key in entries and entries[key] == managed.get(key):
            ensure(digest(checked(path)) == entries[key])
            path.unlink()
        elif key in entries:
            preserved.append(str(path))
        elif any(name.startswith(key + "/") for name in managed) and not any(path.iterdir()):
            checked(path).rmdir()
    if finishing:
        finishing(preserved)
    manifest.unlink()
    if not any(root.iterdir()):
        root.rmdir()
    return preserved


def removal_state(home, current):
    """Only an observed, committed finalization can explain an absent version."""
    raw = read_file(home / "state/removing.json")
    progress = json.loads(raw) if raw else None
    if progress:
        ensure(progress["home"] == directory_id(home.stat()) and progress["schema"] == 1)
        ensure((current and current["transaction"] == progress["transaction"])
               or (not current and progress.get("complete")),
               "Confira o recibo e o diário de remoção antes de continuar.")
    if current:
        for key, item in current["versions"].items():
            if progress and key in progress["done"]:
                continue
            if progress and key == progress.get("finishing") and not (home / "versions" / key).exists():
                continue
            version_root(home, key, item)
    return progress


def retire(home, current, progress):
    """Retire inactive versions first. Keep the manifest until the last managed leaf."""
    journal = home / "state/removing.json"
    for key in sorted(current["versions"], key=lambda k: k == current["active"]):
        if key in progress["done"]:
            continue
        record = current["versions"][key]

        def finishing(preserved, key=key):
            progress.update(finishing=key, kept=progress["kept"] + preserved)
            write(journal, progress)

        if key == progress.get("finishing"):
            if checked(home / "versions" / key).exists():
                root = version_root(home, key, record)
                manifest = checked(root / "manifest.json")
                if manifest.exists():
                    ensure(digest(manifest) == record["manifest"])
                    manifest.unlink()
                if not any(root.iterdir()):
                    root.rmdir()
        else:
            root = version_root(home, key, record)
            preserved = remove_version(root, record["manifest"], finishing=finishing)
            if not progress.get("finishing"):
                progress["kept"].extend(preserved)
        progress.pop("finishing", None)
        progress["done"].append(key)
        write(journal, progress)


def migration(config, home):
    """Cold, opt-in transfer. No shared state, host rollback receipts or automatic relinking."""
    if config is None:
        return None
    local_root(config.parent)
    raw = read_file(config)
    ensure(raw, "Selecione o config.toml de origem.")
    settings = parse_settings(raw)
    ensure("runtime_dir" in settings, "A origem precisa de runtime_dir explícito.")
    configured = Path(settings["runtime_dir"]).expanduser()
    selected = configured if configured.is_absolute() else config.parent / configured
    ensure(selected.resolve() == Path(os.path.abspath(selected)), "Escolha o runtime original sem redirecionamentos.")
    source = resolve_paths(None, config, {}).state
    local_root(source)
    ensure(source.is_dir() and not home.is_relative_to(source.parent)
           and not source.parent.is_relative_to(home), "Use um novo destino separado do runtime antigo.")
    for ecosystem in settings.get("ecosystems", {}).values():
        ensure(all(Path(p).is_absolute() for p in ecosystem.get("projects", {}).values()),
               "Converta os caminhos de projetos relativos em absolutos antes de migrar.")
    text = re.sub(r'(?m)^[ \t]*runtime_dir[ \t]*=.*$', 'runtime_dir = "../runtime"',
                  raw.decode("utf-8-sig"), count=1)
    ensure(parse_settings(text.encode()) == dict(settings, runtime_dir="../runtime"),
           "Revise o runtime_dir no TOML antes de copiar.")
    inspect_state(source, migrating=True)
    contents = {key: value for key, value in inventory(source).items()
                if not key.startswith(("onboarding/", "onboarding-")) and not key.endswith(".lock")}
    identities = {key: directory_id((source / key).stat()) for key in contents if key.endswith(".sqlite3")}
    return {"config": text, "state": str(source), "files": contents, "databases": identities,
            "source_id": directory_id(source.stat()), "config_id": directory_id(config.stat()),
            "config_digest": hashlib.sha256(raw).hexdigest()}


def transfer(snapshot, home):
    source = Path(snapshot["state"])
    for name, expected in snapshot["files"].items():
        path = checked(source / name)
        target = private_path(checked(home / "runtime/state" / name))
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            with path.open("rb") as src, target.open("xb") as dest:
                shutil.copyfileobj(src, dest)
        ensure(digest(target) == expected == digest(path), "Origem mudou. Interrompa os servidores.")
    inspect_state(source, migrating=True)
    inspect_state(home / "runtime/state", migrating=True)
    path = home / "config/config.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with path.open("xb") as dest:
            dest.write(snapshot["config"].encode())
    ensure(read_file(path) == snapshot["config"].encode())
