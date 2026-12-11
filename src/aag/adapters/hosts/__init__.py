"""Optional host projections and pure event translators."""

from .capabilities import TARGETS, compatibility_report
from .events import UnsupportedHostEvent, map_verdict, normalize_event, rejection
from .projections import project_bundle

__all__ = [
    "TARGETS", "UnsupportedHostEvent", "compatibility_report", "map_verdict",
    "normalize_event", "project_bundle", "rejection",
]
