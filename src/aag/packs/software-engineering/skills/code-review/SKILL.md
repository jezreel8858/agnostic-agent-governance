---
name: code-review
description: Review an explicit selection of source files using observed evidence, without changing files or broadening the task.
---

# Code review

Read only the authorized targets through a supported integration. Identify the
requested behavior and inspect the relevant implementation and tests. If the
available selection is insufficient, name the missing evidence before requesting
a scope change. Do not silently scan other projects or expand the file selection.

Report concrete defects with the file, relevant behavior, impact and a minimal
correction. Separate confirmed defects from hypotheses and optional improvements.
Describe a test result as executed only when its outcome was actually observed.

Return the findings and limitations to the caller. A review request grants no
write or command-execution authority. The skill does not claim that a model's
semantic judgment has been mechanically verified.
