"""Shared checks for first use of a wheelhouse or a transferred Windows kit."""

import json
import os
import site
import subprocess
import sys
import sysconfig
import tempfile
from contextlib import contextmanager
from importlib.metadata import distributions
from importlib.util import find_spec
from pathlib import Path


def proof_directory():
    if os.name == "nt":
        from install import temporary_work

        return temporary_work("aag ação ")
    base = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()).resolve(strict=True)
    if any(
        (p / ".git").exists() or (p / ".aag/project.yaml").exists() for p in (base, *base.parents)
    ):
        raise ValueError("Choose a temporary directory outside any workspace")
    return tempfile.TemporaryDirectory(prefix="aag ação ", dir=base)


def _inspect(prefix: Path, python: Path, base: Path):
    """Run inside the consumer with exactly the isolation flags used for installation."""
    if (
        Path(sys.executable) != python
        or not prefix.samefile(sys.prefix)
        or prefix.samefile(sys.base_prefix)
        or not base.samefile(sys.base_prefix)
    ):
        raise RuntimeError("Unexpected bootstrap interpreter or prefix")
    config = (prefix / "pyvenv.cfg").read_text(encoding="utf-8").splitlines()
    if (
        "include-system-site-packages = false" not in config
        or site.ENABLE_USER_SITE
        or any(
            Path(p).name in {"site-packages", "dist-packages"}
            and not Path(p).resolve().is_relative_to(prefix)
            for p in sys.path
        )
    ):
        raise RuntimeError("Bootstrap interpreter exposes external site packages")
    # The supported CPython versions seed only pip. Also catch importable
    # modules without distribution metadata, including a stray source tree.
    packages = list(distributions())
    forbidden = (
        "aag",
        "jsonschema",
        "referencing",
        "platformdirs",
        "yaml",
        "mcp",
        "pytest",
        "ruff",
    )
    if [p.name for p in packages] != ["pip"] or any(find_spec(n) for n in forbidden):
        raise RuntimeError("Contaminated bootstrap interpreter")
    return {
        "python": sys.version.split()[0],
        "platform": sysconfig.get_platform(),
        "distributions": {"pip": packages[0].version},
        "isolated_prefix": True,
        "system_site_packages": False,
    }


@contextmanager
def clean_python(work: Path, env: dict):
    """Keep the consumer separate from the builder and the managed installation."""
    env.update(
        PIP_CONFIG_FILE=os.devnull,
        PIP_NO_INDEX="1",
        PIP_NO_CACHE_DIR="1",
        PIP_DISABLE_PIP_VERSION_CHECK="1",
    )
    with tempfile.TemporaryDirectory(dir=work, prefix="consumer ") as directory:
        prefix = Path(directory).resolve(strict=True)
        # Resolving bin/python would bypass the venv on POSIX.
        python = prefix / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        subprocess.run(
            [sys.executable, "-I", "-B", "-m", "venv", prefix],
            env=env,
            cwd=work,
            check=True,
            timeout=180,
        )

        def inspect(phase):
            args = [python, "-I", "-B"]
            report = json.loads(
                subprocess.check_output(
                    [*args, Path(__file__).resolve(), prefix, python, sys.base_prefix],
                    env=env,
                    cwd=work,
                    timeout=60,
                )
            )
            if (report["python"], report["platform"]) != (
                sys.version.split()[0],
                sysconfig.get_platform(),
            ):
                raise RuntimeError("Bootstrap Python version or platform changed")
            subprocess.check_output(
                [*args, "-m", "pip", "--version"], env=env, cwd=work, timeout=60
            )
            print(f"Offline bootstrap {phase}: {json.dumps(report, sort_keys=True)}", flush=True)
            return report

        before = inspect("before")
        try:
            yield python
        finally:
            if inspect("after") != before:
                raise RuntimeError("Bootstrap interpreter changed during consumption")


if __name__ == "__main__":
    print(json.dumps(_inspect(*map(Path, sys.argv[1:]))))
