"""Classify a managed path without treating local customizations as authorization."""


def classify(base: str | None, local: str | None, candidate: str | None) -> str:
    """Compare hashes. None means a confirmed absence, never an unreadable path."""
    if local == candidate:
        return "unchanged" if local == base else "converged"
    if base is None:
        return "added" if local is None else "conflict"
    if local is None:
        return "local_missing" if base == candidate else "local_removed_product_changed"
    if candidate is None:
        return "removed" if local == base else "conflict"
    if local == base:
        return "product_only"
    if candidate == base:
        return "local_only"
    return "conflict"
