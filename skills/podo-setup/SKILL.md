---
name: podo-setup
description: >-
  Inspect live Antigravity model quotas and configure modular role-based model
  routing (scout, builder, arena_a, arena_b, interrogator, monitor), Stop hook
  mode, 2x reject escalation, Autopilot Router guards, checks.json hash trust,
  rule evolution, and telemetry settings for podo-stuff. Use when the user
  invokes /podo-setup or asks to inspect, override, reset, or tune settings for
  /podo-swarm.
---

# Podo Setup — Live Quota, Role Routing, Gate Mode & Telemetry Helper

Manage effective `podo-stuff` configuration dynamically using live Antigravity model quotas. Bundled defaults live in `podo-config.json` (`default_roles`, `gates`, `telemetry`, `autopilot`), while user overrides persist outside the plugin install directory at `$PLUGIN_DATA/podo-config.json` (or `~/.config/podo-stuff/podo-config.json` when `PLUGIN_DATA` is unset) so reinstalls never wipe custom settings. Always read active `roles`, `default_roles`, `gates`, `telemetry`, and `autopilot` via `config --show` rather than assuming fixed model names.

## Roles

| Role | Purpose | Default Model |
| :--- | :--- | :--- |
| `scout` | Fast codebase exploration and dependency mapping (or bundled `podo-scout`) | `gemini-4-hydrogen-medium` |
| `builder` | Parallel implementation workers (`workspace: "share"`; single-model avoids nested Orchestrator overhead) | `gemini-4-neon-high` |
| `arena_a` | Primary contender in Arena bake-offs | `gemini-4-neon-high` |
| `arena_b` | Independent cross-pool contender in Arena bake-offs | `claude-opus-5-5-medium` |
| `interrogator` | Per-DAG-Phase context-isolated batch verifier (`podo-interrogator`) | `claude-opus-5-5-medium` |
| `monitor` | Low-cost swarm stall watcher | `gemini-4-hydrogen-low` |

## Gates, Escalation, Trust & Rule Evolution

- `gates.stop_hook_mode`: `enforce` (blocks Stop on violations), `observe` (logs warnings without blocking), or `off`.
- `gates.session_start_doctor`: `true`/`false` — checks stale `gemini-decision-1` overrides and untrusted `.podo/checks.json` once at `SessionStart` (0 tokens when healthy).
- `gates.pre_tool_guard`, `gates.pre_tool_destructive_guard`, `gates.pre_tool_write_scope`: `PreToolUse` guards blocking destructive shell commands (`deny` / `force_ask`) and enforcing `PODO_ALLOWED_FILES` / DAG Write-Scope Locks before edits execute.
- `gates.post_tool_guard`, `gates.post_tool_redact_secrets`, `gates.post_tool_instant_lint`, `gates.post_tool_truncate_chars`: `PostToolUse` (`overwriteResult`) secret redaction, oversized `run_command` log compression (default `24000` chars), and immediate per-edit lint warnings.
- `gates.max_rejects_before_escalation` (`2`) & `gates.escalation_role` (`"interrogator"`): After 2 consecutive `[reject]` cycles on the same task, `/podo-swarm` escalates the stuck worker in-place via `swarm{action: "model", name: "<builder>|all", model: "<roles[gates.escalation_role]>"}` or adaptively replans (Arena mode / DAG node split).
- **Opt-In `.podo/checks.json` Trust (`trust`)**: `required_command` shell hooks in `.podo/checks.json` are skipped unless that file's SHA-256 hash is approved in `$PLUGIN_DATA/trusted-checks.json` (or `~/.config/podo-stuff/trusted-checks.json`) via `podo-guard.py trust --repo <repo>` (or `PODO_TRUST_CHECKS=1`). Rules created with `podo-guard.py codify` are trusted automatically.
- **Closed-Loop Rule Evolution (`evolve`)**: `podo-guard.py evolve --repo <repo>` analyzes historical gate-failure telemetry (`--min-count`, `--stale-days`, `--json`) to suggest recurring-defect rules to `codify` and flag stale checks without creating `.podo/`.

## Telemetry & Anomaly Configuration

`podo-config.json` stores observability defaults under `"telemetry"`:

- `telemetry.enabled`: Toggle structured JSONL telemetry emission and snapshot estimation (`true` / `false`).
- `telemetry.role_avg_tokens`: Per-role average token baselines (`scout`, `builder`, `arena_a`, `arena_b`, `interrogator`, `monitor`) used by `telemetry report`, `telemetry snapshot`, and the `podo-dag.html` Observability panel to estimate role spend and Tier-1 saved tokens.
- `telemetry.anomaly_thresholds`:
  - `interrogator_calls_per_phase_warn`: Triggers `HIGH_INTERROGATOR_CHURN` when `interrogator_calls / max(1, phases)` meets or exceeds this threshold.
  - `gate_fail_rate_warn`: Triggers `HIGH_GATE_FAIL_RATE` when the deterministic gate failure rate meets or exceeds this threshold.
  - `interrogator_history_multiplier_warn`: Triggers `INTERROGATOR_SPIKE_VS_HISTORY` when current session `interrogator_calls` meets or exceeds `multiplier * historical_avg` across prior `.podo/snapshots/*.json`.

## Autopilot Router (`PreInvocation` + `gemini-decision-2`)

`podo-config.json` includes `"autopilot"` settings for automatic intent routing via the Gemini Decisions API (`gemini-decision-2`, 0 output tokens, full `[0, 1]` `noul` probabilities, spread-aware `score` confidence); native subagents (`rootConversationId != conversationId`) skip Autopilot automatically:

- `autopilot.enabled`: Toggle the `PreInvocation` router (`true` / `false`, or `PODO_AUTOPILOT=off` per session).
- `autopilot.model`: Decisions model ID (`gemini-decision-2` by default).
- `autopilot.confidence_threshold`: Minimum confidence (`0.65`) required before injecting an engineering workflow route (`plan`, `grill-me`, `boost`, `goal`, `teamwork`, `swarm`; `direct` passes through silently, trivial standalone greetings skip API latency via fast-path, and native tool tasks or context compaction stay with Antigravity).
- `autopilot.complexity_confidence_min`: Minimum spread-aware `complexity` confidence (`0.55`) required before launching `swarm` directly (dispersed complexity confidence falls back to `plan` first).
- `autopilot.arena_threshold`: Minimum `needs_arena` probability (`0.70`) to recommend dual-model Arena competition during auto-swarm.
- `autopilot.error_loop_threshold`: Trailing consecutive `ERROR` tool-step threshold (`3`) that triggers an error-loop warning to stop thrashing and switch strategy.
- `autopilot.show_banner`: Instruct the assistant to display a concise one-line status banner at the top of its reply when auto-routing activates.
- Credentials resolve automatically from `GEMINI_API_KEY`, `GOOGLE_API_KEY`, or `~/.config/gemini-api/config.yaml` (fails open silently if unset).

## Procedure

1. **Fetch Live Quotas & Run Diagnostics**:
   - Call `swarm{action: "models", all: true}` to inspect currently available model IDs, `quota_remaining`, and `quota_resets`.
2. **Resolve `podo-guard.py` Portably & Read Active Config**:
   - Resolve `PODO_GUARD` without hardcoding a single install path and inspect effective settings (bundled defaults merged with `$PLUGIN_DATA/podo-config.json` or `~/.config/podo-stuff/podo-config.json`):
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
     python3 "$PODO_GUARD" doctor --repo .
     python3 "$PODO_GUARD" config --show
     ```
     ```powershell
     # Windows PowerShell
     $PODO_GUARD = @("$env:PLUGIN_ROOT\scripts\podo-guard.py", "$HOME\.gemini\config\plugins\podo-stuff\scripts\podo-guard.py", ".\scripts\podo-guard.py") | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
     python3 $PODO_GUARD doctor --repo .
     python3 $PODO_GUARD config --show
     ```
   - Read `roles`, `default_roles`, `gates` (`stop_hook_mode`, `dead_code_check`, `anti_tamper_check`, `session_start_doctor`, `pre_tool_guard`, `post_tool_guard`, `post_tool_redact_secrets`, `post_tool_instant_lint`, `post_tool_truncate_chars`, `max_rejects_before_escalation`, `escalation_role`), `autopilot` (`enabled`, `model`, `complexity_confidence_min`, `error_loop_threshold`), `autopilot_api_key_ready`, `agents` (from `doctor`), and `telemetry` (`role_avg_tokens`, `anomaly_thresholds`) dynamically from the JSON output.
3. **Present Routing, Gate & Telemetry Summary**:
   - Show the user a concise markdown table with each role (`scout`, `builder`, `arena_a`, `arena_b`, `interrogator`, `monitor`), its active model ID (or fallback chain) from `roles`, its default model ID from `default_roles`, its `telemetry.role_avg_tokens` baseline, and its live `quota_remaining` / reset window.
   - Display `gates.stop_hook_mode` (`enforce`, `observe`, or `off`), `gates.dead_code_check`, `gates.anti_tamper_check`, `gates.session_start_doctor`, `gates.pre_tool_guard`, `gates.post_tool_guard`, `gates.max_rejects_before_escalation` / `gates.escalation_role`, `autopilot.model`, `autopilot.error_loop_threshold`, `telemetry.enabled`, and `telemetry.anomaly_thresholds`.
4. **Apply Changes (When Requested)**:
   - Override any role ad hoc or assign a comma-separated fallback chain (writes to persistent user config in `$PLUGIN_DATA/podo-config.json` or `~/.config/podo-stuff/podo-config.json`; verify `<model_id>` exists in `swarm{action: "models", all: true}` first):
     ```bash
     python3 "$PODO_GUARD" config --set <role>=<model_id>[,<fallback_model_id>]
     ```
   - Switch or pin the Autopilot Decisions model (`gemini-decision-2` or `gemini-decision-1`):
     ```bash
     python3 "$PODO_GUARD" config --autopilot-model gemini-decision-2
     ```
   - Reset all active `roles` back to `default_roles`:
     ```bash
     python3 "$PODO_GUARD" config --reset
     ```
   - Toggle the `Stop` hook mode (`enforce`, `observe`, or `off`):
     ```bash
     python3 "$PODO_GUARD" config --mode enforce|observe|off
     ```
   - Toggle the `PreInvocation` Autopilot Router (`on` or `off`):
     ```bash
     python3 "$PODO_GUARD" config --autopilot on|off
     ```
   - Approve the current SHA-256 hash of a repository's `.podo/checks.json` so its `required_command` checks can run:
     ```bash
     python3 "$PODO_GUARD" trust --repo .
     ```
   - Analyze recurring gate failures and stale rules for closed-loop rule evolution:
     ```bash
     python3 "$PODO_GUARD" evolve --repo .
     ```
   - Tune `gates`, `autopilot`, or `telemetry` thresholds in the persistent user config (`$PLUGIN_DATA/podo-config.json` or `~/.config/podo-stuff/podo-config.json`, or pass `--config <path>` to target a specific config file).
   - Re-run `python3 "$PODO_GUARD" doctor --repo .` and `python3 "$PODO_GUARD" config --show` to confirm the updated configuration cleanly.
