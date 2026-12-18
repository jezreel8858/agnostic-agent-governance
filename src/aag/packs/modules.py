"""Pinned indexes in this distribution. No entry points or executable extensions."""

from importlib.resources import files

OFFICIAL = {
    "aag-agents": "3fe106bd0994bd580b07165600d8aa3df790f3232818ee8bcb85a757295274d4",
    "aag-workflows": "4c7e942c0612144b694deb9a8c56a0a4b2e500af2360c12590c5969e1b7f0934",
    "aag-prompts": "264648102ff0e042605710628f54dca28931c91e636485bd300e06fd6a229841",
}


def official_root(name):
    if name not in OFFICIAL:
        raise KeyError(name)
    return files("aag.packs").joinpath("modules", name)
