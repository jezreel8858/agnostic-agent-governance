"""Extract only the reviewed base package, without switching the working tree."""

import subprocess
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

BASE = "f0b55e383a67997a9789581cd8e6697c6d9d2560"
ROOT = Path(__file__).resolve().parents[1]


def extract_base(work: Path) -> Path:
    target = work.resolve() / "prior"
    if target.is_relative_to(ROOT):
        raise RuntimeError("Choose a temporary directory outside the checkout")
    archive = subprocess.check_output(
        ["git", "archive", "--format=zip", BASE, "src", "pyproject.toml"], cwd=ROOT,
    )
    target.mkdir()
    with ZipFile(BytesIO(archive)) as release:
        release.extractall(target)
    return target
