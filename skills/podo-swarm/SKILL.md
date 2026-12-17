---
name: podo-swarm
description: >-
  Verification-first thin layer on top of native Antigravity /swarm. Delegates
  core swarm mechanics (channels, fork, narrator, monitor, #seq board refs,
  tasks sharding) to native Antigravity swarm while adding modular role-based
  model routing, Tier-1 zero-token podo-guard.py gates, Phase-boundary 3-axis
  Verification Stack (Browser QA, TLA+ TLC, Closed-Loop Learning), Arena
  bake-offs, and 2x reject model escalation.
---

# Podo Swarm — Native Swarm + 3-Axis Verification Layer

Build directly on top of **native Antigravity `swarm`** (`swarm`, `post_message`, `read_board`, `swarm_wait`) — do **not** duplicate or override native swarm mechanics. Use native `fork`, `channels`, `narrator`, `monitor`, `tasks`/`n` sharding, and `#seq` board references as the default orchestration engine, and layer **Podo's 4 engineering guardrails** on top:

1. **Role-based model routing** from `podo-config.json` (`scout`, `builder`, `arena_a`, `arena_b`, `interrogator`, `monitor`)
2. **Tier-1 0-token deterministic gate** (`podo-guard.py check --base <BASE_SHA> --run-verify`) per task
3. **Tier-2 Phase-boundary Verification Stack** (`podo-guard.py verify-stack` → `interrogator` diff/test proof + conditional **Browser QA** via `browser` subagent + conditional **TLA+** TLC check)
4. **2x `[reject]` model escalation & Closed-Loop Learning** (`swarm{action:"model"}`, `podo-guard.py codify` / `evolve`, `/learn`)

---

## Plan Mode Compatibility

When running inside a two-phase Plan Mode turn:
1. Complete **Step 0** (load `podo-config.json` active role models and record `BASE_SHA`) and design strictly disjoint file-ownership DAG phases during planning.
2. Put explicit `podo-swarm` execution instructions (`dag init`, native `swarm(action="add")` for parallel `builder` workers, Tier-1 `podo-guard.py`, and Phase-boundary `interrogator` + `verify-stack`) inside `exit_plan_mode` so execution spawns real swarm workers.
3. Never display the `🐝 **[Podo Autopilot · Swarm]**` banner unless at least one swarm worker was actually spawned or coordinated during the turn.

---

## Step 0: Resolve `podo-guard.py` & Load Active Role Models

```bash
# POSIX shell
PODO_GUARD=""
for candidate in \
  "${PLUGIN_ROOT}/scripts/podo-guard.py" \
  ~/.gemini/config/plugins/podo-stuff/scripts/podo-guard.py \
  ~/.gemini/antigravity-cli/plugins/podo-stuff/scripts/podo-guard.py \
  ./scripts/podo-guard.py; do
  if [ -f "$candidate" ]; then PODO_GUARD="$candidate"; break; fi
done
python3 "$PODO_GUARD" config --show
BASE_SHA="$(git rev-parse HEAD)"
```
```powershell
# Windows PowerShell
$PODO_GUARD = @("$env:PLUGIN_ROOT\scripts\podo-guard.py", "$HOME\.gemini\config\plugins\podo-stuff\scripts\podo-guard.py", ".\scripts\podo-guard.py") | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
python3 $PODO_GUARD config --show
$BASE_SHA = (git rev-parse HEAD).Trim()
```

Resolve worker models strictly from `roles` (`scout`, `builder`, `arena_a`, `arena_b`, `interrogator`, `monitor`) and escalation config from `gates`. Pass both `BASE_SHA` and `PODO_GUARD` explicitly in every worker brief.

---

## Step 1: Choose Orchestrator & Partition Disjoint Phases on Native Swarm

1. **Match the right native orchestrator**:
   - Hard single-module bug, race condition, or subtle algorithm -> prefer native `/boost` (iterative implement -> challenge -> fix -> re-verify pipeline).
   - Multi-milestone, long-horizon repo migration with scoping interview -> prefer native `/teamwork`.
   - Broad multi-file parallel feature or refactor -> continue with `/podo-swarm`.
2. **Scout only if unfamiliar**: Spawn 1–2 `podo-scout` workers (`agents/podo-scout/agent.md`, `flash_lite`, read-only `read_file` tool allowlist, `workspace: "inherit"`) to map target files, test commands, and ownership boundaries.
3. **Disjoint file ownership**: Never let two `builder` workers in the same Phase edit the same file. Use `workspace: "share"` for concurrent authors (or fall back to `workspace: "inherit"` paired with strict `--state-file` / `--allowed-files` / `PODO_ALLOWED_FILES` real-time `PreToolUse` Write-Scope Lock on remote devbox VMs where `share`/`branch` is unavailable), `channels` when > 6 workers span independent areas, `fork` when context is warm, and `narrator`/`monitor` when those native skills are available.
4. **Optional Goldfish Plan Review**: For high-risk architectural swarms, run `egm-design`, `egm-zoom-out`, and `egm-implementation-readiness` in parallel before spawning builders.
5. **Initialize Offline DAG Dashboard**:
   ```bash
   python3 "$PODO_GUARD" dag init \
     --state-file "<artifact_dir>/podo-dag.state.json" \
     --md-out "<artifact_dir>/podo-dag.md" \
     --html-out "<artifact_dir>/podo-dag.html" \
     --title "<Swarm Goal>" \
     --phases-json '<phases_json>'
   ```

---

## Step 2: Two-Tier Verification Cadence + 3-Axis Verification Stack

### Tier 1 — Per-Task Real-Time & Deterministic Gate (0 LLM Tokens)
Every `builder` (`model: <roles.builder>`, `workspace: "share"` or `"inherit"` with `PreToolUse` + `check` Write-Scope Lock) must:
- Edit only its assigned files, obeying `no-comments`, `[DEAD-CODE]`, `[ANTI-TAMPER]`, and `[WRITE-SCOPE]` (enforced immediately per edit via `PreToolUse` / `PostToolUse` `overwriteResult`).
- Run `podo-guard.py check --repo . --base <BASE_SHA> --phase phase-N --worker <name> --role builder --state-file <artifact_dir>/podo-dag.state.json --run-verify` (or pass `--allowed-files "<globs>"`) plus fast local tests, fixing all failures itself before posting.
- Commit in its shared workspace and post only:
  ```text
  @interrogator [phase-N-ready] task=<task-id> branch=<branch> base=<BASE_SHA> cmd="<verify-cmd>" exit=0
  ```

### Tier 2 — Per-Phase Context-Isolated `Interrogator` + Verification Stack (1 Run per Phase)
Add **one** `podo-interrogator` (`agents/podo-interrogator/agent.md`, `model: <roles.interrogator>`, `workspace: "inherit"`, strictly read-only + verification shell with no edit tools) that stays silent until **all** builders in Phase `N` post `[phase-N-ready]`, then verifies strictly against **contract + git diff + real execution proof**:

1. **Deterministic Diff & Structural Check**:
   ```bash
   python3 "$PODO_GUARD" check --repo <workspace> --base <BASE_SHA> --phase phase-N --worker interrogator --role interrogator --run-verify
   python3 "$PODO_GUARD" verify-stack --repo <workspace> --base <BASE_SHA> --run-tla --run-e2e --json
   ```
2. **Axis 1 — Browser QA & Agentic E2E (`e2e`, Conditional on UI / E2E Changes)**:
   - Whenever `verify-stack` reports `browser_qa.required == true` (frontend/HTML/CSS/JSX/TSX/client edits) or an `e2e` suite (`e2e.config.*` / `*.e2e.*`) exists, run `npx e2e run` (`--run-e2e`, or `--e2e-strict-cache` for deterministic replay) and verify live rendering, interactive user flows, console errors, and network requests using `e2e mcp` or the **`browser` subagent** (`invoke_subagent{TypeName: "browser"}`, plus `chrome-devtools` / `a11y-debugging` as needed) before approving the phase.
3. **Axis 2 — TLA+ Formal Verification (`everystate`, Conditional on Stateful/Concurrency Changes)**:
   - Whenever `verify-stack` reports `tla_plus.required == true` (`.tla` specs exist or backend locks/queues/retries/state-machines changed), verify `everystate` model checks pass (`--run-tla`, runs `everystate -json -workers auto` natively in Rust without Java; falls back to TLC if `everystate` is absent). If stateful code changed without a spec, require a `specs/<module>.tla` + `.cfg` specification (or `everystate conform` trace check / deterministic property test) for safety/liveness invariants.
4. **Axis 3 — Closed-Loop Learning (`codify` + `/learn`)**:
   - On any `[reject]`, require a permanent structural guardrail (type/API boundary, `podo-guard.py codify`, CI linter, or `specs/*.tla`) — never prose-only reminders.
   - At completion, inspect `learn_loop` from `verify-stack` / `evolve`: `codify` recurring code defects and recommend `/learn` to the user for recurring workflow or preference corrections.

### 2x `[reject]` Escalation & Arena Mode
- **1st `[reject]`**: Responsible `builder` fixes in-place and resubmits.
- **2nd consecutive `[reject]` (`>= gates.max_rejects_before_escalation`)**: Wake `@coordinator` to either escalate in-place via `swarm{action: "model", name: "<builder>|all", model: "<roles[gates.escalation_role]>"}` (Antigravity CLI v1.5.31+ directly revives stopped workers onto the new model without an extra wakeup turn) or switch to **Arena mode** (`roles.arena_a` vs `roles.arena_b`, both passing Tier 1 before one `interrogator` verdict).

---

## Step 3: Phase-Boundary Sync & Wrap-Up

1. Set `swarm{action: "title", title: "podo-swarm: <goal>"}` and always include the exact `open_board` string returned by `swarm` plus `[podo-dag.html](file://<artifact_dir>/podo-dag.html)`.
2. Batch DAG updates strictly at Phase boundaries using `dag update --set-nodes ...`.
3. Merge verified branches into the main workspace before killing finished builders (never kill `monitor` or `narrator` early).
4. After the final Phase passes: post `[done] <summary>` (no `@mention`), run final `check --run-verify` + `verify-stack --run-tla` + `pr-receipt --base <BASE_SHA>` + `telemetry snapshot` / `telemetry report`, and include the verification receipt when reporting results or opening a PR.
