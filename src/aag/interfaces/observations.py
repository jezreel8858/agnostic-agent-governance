"""One correlation ID per invocation. Logging is best effort, never authority."""

import json
import time
import uuid
from contextlib import suppress

from aag.domain.errors import GovernanceError

from .presentation import failure


class Observation:
    def __init__(self, interface, operation, sink=None):
        self.id = uuid.uuid4().hex
        self.start = time.monotonic_ns()
        self.interface = interface
        self.operation = operation
        self.sink = sink

    def finish(self, result=None, error=None):
        if self.sink is None:
            return
        with suppress(Exception):
            elapsed = time.monotonic_ns() - self.start
            body = result or {}
            status = body.get("result", body) if "project_ref" in body else body
            self.sink(interface=self.interface, operation=self.operation, correlation_id=self.id,
                      duration_ns=elapsed, result="error" if error else status.get("status", "ok"),
                      code=error and error["code"],
                      size=len(json.dumps(error or body, ensure_ascii=False).encode()))

    def error(self, exc):
        if not isinstance(exc, GovernanceError):
            exc = GovernanceError("operation_error", "Operation failed")
        details = failure(exc, self.id)
        self.finish(error=details)
        return details
