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

- **Autopilot Router (`PreInvocation`)** — routes each turn via `gemini-decision-2` into the 7 core engineering workflows (`direct`, `plan`, `grill-me`, `boost`, `goal`, `teamwork`, `swarm`), with trivial-greeting fast-path skip, per-turn dedup, spread-aware complexity confidence & ambiguity gating, session mode stickiness, optional `egm` Goldfish plan audits, and a 3x error-loop guard (leaving native tool tasks like browsing/scheduling/plugins and context compaction to Antigravity).
- **Native-First Phased Swarm (`/podo-swarm`)** — thin verification layer on top of native Antigravity `/swarm` (`channels`, `fork`, `narrator`, `monitor`, `#seq` refs), adding role-based model routing (with fallback chains), worker write-scope locks (`--allowed-files` / `--state-file`), dual-model Arena bake-offs, one context-isolated `interrogator` pass per phase, and 2x `[reject]` dynamic model escalation.
- **3-Axis Verification Stack (`verify-stack` + `Stop`)** — deterministic comment/diff-scoped dead-code/anti-tamper/codified checks plus conditional **Browser QA / Agentic E2E** ([`e2e-inc/e2e`](https://github.com/e2e-inc/e2e) via `--run-e2e` + `browser` subagent / `chrome-devtools`), **TLA+ Formal Verification** ([`everystate`](https://github.com/mattzcarey/everystate) Rust model checker via `--run-tla`, no Java needed, TLC fallback), and **Closed-Loop Learning** (`codify` / `evolve` + `/learn`).
- **Offline Observability, Diagnostics & Receipts** — local JSONL telemetry, offline Gantt DAG dashboard (`podo-dag.html`), role-based token estimates, environment self-checks (`doctor`), GitHub PR verification receipts (`pr-receipt`), and `evolve` rule suggestions with no external services.

## Usage

In Antigravity chat:

```text
/podo-setup               # inspect live quotas and configure role models / gates
/podo-swarm <task>        # run phased parallel DAG swarm explicitly
/podo-swarm arena: <task> # pit arena_a vs arena_b on the same task
```

Or just chat normally — the Autopilot Router activates `swarm`, `plan`, `grill`, `research`, or `clarify` automatically when needed and stays silent on normal turns.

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
PODO_AUTOPILOT=off   # disable PreInvocation routing for this session
PODO_GUARD_MODE=off  # disable Stop hook (useful on untrusted third-party repos)
```

## Development

```bash
python3 -m unittest discover -s tests -v   # unit tests
python3 scripts/eval-autopilot.py          # live golden router eval
```

## License

MIT — see [LICENSE](LICENSE).
