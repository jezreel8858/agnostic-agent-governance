"""Stable errors shared by the pure rules and their callers."""


class GovernanceError(ValueError):
    """An invalid contract or disallowed transition, identified by a stable code."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}
