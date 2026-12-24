"""Maintain the standalone pilot entry point with or without an installed wheel."""

if __package__:
    from aag.domain.lab_evidence import review_evidence
else:
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from aag.domain.lab_evidence import review_evidence

__all__ = ["review_evidence"]
