"""Optional Jira adapter composed only from private operator settings."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from aag.domain.work_items import (
    MutationReceipt,
    TargetState,
    WorkItemChange,
    WorkItemPolicy,
    WorkItemQuery,
    parse_change,
)

from . import publication, reading
from .config import Settings, load_settings, require
from .transport import run


class Jira:
    def __init__(self, settings: Settings):
        self._settings = settings

    @property
    def policy(self) -> WorkItemPolicy:
        return self._settings.policy

    def collect(self, query: WorkItemQuery) -> dict:
        action = "read" if query.key else "search"
        require(query.project in self.policy.projects and action in self.policy.operations,
                "outside_item_scope")
        return run(self._settings, self._settings.reader, reading.collect, query)

    def _publish(self, method, change: WorkItemChange, *args):
        parse_change(asdict(change))
        require(change.project in self.policy.projects and change.action in self.policy.operations
                and (not change.item_type or change.item_type in self.policy.item_types)
                and set(change.fields) <= set(self.policy.fields)
                and all(reading.in_project(key, change.project)
                        for key in (change.key, change.parent) if key), "outside_item_scope")
        return run(self._settings, self._settings.publisher, method, change, *args)

    def inspect(self, change: WorkItemChange) -> TargetState:
        return self._publish(publication.inspect, change)

    def mutate(self, change: WorkItemChange, state: TargetState) -> MutationReceipt:
        return self._publish(publication.mutate, change, state)

    def verify(self, change: WorkItemChange, receipt: MutationReceipt) -> bool:
        return self._publish(publication.verify, change, receipt)


def load_provider(path: Path) -> Jira:
    return Jira(load_settings(path))
