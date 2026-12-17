"""Optional host projections and pure event translators."""

from .capabilities import TARGETS, compatibility_report
from .events import UnsupportedHostEvent, map_verdict, normalize_event, rejection

__all__ = [
    "TARGETS", "UnsupportedHostEvent", "compatibility_report", "ecosystem_bundle", "map_verdict",
    "normalize_event", "project_bundle", "rejection",
]


def __getattr__(name):
    # Keep the public exports without loading host installation and inventory
    # machinery when the CLI only needs the supported host identifiers.
    if name in {"ecosystem_bundle", "project_bundle"}:
        from . import projections

        return getattr(projections, name)
    raise AttributeError(name)
