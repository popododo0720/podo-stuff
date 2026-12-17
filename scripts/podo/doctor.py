#!/usr/bin/env python3
"""Operational diagnostics (`doctor`) and GitHub PR verification receipt formatting (`pr-receipt`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from podo.autopilot import DEFAULT_AUTOPILOT_CONFIG, resolve_gemini_api_key
from podo.common import (
    PLUGIN_ROOT,
    is_checks_file_trusted,
    load_json_dict,
    resolve_user_config_path,
)
from podo.verify import (
    detect_e2e_suite,
    detect_tla_specs,
    find_e2e_command,
    find_tlc_command,
    is_everystate_command,
)


def has_required_command_check(checks_path: Path) -> bool:
    """Return True if .podo/checks.json defines at least one required_command entry."""
    data = load_json_dict(checks_path)
    entries = data.get("checks")
    if not isinstance(entries, list):
        return False
    return any(isinstance(item, dict) and item.get("type") == "required_command" for item in entries)


def run_doctor(
    repo: Path,
    config_path: Path,
    cfg: dict[str, Any],
    *,
    explicit_config: bool = False,
) -> dict[str, Any]:
    """Inspect podo-stuff config, API readiness, hooks, verification engines, and trust state."""
    warnings: list[str] = []
    errors: list[str] = []

    ap_raw = cfg.get("autopilot") if isinstance(cfg.get("autopilot"), dict) else {}
    ap_enabled = bool(ap_raw.get("enabled", True))
    ap_model = str(ap_raw.get("model") or DEFAULT_AUTOPILOT_CONFIG["model"]).strip()
    api_key_ready = bool(resolve_gemini_api_key())

    user_cfg_path = resolve_user_config_path()
    user_cfg_exists = user_cfg_path.is_file()
    user_ap_model = ""
    if user_cfg_exists:
        user_raw = load_json_dict(user_cfg_path)
        user_ap = user_raw.get("autopilot")
        if isinstance(user_ap, dict) and isinstance(user_ap.get("model"), str):
            user_ap_model = user_ap["model"].strip()

    if ap_model == "gemini-decision-1":
        shadow_note = (
            f" (overridden by {user_cfg_path})"
            if not explicit_config and user_ap_model == "gemini-decision-1"
            else ""
        )
        warnings.append(
            f"Autopilot uses legacy 'gemini-decision-1'{shadow_note}; upgrade with "
            "`python3 scripts/podo-guard.py config --autopilot-model gemini-decision-2`."
        )

    if ap_enabled and not api_key_ready:
        warnings.append(
            "Autopilot is enabled but GEMINI_API_KEY / GOOGLE_API_KEY / ~/.config/gemini-api/config.yaml is unset "
            "(PreInvocation fails open to direct mode)."
        )

    gates_raw = cfg.get("gates") if isinstance(cfg.get("gates"), dict) else {}
    gates_info = {
        "stop_hook_mode": str(gates_raw.get("stop_hook_mode", "enforce")),
        "dead_code_check": bool(gates_raw.get("dead_code_check", True)),
        "anti_tamper_check": bool(gates_raw.get("anti_tamper_check", True)),
        "session_start_doctor": bool(gates_raw.get("session_start_doctor", True)),
        "pre_tool_guard": bool(gates_raw.get("pre_tool_guard", True)),
        "post_tool_guard": bool(gates_raw.get("post_tool_guard", True)),
    }

    tlc_cmd = find_tlc_command(repo)
    tla_engine = "everystate" if is_everystate_command(tlc_cmd) else ("tlc" if tlc_cmd is not None else "none")
    tla_specs = detect_tla_specs(repo)
    if tla_specs and tlc_cmd is None:
        warnings.append(
            f"Found {len(tla_specs)} .tla spec(s) in repo but neither `everystate` nor `tlc` is available."
        )

    e2e_cmd = find_e2e_command(repo)
    e2e_suite = detect_e2e_suite(repo)
    has_e2e_suite = bool(e2e_suite["config"] or e2e_suite["test_files"])
    if has_e2e_suite and e2e_cmd is None:
        warnings.append("Detected an e2e test suite in repo, but the `e2e` CLI is not installed.")

    checks_path = repo / ".podo" / "checks.json"
    checks_exists = checks_path.is_file()
    checks_trusted = is_checks_file_trusted(checks_path) if checks_exists else False
    if checks_exists and has_required_command_check(checks_path) and not checks_trusted:
        warnings.append(
            f"{checks_path} has required_command checks that are not trusted yet; run "
            f"`python3 scripts/podo-guard.py trust --repo {repo}` to enable them."
        )

    guard_script = PLUGIN_ROOT / "scripts" / "podo-guard.py"
    autopilot_script = PLUGIN_ROOT / "scripts" / "podo-autopilot.py"
    hooks_ok = guard_script.is_file() and autopilot_script.is_file()
    if not guard_script.is_file():
        errors.append(f"Missing guard entrypoint: {guard_script}")
    if not autopilot_script.is_file():
        errors.append(f"Missing autopilot entrypoint: {autopilot_script}")

    expected_agents = ("podo-scout", "podo-interrogator")
    bundled_agents: list[str] = []
    missing_agents: list[str] = []
    for agent_name in expected_agents:
        agent_md = PLUGIN_ROOT / "agents" / agent_name / "agent.md"
        if agent_md.is_file():
            bundled_agents.append(agent_name)
        else:
            missing_agents.append(agent_name)
    agents_ok = len(missing_agents) == 0
    if not agents_ok:
        warnings.append(f"Missing bundled subagent definition(s): {', '.join(missing_agents)}")

    return {
        "ok": len(errors) == 0,
        "repo": str(repo),
        "autopilot_model": ap_model,
        "warnings": warnings,
        "errors": errors,
        "checks": {
            "autopilot": {
                "enabled": ap_enabled,
                "model": ap_model,
                "api_key_ready": api_key_ready,
            },
            "gates": gates_info,
            "tla_checker": {
                "available": tlc_cmd is not None,
                "engine": tla_engine,
                "specs": tla_specs,
            },
            "e2e_cli": {
                "available": e2e_cmd is not None,
                "suite": e2e_suite,
            },
            "checks_trust": {
                "checks_file_exists": checks_exists,
                "trusted": checks_trusted,
                "path": str(checks_path),
            },
            "hooks": {
                "ok": hooks_ok,
                "podo_guard_exists": guard_script.is_file(),
                "podo_autopilot_exists": autopilot_script.is_file(),
            },
            "agents": {
                "ok": agents_ok,
                "bundled": bundled_agents,
            },
            "config_paths": {
                "bundled": str(config_path),
                "user_override": str(user_cfg_path),
                "user_override_exists": user_cfg_exists,
            },
        },
    }


def format_doctor_report(report: dict[str, Any]) -> str:
    """Render a concise terminal summary of podo-guard doctor diagnostics."""
    checks = report.get("checks") or {}
    ap = checks.get("autopilot") or {}
    gates = checks.get("gates") or {}
    tla = checks.get("tla_checker") or {}
    e2e = checks.get("e2e_cli") or {}
    trust = checks.get("checks_trust") or {}
    hooks = checks.get("hooks") or {}
    agents = checks.get("agents") or {}
    cfg_paths = checks.get("config_paths") or {}

    lines = [
        "=== Podo Doctor ===",
        f"Status: {'OK' if report.get('ok') else 'ERROR'} | Repo: {report.get('repo')}",
        f"Autopilot: enabled={ap.get('enabled')} model={ap.get('model')} api_key_ready={ap.get('api_key_ready')}",
        (
            f"Gates: stop_hook_mode={gates.get('stop_hook_mode')} "
            f"dead_code={gates.get('dead_code_check')} anti_tamper={gates.get('anti_tamper_check')} "
            f"session_start={gates.get('session_start_doctor')} "
            f"pre_tool={gates.get('pre_tool_guard')} post_tool={gates.get('post_tool_guard')}"
        ),
        f"TLA+ Checker: available={tla.get('available')} engine={tla.get('engine')} specs={len(tla.get('specs') or [])}",
        (
            f"E2E CLI: available={e2e.get('available')} "
            f"tests={len((e2e.get('suite') or {}).get('test_files') or [])}"
        ),
        f"Checks Trust: exists={trust.get('checks_file_exists')} trusted={trust.get('trusted')}",
        (
            f"Hooks: ok={hooks.get('ok')} | Agents: ok={agents.get('ok')} "
            f"({', '.join(agents.get('bundled') or []) or 'none'}) | "
            f"User Override: exists={cfg_paths.get('user_override_exists')}"
        ),
    ]
    for warn in report.get("warnings") or []:
        lines.append(f"WARN: {warn}")
    for err in report.get("errors") or []:
        lines.append(f"ERR:  {err}")
    return "\n".join(lines)


def format_pr_receipt(receipt: dict[str, Any]) -> str:
    """Format a GitHub-ready Markdown verification receipt from Tier-1 and Verification Stack data."""
    commit = str(receipt.get("commit") or "unknown")
    base_ref = str(receipt.get("base_ref") or "working-tree")
    changed_files = list(receipt.get("changed_files") or [])
    violations = list(receipt.get("violations") or [])
    stack = receipt.get("verification_stack") or {}
    dag_summary = receipt.get("dag_summary")

    tier1_status = "PASS" if not violations else f"FAIL ({len(violations)})"
    bqa = stack.get("browser_qa") or {}
    bqa_e2e = bqa.get("e2e") or {}
    bqa_files = bqa.get("matched_files") or []
    bqa_has_e2e = bool(bqa_e2e.get("config") or bqa_e2e.get("test_files"))
    bqa_status = (
        "REQUIRED"
        if bqa.get("required")
        else (f"e2e:{bqa_e2e.get('status')}" if bqa_has_e2e else "optional")
    )
    bqa_detail = (
        f"ui_files={len(bqa_files)}, e2e_status={bqa_e2e.get('status', 'skipped')}"
        if (bqa.get("required") or bqa_has_e2e)
        else "No UI or e2e changes"
    )

    tla = stack.get("tla_plus") or {}
    tlc = tla.get("tlc") or {}
    tla_engine = tlc.get("engine") or "none"
    tla_status = (
        f"{tlc.get('status', 'pending')} ({tla_engine})"
        if tla.get("required")
        else "optional"
    )
    tla_detail = (
        f"specs={len(tla.get('specs') or [])}, stateful_files={len(tla.get('stateful_files') or [])}"
        if tla.get("required")
        else "No .tla specs or stateful changes"
    )

    learn = stack.get("learn_loop") or {}
    learn_suggestions = learn.get("codify_suggestions") or []
    learn_stale = learn.get("stale_rules") or []
    learn_status = "action-recommended" if learn.get("recommended") else "clean"
    learn_detail = f"codify_suggestions={len(learn_suggestions)}, stale_rules={len(learn_stale)}"

    lines = [
        "## Podo Verification Receipt",
        "",
        "| Check | Status | Details |",
        "| :--- | :--- | :--- |",
        f"| **Commit** | `{commit}` | Base: `{base_ref}` · Changed files: `{len(changed_files)}` |",
        f"| **Tier-1 Guard (`podo-guard.py check`)** | `{tier1_status}` | `no-comments` · `[DEAD-CODE]` · `[ANTI-TAMPER]` · `codified` |",
        f"| **Browser QA / E2E** | `{bqa_status}` | {bqa_detail} |",
        f"| **TLA+ Formal Check** | `{tla_status}` | {tla_detail} |",
        f"| **Learn Loop** | `{learn_status}` | {learn_detail} |",
    ]
    if isinstance(dag_summary, dict) and dag_summary:
        lines.append(
            f"| **Swarm DAG** | `{dag_summary.get('verified_nodes', 0)}/{dag_summary.get('nodes', 0)} verified` | "
            f"phases={dag_summary.get('phases', 0)}, interrogator_calls={dag_summary.get('interrogator_calls', 0)} |"
        )
    if violations:
        lines.append("")
        lines.append("### Gate Violations")
        for viol in violations[:10]:
            lines.append(f"- `{viol}`")
    return "\n".join(lines)
