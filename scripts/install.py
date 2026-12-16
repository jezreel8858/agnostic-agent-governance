"""Install from a trusted checkout or a local wheel using only Python and pip."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", required=True, type=Path)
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
    sys.path.insert(0, str(source))
    try:
        from aag.adapters.installation import manage
        from aag.domain.errors import GovernanceError
    except ImportError:
        parser.error("The selected AAG distribution has no compatible installer")
    try:
        args.home.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.home, prefix="build-") as temp:
            wheel = args.wheel or build(Path(temp))
            result = manage(command="install", home=args.home, wheel=wheel,
                            wheelhouse=args.wheelhouse, with_mcp=args.with_mcp)
        print(json.dumps(result))
        return 0
    except GovernanceError as exc:
        error = {"code": exc.code, "message": str(exc)}
    except (OSError, subprocess.SubprocessError, StopIteration):
        error = {"code": "bootstrap_failed", "message": "Check the home, Python and wheel build."}
    print(json.dumps({"error": error}), file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
