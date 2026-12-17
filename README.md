# podo-stuff

My personal agent harness for Google Antigravity.

Auto-routes prompts to the right workflow, orchestrates parallel swarms, and blocks sloppy code before it lands.

## Install

```bash
agy plugin install https://github.com/popododo0720/podo-stuff
```

Or from a local checkout:

```bash
git clone https://github.com/popododo0720/podo-stuff
cd podo-stuff && python3 install.py   # cross-platform (or ./install.sh on Unix)
```

## What's Inside

- **Autopilot Router (`PreInvocation`)** — routes main-session turns via `gemini-decision-2` into the 7 core engineering workflows (`direct`, `plan`, `grill-me`, `boost`, `goal`, `teamwork`, `swarm`), skipping native subagents (`rootConversationId != conversationId`), trivial greetings, slash commands, and duplicate turns, with spread-aware complexity confidence & ambiguity gating, session mode stickiness, optional `egm` Goldfish audits, and a 3x error-loop guard.
- **Real-Time Lifecycle Hooks (`SessionStart` · `PreToolUse` · `PostToolUse` · `Stop`)** — `SessionStart` stays 0-token when healthy and surfaces stale config/untrusted checks drift; `PreToolUse` blocks catastrophic shell commands (`deny`/`force_ask`) and enforces `PODO_ALLOWED_FILES` / DAG Write-Scope Locks before edits occur; `PostToolUse` uses `overwriteResult` to redact leaked API keys/tokens, compress oversized command logs, and emit immediate per-edit AST/comment/anti-tamper feedback; `Stop` runs final diff-scoped checks and telemetry snapshots.
- **Bundled Native Subagents (`agents/`)** — ships tool-restricted [`podo-scout`](agents/podo-scout/agent.md) (`flash_lite`, read-only reconnaissance) and [`podo-interrogator`](agents/podo-interrogator/agent.md) (`pro`, read-only + verification shell with edit tools stripped).
- **Native-First Phased Swarm (`/podo-swarm`)** — thin verification layer on top of native Antigravity `/swarm` (`channels`, `fork`, `narrator`, `monitor`, `#seq` refs), adding role-based model routing (with fallback chains), worker write-scope locks (`--allowed-files` / `--state-file` / `PODO_ALLOWED_FILES`), dual-model Arena bake-offs, one context-isolated `interrogator` pass per phase, and 2x `[reject]` dynamic model escalation (`swarm{action: "model", ...}`).
- **3-Axis Verification Stack (`verify-stack` + `Stop`)** — deterministic comment/diff-scoped dead-code/anti-tamper/codified checks plus conditional **Browser QA / Agentic E2E** ([`e2e-inc/e2e`](https://github.com/e2e-inc/e2e) via `--run-e2e` + `browser` subagent / `chrome-devtools`), **TLA+ Formal Verification** ([`everystate`](https://github.com/mattzcarey/everystate) Rust model checker via `--run-tla`, no Java needed, TLC fallback), and **Closed-Loop Learning** (`codify` / `evolve` + `/learn`).
- **Offline Observability, Diagnostics & Receipts** — local JSONL telemetry (linked across main + subagent trees via `root_conversation_id`), offline Gantt DAG dashboard (`podo-dag.html`), role-based token estimates, environment self-checks (`doctor`), GitHub PR verification receipts (`pr-receipt`), and `evolve` rule suggestions with no external services.

## Usage

In Antigravity chat:

```text
/podo-setup               # inspect live quotas and configure role models / gates
/podo-swarm <task>        # run phased parallel DAG swarm explicitly
/podo-swarm arena: <task> # pit arena_a vs arena_b on the same task
```

Or just chat normally — the Autopilot Router activates `swarm`, `plan`, `grill-me`, `boost`, `goal`, or `teamwork` automatically when needed and stays silent on normal turns.

## CLI & Configuration

Bundled defaults live in [`podo-config.json`](podo-config.json); `config` updates persist outside the install directory in `$PLUGIN_DATA/podo-config.json` (or `~/.config/podo-stuff/podo-config.json`) so reinstalls never wipe your overrides.

```bash
python3 scripts/podo-guard.py doctor --repo .
python3 scripts/podo-guard.py config --show
python3 scripts/podo-guard.py config --set builder=<model_id>[,<fallback_id>]
python3 scripts/podo-guard.py config --autopilot-model gemini-decision-2
python3 scripts/podo-guard.py config --mode enforce|observe|off
python3 scripts/podo-guard.py config --autopilot on|off
python3 scripts/podo-guard.py check --repo . --allowed-files "src/*"
python3 scripts/podo-guard.py pr-receipt --repo . --base origin/main
python3 scripts/podo-guard.py codify --repo . --id <rule-id> --regex "<pattern>" --fix "<message>"
python3 scripts/podo-guard.py trust --repo .
python3 scripts/podo-guard.py evolve --repo .
```

Session-level overrides:

```bash
PODO_AUTOPILOT=off           # disable PreInvocation routing for this session
PODO_GUARD_MODE=off          # disable SessionStart/PreToolUse/PostToolUse/Stop gates
PODO_SESSION_START=off       # silence SessionStart drift checks only
PODO_PRE_TOOL_GUARD=off      # disable PreToolUse destructive command and write-scope guards
PODO_POST_TOOL_GUARD=off     # disable PostToolUse secret redaction, truncation, and instant lint
PODO_ALLOWED_FILES="src/*"   # enforce real-time PreToolUse + Stop write scope for a worker
```

## Development

```bash
python3 -m unittest discover -s tests -v   # unit tests
python3 scripts/eval-autopilot.py          # live golden router eval
```

## License

MIT — see [LICENSE](LICENSE).
