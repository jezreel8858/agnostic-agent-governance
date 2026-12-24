"""Launcher selection for the disposable onboarding exercise."""

import os
from types import SimpleNamespace

import pytest

from scripts import onboarding_check


@pytest.fixture
def launchers(tmp_path):
    installed = tmp_path.resolve() / "venv ação" / "aag"
    installed.parent.mkdir()
    installed.touch(mode=0o700)
    public = tmp_path.resolve() / "public" / installed.name
    if os.name == "nt":
        # A directory junction works without Windows symlink privileges.
        import _winapi

        _winapi.CreateJunction(str(installed.parent), str(public.parent))
    else:
        public.parent.mkdir()
        public.symlink_to(installed)
    return installed, public


@pytest.mark.parametrize("system", ["posix", "nt"])
@pytest.mark.parametrize("via_public", [False, True])
def test_launcher_matches_selection(launchers, tmp_path, monkeypatch, system, via_public):
    installed, public = launchers
    entry = public if via_public else installed
    expected = str(entry if system == "nt" else installed)
    monkeypatch.chdir(tmp_path.resolve())
    monkeypatch.setattr(
        onboarding_check, "os", SimpleNamespace(name=system, environ={}, devnull=os.devnull)
    )
    actions = []

    class PreviewCaptured(Exception):
        pass

    def capture(cmd, **kwargs):
        if cmd[0] == "git":
            return
        actions.append(cmd[cmd.index("onboard") + 1])
        assert cmd[0] == cmd[cmd.index("--executable") + 1] == expected
        if actions[-1] == "plan":
            raise PreviewCaptured
        return SimpleNamespace(returncode=0, stdout=b"{}", stderr=b"")

    monkeypatch.setattr(onboarding_check, "subprocess", SimpleNamespace(run=capture))
    with pytest.raises(PreviewCaptured):
        onboarding_check.exercise(entry.relative_to(tmp_path.resolve()), tmp_path / "fixture")
    assert actions == ["inspect", "plan"]


def test_missing_and_broken_posix_launchers_fail_before_setup(launchers, tmp_path, monkeypatch):
    installed, public = launchers
    installed.unlink()
    monkeypatch.setattr(
        onboarding_check, "os", SimpleNamespace(name="posix", environ={}, devnull=os.devnull)
    )

    def unexpected(*args, **kwargs):
        pytest.fail("Missing launcher allowed fixture setup")

    monkeypatch.setattr(onboarding_check, "subprocess", SimpleNamespace(run=unexpected))
    root = tmp_path / "fixture"
    for entry in (installed, public):
        with pytest.raises(FileNotFoundError):
            onboarding_check.exercise(entry, root)
        assert not root.exists()
