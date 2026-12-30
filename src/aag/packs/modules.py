"""Pinned indexes in this distribution. No entry points or executable extensions."""

from importlib.resources import files

OFFICIAL = {
    "aag-jira": "d7930cdc24f0a1a9883befe57b7f369716d7b61e538766bdcdef6457012f62c9",
    "aag-agents": "b4ef6e06d9bb631027ea1346c881a91c990628da16ec5b9457ea4fa7cee7c9f4",
    "aag-workflows": "8ae3812a2a32a8c0ea48d25161f15efa85e78b819e6228633c73286f16e8c724",
    "aag-prompts": "264648102ff0e042605710628f54dca28931c91e636485bd300e06fd6a229841",
}


def official_root(name):
    if name not in OFFICIAL:
        raise KeyError(name)
    return files("aag.packs").joinpath("modules", name)
