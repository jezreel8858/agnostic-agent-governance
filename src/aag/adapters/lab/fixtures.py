"""Git fixtures for the installed Lab and discovery measurements."""

import os
import subprocess


def repositories(root, start, size):
    paths = [root / f"repo-{i:02d}" for i in range(start, size)]
    env = {
        key: os.environ[key]
        for key in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP")
        if key in os.environ
    }
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    for path in paths:
        subprocess.run(
            ["git", "init", "-q", "--template=", path], env=env, cwd=root, check=True, timeout=30
        )
    return paths


def git(directory, *args):
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Lab",
            "-c",
            "user.email=lab@example.invalid",
            "-c",
            "commit.gpgSign=false",
            *args,
        ],
        cwd=directory,
        capture_output=True,
        timeout=30,
        check=True,
    )
