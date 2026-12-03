# Podo Stuff Structural Rules

1. **Deterministic Comment Rule (`no-comments`)**:
   - Do **not** write inline narration comments inside function or method bodies explaining what the code does step-by-step.
   - Do **not** leave commented-out dead code or untracked `TODO` / `FIXME` placeholders.
   - Allowed only: module/file headers, API/function docstrings (`"""..."""`, top-level `/** ... */`, `///`), linter/type directives (`# type:`, `// @ts-`, `# noqa`), and explicit rationale tags (`WHY:`, `INVARIANT:`, `SAFETY:`, `NOTE(popododo):`) for non-obvious constraints.
   - `scripts/podo-guard.py` enforces this deterministically at `Stop` (scoped to edits in the current turn) and before every task handoff.

2. **AST Dead-Code Gate (`[DEAD-CODE]`)**:
   - Do **not** leave unreachable statements after `return`, `raise`, `break`, or `continue`.
   - Do **not** introduce unused imports on added lines (outside `__init__.py`, `__all__`, `TYPE_CHECKING` blocks, or explicit `# noqa` directives).
   - Do **not** leave unused private helper functions (`def _name`, excluding `__*__` dunders).
   - `scripts/podo-guard.py` checks added/modified Python files via `ast` whenever `gates.dead_code_check` is enabled.

3. **3-Axis Verification Stack (Browser QA / e2e · TLA+ everystate · Closed-Loop Learning)**:
   - Run `python3 "$PODO_GUARD" verify-stack --repo . --base <base_ref> --run-tla --run-e2e` at every Phase boundary or major feature wrap-up.
   - **Browser QA / Agentic E2E (`e2e`)**: When frontend/UI files change (`browser_qa.required == true`) or an `e2e` suite (`e2e.config.*` / `*.e2e.*`) exists, run `e2e` (`npx e2e run` / `--run-e2e`) and verify live rendering, interactive flows, console errors, and network requests via `e2e mcp` or the `browser` subagent (`chrome-devtools` / `a11y-debugging`).
   - **TLA+ Formal Verification (`everystate`)**: When concurrency, locks, retries, or state machines change (`tla_plus.required == true`), maintain `specs/*.tla` + `.cfg` and verify invariants with `everystate` (`everystate -json -workers auto`, Rust native, no Java needed; `everystate conform` for trace conformance; TLC fallback if needed) via `--run-tla`.
   - **Closed-Loop Learning (No Soft Prose Rules for Bugs)**: Encode recurring code defects permanently via types/API boundaries or `python3 "$PODO_GUARD" codify ...` (and approve cloned `.podo/checks.json` hashes with `trust --repo .`). For workflow or preference corrections, guide the user to persist them with `/learn`.

4. **Two-Tier Verification Cadence on Native Swarm**:
   - **Tier 1 (Per `builder` Task — 0 LLM tokens)**: Run `podo-guard.py check --repo . --base <base_ref>` plus fast project-local tests after every `builder` task. Fix all script-gate failures before posting readiness.
   - **Tier 2 (Per DAG Phase Boundary — `interrogator` Role)**: Run the context-isolated `interrogator` + `verify-stack` **only once per DAG Phase (Wave)** after all parallel `builder` tasks in that Phase pass Tier 1. Never invoke an LLM verifier per individual micro-task.
