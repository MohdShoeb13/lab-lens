# CLAUDE.md — LabLens Project & Global Behavioral Rules

## 1. Project Context & Commands

Refer to [AGENTS.md](./AGENTS.md) and [ARCHITECTURE.md](./ARCHITECTURE.md) for LabLens's deterministic-core invariants, API boundaries, and clinical safety rules.

- **Test suite:** `.\.venv\Scripts\python.exe -m pytest -q` (105 tests, zero API keys required)
- **Frontend check:** `cd frontend; npx tsc -b; npm run build`
- **Golden evals:** `.\.venv\Scripts\python.exe -m evals.run_evals`

## 2. Global Behavioral Rules Active During Build & Review

*(Sanitized snapshot of the user's global `~/.claude/CLAUDE.md` that governed Claude Code sessions on this project.)*

### Scope & Local Project Override
- **Local Commands:** Refer to local repository configuration files for build, test, lint, and formatting commands.
- **Precedence:** Local project instructions override or extend global behavioral guidelines where repo conventions apply.

### Documentation & Dependency Management
- **Outdated Knowledge Assumption:** Always assume pre-existing understanding of dependencies, libraries, and frameworks may be outdated.
- **Context7 MCP Usage:** Use the `context7` MCP tool to fetch up-to-date documentation and API patterns before implementing changes involving external libraries (e.g., FastAPI, Pydantic v2, Recharts, `@react-three/fiber`). Fall back to web search/fetch if needed.

### Task Scope & Quality Guardrails
- **Preserve Tests:** Never edit or alter existing tests to pass without explicit authorization.
- **Simple English & Concise Output:** Lead with outcomes and evidence; match written artifacts to substance without filler.
- **Reversibility & Safety:** Never run destructive git commands (`git push --force`, `git reset --hard`, rewriting published history) or commit secrets (`.env`, API keys, tokens).
- **Grounding:** Admit uncertainty rather than guessing; verify every fix against real test/probe output.
