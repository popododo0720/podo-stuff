# Podo Stuff Structural Rules

1. **Deterministic Comment Rule (`no-comments`)**:
   - Do **not** write inline narration comments inside function or method bodies explaining what the code does step-by-step.
   - Do **not** leave commented-out dead code or untracked `TODO` / `FIXME` placeholders.
   - Preserve non-obvious external protocol, platform, or dependency constraints by prefixing them with `WHY:`, `INVARIANT:`, `SAFETY:`, or `NOTE(popododo):` rather than deleting domain context.
   - Allowed only: module/file headers, API/function docstrings (`"""..."""`, top-level `/** ... */`, `///`), linter/type directives (`# type:`, `// @ts-`, `# noqa`), and explicit rationale tags (`WHY:`, `INVARIANT:`, `SAFETY:`, `NOTE(popododo):`).
   - `scripts/podo-guard.py` enforces this immediately per edit via `PostToolUse` (`overwriteResult`), deterministically at `Stop`, and before every task handoff.

2. **Diff-Scoped AST Dead-Code Gate (`[DEAD-CODE]`) & Anti-Tamper Gate (`[ANTI-TAMPER]`)**:
   - Do **not** leave unreachable statements after `return`, `raise`, `break`, or `continue`.
   - Do **not** introduce unused imports on added lines (outside `__init__.py`, `__all__`, `TYPE_CHECKING` blocks, or explicit `# noqa: <CODE>` directives).
   - Do **not** introduce unused private helper functions (`def _name`, excluding `__*__` dunders).
   - Do **not** bypass gates with bare lint/type suppressions (`# noqa`, `# type: ignore`, `// @ts-ignore`, `// @ts-nocheck`, bare `eslint-disable`) without specific rule codes or `WHY:` rationale, and do **not** add untracked unconditional test skips (`@unittest.skip`, `@pytest.mark.skip`, `it.skip(` without an issue ref or `WHY:`).
   - `scripts/podo-guard.py` scopes `[DEAD-CODE]` and `[ANTI-TAMPER]` checks to added/modified diff lines by default (pass `--full-file` for full-file dead-code audits), surfaces per-edit findings via `PostToolUse` (`overwriteResult`), and masks leaked secrets/tokens before they enter model context.

3. **3-Axis Verification Stack (Browser QA / e2e · TLA+ everystate · Closed-Loop Learning)**:
   - Run `python3 "$PODO_GUARD" verify-stack --repo . --base <base_ref> --run-tla --run-e2e` at every Phase boundary or major feature wrap-up.
   - **Browser QA / Agentic E2E (`e2e`)**: When frontend/UI files change (`browser_qa.required == true`) or an `e2e` suite (`e2e.config.*` / `*.e2e.*`) exists, run `e2e` (`npx e2e run` / `--run-e2e`) and verify live rendering, interactive flows, console errors, and network requests via `e2e mcp` or the `browser` subagent (`chrome-devtools` / `a11y-debugging`).
   - **TLA+ Formal Verification (`everystate`)**: When concurrency, locks, retries, or state machines change (`tla_plus.required == true`), maintain `specs/*.tla` + `.cfg` and verify invariants with `everystate` (`everystate -json -workers auto`, Rust native, no Java needed; `everystate conform` for trace conformance; TLC fallback if needed) via `--run-tla`.
   - **Closed-Loop Learning (No Soft Prose Rules for Bugs)**: Encode recurring code defects permanently via types/API boundaries or `python3 "$PODO_GUARD" codify ...` (and approve cloned `.podo/checks.json` hashes with `trust --repo .`). For workflow or preference corrections, guide the user to persist them with `/learn`.

4. **Real-Time Safety + Two-Tier Verification Cadence on Native Swarm**:
   - **Pre-Execution Guard (`PreToolUse`)**: Blocks catastrophic shell commands (`deny` / `force_ask`) and enforces `PODO_ALLOWED_FILES` / DAG Write-Scope Locks before a tool mutates out-of-scope files.
   - **Tier 1 (Per `builder` Task — 0 LLM tokens)**: Run `podo-guard.py check --repo . --base <base_ref> --state-file <state.json> --worker <name>` plus fast project-local tests after every `builder` task to enforce write scope and deterministic gates before posting readiness.
   - **Tier 2 (Per DAG Phase Boundary — `interrogator` Role)**: Run the context-isolated `podo-interrogator` (`pro`, read-only + verification shell) + `verify-stack` **only once per DAG Phase (Wave)** after all parallel `builder` tasks in that Phase pass Tier 1. Never invoke an LLM verifier per individual micro-task.
