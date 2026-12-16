# Portable implementation plan

Use one JSON source. A minimal example for a synthetic project follows.

```json
{
  "schema_version": "1",
  "plan_id": "cart",
  "plan_revision": 1,
  "objective": "Support empty carts",
  "scope": ["cart.py", "test_cart.py"],
  "baseline": {"repository": "shop", "revision": "v1"},
  "decisions": ["Keep the public total(items) signature"],
  "acceptance_criteria": ["An empty cart has a zero total"],
  "validation": ["Run the cart tests"],
  "tasks": [{
    "task_id": "total",
    "objective": "Correct the initial sum and add a regression",
    "scope": ["cart.py", "test_cart.py"],
    "acceptance_criteria": ["Empty totals are zero and other totals are unchanged"],
    "validation": ["Check empty and nonempty cases"]
  }]
}
```

List explicit project-relative files with forward slashes. Each task's scope
fits inside the plan's. Use `depends_on` for prerequisite task IDs and
`review_required: true` where review is needed. If linking a prepared
`bounded_change`, copy its `task_id`, `proposal_revision` and `proposal_digest`.
Cover all its declared inputs except the project configuration added by AAG.

Use optional lists of text for `requirements`, `evidence`, `risks`,
`compatibility`, `migration`, `rollback`, `open_decisions`, `assumptions` and
`limitations`. Give locations and observed facts behind decisions.

Share JSON directly or use `plan_register` and retrieve it with `plan_status`.
Keep each registered revision immutable. Advance `plan_revision` for material
changes. Retain stable IDs and share the revision and digest. Treat exported
Markdown as a reading view.
