# `.agents/` — Workflow Skills Active During Build & Review

These skill definitions live in the developer's global agent environment (`~/.agents/skills/`) and were invoked during LabLens ideation, testing, and adversarial code review:

- [`skills/grilling/SKILL.md`](./skills/grilling/SKILL.md) — Stress-testing problem framing, clinical invariants, and scope decisions one branch at a time (`/grill-me`, used in [Session 01](../docs/ai-sessions/01-ideation-architecture-and-initial-build.md)).
- [`skills/code-review/SKILL.md`](./skills/code-review/SKILL.md) — Two-axis (Standards + Spec) adversarial review baseline used to audit AI-generated diffs ([REVIEW.md](../REVIEW.md)).
- [`skills/tdd/SKILL.md`](./skills/tdd/SKILL.md) — Red-green-refactor testing at public seams without implementation coupling or tautological assertions.
