"""Pinned indexes in this distribution. No entry points or executable extensions."""

from importlib.resources import files

OFFICIAL = {
    "aag-jira": "d7930cdc24f0a1a9883befe57b7f369716d7b61e538766bdcdef6457012f62c9",
    "aag-agents": "387c227e7dc00ab26cf0d86d1dcf3633eeeece17fec83ff0631cee0ec3fae1ba",
    "aag-workflows": "282b3870a7e16556f63b1211c346bb7f6766f4014c1f9633e6c6b489d0f2fdc4",
    "aag-prompts": "264648102ff0e042605710628f54dca28931c91e636485bd300e06fd6a229841",
}


def official_root(name):
    if name not in OFFICIAL:
        raise KeyError(name)
    return files("aag.packs").joinpath("modules", name)
