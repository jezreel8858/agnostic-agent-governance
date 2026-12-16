"""Build a Windows kit on its target interpreter from the already built AAG wheel."""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from install import NAME, documents, local, snapshot, target, temporary_work, wheel_data

# Before importing any libraries, prevent unexpected ZIP entries from
# shadowing them. Like install.py itself this launcher is trusted only after
# independent verification of the entire ZIP.
LAUNCHER = b"""import sys
sys.path.pop(0)
from importlib.util import module_from_spec
spec = __loader__.find_spec("install")
installer = module_from_spec(spec)
spec.loader.exec_module(installer)
raise SystemExit(installer.main())
"""

README = """AAG para Windows x64, CPython {python}, perfil {profile}

Antes de executar qualquer arquivo, compare o SHA-256 do ZIP (Get-FileHash
-Algorithm SHA256) com o obtido pelo canal independente aprovado. O manifesto
interno verifica integridade. Ele não autentica a origem do kit.

Use o Python aprovado e uma pasta privada, local, fora dos projetos.
Para temporários, use uma pasta existente e gravável fora dos projetos.
A primeira variável definida prevalece (RUNNER_TEMP, TMPDIR, TEMP, TMP).
Não é preciso extrair o kit. Exemplo em PowerShell

& 'D:/Python/python.exe' -I -B './{filename}' --home D:/aag
& 'D:/aag/entry/Scripts/aag.exe' --config D:/aag/config/config.toml doctor{mcp} --probe
& 'D:/aag/entry/Scripts/aag.exe' self-test --offline

Para atualizar com o mesmo perfil, pare os servidores e escritores, confira
compatibilidade e backups e execute o novo kit verificado com --upgrade.
Use --rollback para voltar à seleção anterior e --uninstall para inspecionar
a remoção. Só confirme com --uninstall --apply após conferir a inspeção.
"""


def resolve(wheel: Path, profile: str, root: Path, wheelhouse: Path | None) -> None:
    """Restrict the builder to PyPI or a single explicit local wheel source."""
    local(wheel)
    if not wheel.is_file() or wheel.stat().st_nlink != 1:
        raise ValueError("Expected a regular input wheel without hardlinks")
    private = root.parent / wheel.name
    shutil.copyfile(wheel, private)
    if wheel_data(private)[0] != NAME:
        raise ValueError("Expected the AAG wheel")
    sources = ["--index-url", "https://pypi.org/simple"]
    if wheelhouse is not None:
        local(wheelhouse)
        allowed = root.parent / "approved"
        allowed.mkdir()
        for item in wheelhouse.iterdir():
            local(item)
            if item.suffix != ".whl" or not item.is_file() or item.stat().st_nlink != 1:
                raise ValueError("The approved directory may only contain wheels")
            staged = allowed / item.name
            shutil.copyfile(item, staged)
            wheel_data(staged)
        sources = ["--no-index", "--find-links", allowed.as_uri()]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PIP_", "PYTHON"))}
    env.update(PIP_CONFIG_FILE=os.devnull, TMPDIR=str(root), TEMP=str(root), TMP=str(root))
    wheels = root / "wheels"
    subprocess.run([sys.executable, "-I", "-m", "pip", "--disable-pip-version-check",
                    "--no-cache-dir", "download", "--only-binary=:all:", "--dest", wheels,
                    *sources, str(private) + ("[mcp]" if profile == "mcp" else "")],
                   check=True, env=env, cwd=root, timeout=600, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if (wheels / wheel.name).read_bytes() != private.read_bytes():
        raise ValueError("Resolver did not preserve the input wheel")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--profile", choices=("minimal", "mcp"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--wheelhouse", type=Path, help="Only resolve from these approved wheels")
    args = parser.parse_args()
    platform = target()
    local(args.output)
    with temporary_work("aag-kit-build-") as work:
        root = work / "payload"
        root.mkdir()
        resolve(args.wheel, args.profile, root, args.wheelhouse)
        version = wheel_data(root / "wheels" / args.wheel.name)[1]
        py = platform["python"].replace(".", "")
        filename = f"aag-{version}-windows-x64-py{py}-{args.profile}.zip"
        bootstrap = Path(__file__).with_name("install.py").read_text(encoding="utf-8")
        if bootstrap.count("PACKAGED = False") != 1:
            raise ValueError("Unexpected bootstrap template")
        (root / "install.py").write_bytes(bootstrap.replace("PACKAGED = False", "PACKAGED = True").encode())
        (root / "__main__.py").write_bytes(LAUNCHER)
        (root / "README.txt").write_bytes(README.format(
            python=platform["python"], profile=args.profile, filename=filename,
            mcp=" --mcp" if args.profile == "mcp" else "").encode())
        for name, data in documents(root, args.profile)[1].items():
            (root / name).write_bytes(data)
        archive = work / filename
        with ZipFile(archive, "x") as bundle:
            for file in sorted(root.rglob("*")):
                if file.is_file():
                    bundle.writestr(ZipInfo(file.relative_to(root).as_posix()), file.read_bytes())
        checked = work / "checked"
        checked.mkdir()
        snapshot(archive, checked)
        output = args.output / filename
        args.output.mkdir(parents=True, exist_ok=True)
        with archive.open("rb") as src, output.open("xb") as dest:
            shutil.copyfileobj(src, dest)
        print(output)


if __name__ == "__main__":
    try:
        main()
    except subprocess.SubprocessError:
        raise SystemExit("Binary dependency resolution failed. Check the selected source and target.") from None
