"""Public, versioned JSON contracts."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .validation import validate

__all__ = ["validate"]


def __getattr__(name: str):
    """Keep the managed selector usable before the schema dependencies are installed."""
    if name == "validate":
        from .validation import validate

        return validate
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
