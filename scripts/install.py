"""Install from a trusted checkout, wheel or independently verified Windows kit."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import ntpath
import os
import re
import shutil
import stat
import subprocess
import sys
import sysconfig
import tempfile
import zlib
from contextlib import contextmanager
from email.parser import BytesParser
from pathlib import Path, PureWindowsPath
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
# The builder sets this for both ZIP and extracted execution. A missing manifest
# must never select the legacy checkout or an unverified wheel next to the kit.
PACKAGED = False
NAME = "agnostic-agent-governance"
SCRIPTS = ("install.py", "__main__.py", "README.txt")
DOCUMENTS = ("requirements.lock", "SHA256SUMS", "manifest.json")
MAX_TOTAL = 256 << 20


def target() -> dict:
    if (sys.implementation.name != "cpython" or sys.platform != "win32"
            or sysconfig.get_platform() != "win-amd64"
            or sys.version_info[:2] not in ((3, 12), (3, 13))
            or sysconfig.get_config_var("Py_GIL_DISABLED") or sysconfig.get_config_var("Py_DEBUG")):
        raise ValueError("Expected Windows x64 with standard CPython 3.12 or 3.13")
    return {"platform": "windows", "architecture": "x64",
            "python": f"3.{sys.version_info.minor}", "abi": f"cp3{sys.version_info.minor}"}


def _regular(info) -> bool:
    return (stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
            and not info.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def wheel_data(path: Path) -> tuple[str, str, dict | None]:
    """Inspect data only, before passing a wheel to the resolver or importer."""
    with ZipFile(path) as archive:
        seen = set()
        metadata = []
        for info in archive.infolist():
            name = info.orig_filename
            parts = name.removesuffix("/").split("/")
            if (name != info.filename or ":" in name or "\\" in name
                    or any(not p or p.endswith((".", " ")) for p in parts)
                    or name.casefold() in seen or not (info.is_dir() or _regular(info))):
                raise ValueError("Unsafe wheel member")
            seen.add(name.casefold())
            if len(parts) == 2 and name.endswith(".dist-info/METADATA"):
                metadata.append(info)
        if len(metadata) != 1 or metadata[0].file_size > 1 << 20:
            raise ValueError("Invalid wheel metadata")
        meta = BytesParser().parsebytes(archive.read(metadata[0]))
        name = re.sub(r"[-_.]+", "-", meta.get("Name", "")).lower()
        version = meta.get("Version", "")
        if (not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name)
                or not re.fullmatch(r"[a-zA-Z0-9]+(?:[.+][a-zA-Z0-9]+)*", version)
                or len(meta.get_all("Name")) != 1 or len(meta.get_all("Version")) != 1
                or any("@" in req or "://" in req for req in meta.get_all("Requires-Dist", []))):
            raise ValueError("Invalid identity or direct dependency")
        identity = None
        if name == NAME:
            identity = dict(schema=1, name=name, version=version, kind="development",
                            commit=None, tag=None)
            resource = "aag/contracts/build.json"
            if resource in archive.namelist():
                if archive.getinfo(resource).file_size > 4096:
                    raise ValueError("Oversized build identity")
                data = json.loads(archive.read(resource))
                commit = data.get("commit") if isinstance(data, dict) else None
                if (not isinstance(commit, str) or not re.fullmatch("[0-9a-f]{40}", commit)
                        or type(data.get("schema")) is not int
                        or data != dict(identity, kind="release", commit=commit, tag=f"v{version}")):
                    raise ValueError("Inconsistent build identity")
                identity = data
        return name, version, identity


def _digest(path: Path) -> dict:
    with path.open("rb") as stream:
        return {"size": path.stat().st_size, "sha256": hashlib.file_digest(stream, "sha256").hexdigest()}


def documents(root: Path, profile: str, verified: dict | None = None) -> tuple[Path, dict[str, bytes]]:
    """One canonical representation for both the builder and the offline verifier."""
    files = {name: verified[name] if verified else _digest(root / name) for name in SCRIPTS}
    pins = {}
    package = None
    for path in (root / "wheels").iterdir():
        name, version, identity = wheel_data(path)
        if name in pins:
            raise ValueError("Duplicate distribution")
        if name == NAME:
            package, build_identity = path, identity
        filename = f"wheels/{path.name}"
        files[filename] = digest = verified[filename] if verified else _digest(path)
        extra = "[mcp]" if name == NAME and profile == "mcp" else ""
        pins[name] = f"{name}{extra}=={version} --hash=sha256:{digest['sha256']}\n"
    if (not package or profile not in ("minimal", "mcp")
            or ("mcp" in pins) != (profile == "mcp")):
        raise ValueError("Unexpected kit profile or missing wheel")
    lock = "".join(pins[n] for n in sorted(pins)).encode()
    files["requirements.lock"] = {"sha256": hashlib.sha256(lock).hexdigest(), "size": len(lock)}
    sums = "".join(f"{files[n]['sha256']}  {n}\n" for n in sorted(files)).encode()
    files["SHA256SUMS"] = {"sha256": hashlib.sha256(sums).hexdigest(), "size": len(sums)}
    manifest = {"schema": 1, "distribution": build_identity, **target(),
                "profile": profile, "files": files}
    return package, {"requirements.lock": lock, "SHA256SUMS": sums,
                     "manifest.json": (json.dumps(manifest, sort_keys=True) + "\n").encode()}


class LocalPathError(ValueError):
    """Only fixed diagnostics from this validator may reach the operator."""


def _check_parts(path: Path) -> None:
    if ".." in path.parts or path.drive.startswith("\\\\"):
        raise LocalPathError("Invalid local path: no traversal, UNC or device paths")
    if os.name == "nt":
        import ctypes

        if (ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6)
                or any(":" in part or part.endswith((".", " ")) for part in path.parts[1:])):
            raise LocalPathError("Invalid local drive or path component")
    for part in (*reversed(path.parents), path):
        try:
            item = part.lstat()
        except FileNotFoundError:
            break
        if (stat.S_ISLNK(item.st_mode)
                or getattr(item, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise LocalPathError("Redirected path: refusing links, junctions and reparse points")


def local(path: Path) -> None:
    path = path.absolute()
    _check_parts(path)
    if path.resolve() != path:
        raise LocalPathError("Non-canonical local path: use the full physical path")


def _short_alias(path: Path, base: Path) -> bool:
    """Only accept a mix of long names and their actual Windows 8.3 spellings."""
    if os.name != "nt":
        return False
    import ctypes

    buffer = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetShortPathNameW(str(base), buffer, len(buffer))
    if not 0 < size < len(buffer):
        raise LocalPathError("Cannot verify non-canonical temporary path")
    short = Path(buffer.value)
    return (len(path.parts) == len(base.parts) == len(short.parts)
            and all(Path(given) in (Path(full), Path(alias))
                    for given, full, alias in zip(path.parts, base.parts, short.parts, strict=True)))


def temporary_root(path: Path) -> Path:
    """Authorize a configured directory before creating anything below it."""
    if not path.is_absolute():
        raise LocalPathError("Invalid temporary root: specify an absolute local directory")
    try:
        _check_parts(path)
        original = path.stat()
        if not stat.S_ISDIR(original.st_mode):
            raise LocalPathError("Invalid temporary root: expected a directory")
        if not original.st_ino:
            raise LocalPathError("Temporary root unavailable: cannot verify directory identity")
        base = path.resolve(strict=True)
        local(base)
        if not os.path.samestat(original, base.stat()):
            raise LocalPathError("Redirected temporary root: directory identity changed")
        if path != base and not _short_alias(path, base):
            raise LocalPathError("Non-canonical temporary root: use the full physical path")
        if any((p / ".git").exists() or (p / ".aag/project.yaml").exists()
               for p in (base, *base.parents)):
            raise LocalPathError("Invalid temporary root inside a workspace")
        return base
    except OSError as exc:
        raise LocalPathError("Temporary root unavailable: check existence and permissions") from exc


@contextmanager
def temporary_work(prefix: str):
    # Never let tempfile probe a fallback (including CWD) if the selected root fails.
    selected = next((os.environ[k] for k in ("RUNNER_TEMP", "TMPDIR", "TEMP", "TMP")
                     if os.environ.get(k)), None)
    if not selected:
        raise LocalPathError("Configure a local temporary directory outside the workspace")
    base = temporary_root(Path(selected))
    try:
        original = base.stat()
        directory = tempfile.TemporaryDirectory(prefix=prefix, dir=base)
    except OSError as exc:
        raise LocalPathError("Temporary root unavailable or not writable") from exc
    with directory as name:
        work = Path(name)
        local(work)
        if work.parent != base or not os.path.samestat(original, work.parent.stat()):
            raise LocalPathError("Redirected temporary directory")
        yield work


def _members(source: Path):
    local(source)
    if source.is_file():
        if source.stat().st_nlink != 1:
            raise LocalPathError("Refusing a hardlinked ZIP")
        if source.stat().st_size > MAX_TOTAL:
            raise ValueError("Oversized kit")
        with ZipFile(source) as archive:
            for info in archive.infolist():
                if not _regular(info) or info.filename != info.orig_filename:
                    raise ValueError("Unsafe ZIP member")
                with archive.open(info) as stream:
                    yield info.filename, info.file_size, stream
    else:
        wheels = source / "wheels"
        local(wheels)
        for folder in (source, wheels):
            for path in folder.iterdir():
                if path == wheels and path.name == "wheels":
                    continue
                local(path)
                if not path.is_file() or path.stat().st_nlink != 1:
                    raise ValueError("Non-regular kit member")
                with path.open("rb") as stream:
                    yield path.relative_to(source).as_posix(), path.stat().st_size, stream


def snapshot(source: Path, work: Path) -> tuple[Path, bool]:
    """Copy only a bounded set of plain files. Never extract by a manifest path."""
    platform = target()
    local(work)
    (work / "wheels").mkdir()
    seen = set()
    inventory = {}
    total = 0
    for name, size, stream in _members(source):
        wheel = re.fullmatch(r"wheels/[a-zA-Z0-9][a-zA-Z0-9_.+-]{1,179}\.whl", name)
        total += size
        reserved = (ntpath.isreserved(name) if hasattr(ntpath, "isreserved")
                    else PureWindowsPath(name).is_reserved())
        if ((not wheel and name not in SCRIPTS + DOCUMENTS) or reserved
                or name.casefold() in seen or len(seen) >= 128 or total > MAX_TOTAL
                or size > (64 << 20 if wheel else 256 << 10)):
            raise ValueError("Unexpected, duplicate or oversized kit file")
        seen.add(name.casefold())
        data = stream.read(size + 1)
        if len(data) != size:
            raise ValueError("Kit changed during snapshot")
        if name != "manifest.json":
            inventory[name] = {"sha256": hashlib.sha256(data).hexdigest(), "size": size}
        with (work / name).open("xb") as out:
            out.write(data)
    manifest = json.loads((work / "manifest.json").read_bytes())
    if (not isinstance(manifest, dict) or manifest.get("files") != inventory
            or any(manifest.get(k) != v for k, v in platform.items())):
        raise ValueError("Invalid manifest")
    profile = manifest.get("profile")
    package, expected = documents(work, profile, inventory)
    if any((work / name).read_bytes() != content for name, content in expected.items()):
        raise ValueError("Kit content or compatibility mismatch")
    return package, profile == "mcp"


def build(work: Path) -> Path:
    # Build a private copy, keeping build products out of the checkout.
    for name in ("pyproject.toml", "README.md"):
        shutil.copyfile(ROOT / name, work / name)
    shutil.copytree(ROOT / "src" / "aag", work / "src" / "aag",
                    ignore=shutil.ignore_patterns("*.pyc", "__pycache__"))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PIP_", "PYTHON"))}
    env.update(PIP_CONFIG_FILE=os.devnull, SOURCE_DATE_EPOCH="315532800",
               TMPDIR=str(work), TEMP=str(work), TMP=str(work))
    subprocess.run([sys.executable, "-I", "-m", "pip", "--disable-pip-version-check",
                    "--no-cache-dir", "wheel", "--no-deps", "."],
                   env=env, cwd=work, stdout=sys.stderr, check=True)
    return next(work.glob("agnostic_agent_governance-*.whl"))


def run(source: Path, **options) -> int:
    sys.path.insert(0, str(source))
    try:
        from aag.adapters.installation import manage
        from aag.domain.errors import GovernanceError
    except ImportError:
        return failure("bootstrap_failed", "The distribution has no compatible installer")
    try:
        if "bootstrap" in inspect.signature(manage).parameters:
            options["bootstrap"] = True
        print(json.dumps(manage(**options)))
        return 0
    except GovernanceError as exc:
        return failure(exc.code, str(exc))


def failure(code: str, message: str) -> int:
    print(json.dumps({"error": {"code": code, "message": message}}), file=sys.stderr)
    return 2


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", required=True, type=Path)
    if PACKAGED:
        actions = parser.add_mutually_exclusive_group()
        for command in ("upgrade", "rollback", "uninstall"):
            actions.add_argument("--" + command, dest="command", action="store_const", const=command)
        parser.add_argument("--apply", action="store_true", help="Confirm --uninstall")
        args = parser.parse_args()
        if not sys.flags.isolated or (args.apply and args.command != "uninstall"):
            parser.error("Use python -I -B. Only --uninstall accepts --apply")
        try:
            args.home = args.home.expanduser()
            local(args.home)
            with temporary_work("aag-kit-") as work:
                wheel, mcp = snapshot(Path(__file__).parent, work)
                if args.command in ("rollback", "uninstall"):
                    return run(wheel, command=args.command, home=args.home,
                               dry_run=args.command == "uninstall" and not args.apply)
                return run(wheel, command=args.command or "install", home=args.home,
                           wheel=wheel, wheelhouse=wheel.parent, with_mcp=mcp,
                           requirements=work / "requirements.lock")
        except LocalPathError as exc:
            return failure("invalid_kit", str(exc))
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, BadZipFile, EOFError, zlib.error):
            return failure("invalid_kit", "Check kit integrity, local paths, profile and "
                           "Windows x64 CPython version (3.12 or 3.13).")

    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--wheelhouse", type=Path, help="Offline mode, local wheels only")
    parser.add_argument("--with-mcp", action="store_true")
    args = parser.parse_args()
    if args.wheelhouse and not args.wheel:
        parser.error("Offline installation requires both --wheel and --wheelhouse")
    source = ROOT / "src"
    if not (source / "aag" / "adapters" / "installation.py").is_file():
        if not args.wheel or not args.wheel.is_file():
            parser.error("Outside a checkout, provide a trusted AAG wheel with --wheel")
        source = args.wheel.resolve()
    try:
        args.home.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.home, prefix="build-") as temp:
            return run(source, command="install", home=args.home,
                       wheel=args.wheel or build(Path(temp)),
                       wheelhouse=args.wheelhouse, with_mcp=args.with_mcp)
    except (OSError, subprocess.SubprocessError, StopIteration):
        return failure("bootstrap_failed", "Check the home, Python and wheel build.")


if __name__ == "__main__":
    raise SystemExit(main())
