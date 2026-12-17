#!/usr/bin/env python3
"""Antigravity SessionStart, PreToolUse, and PostToolUse lifecycle hook handlers for podo-stuff."""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable

from podo.autopilot import AUTOPILOT_SKIP_ROLES
from podo.common import (
    DEFAULT_CONFIG_PATH,
    extract_conversation_ids,
    load_effective_config,
)
from podo.gates import (
    check_write_scope,
    normalize_scope_pattern,
    resolve_worker_allowed_files,
)

EDIT_HOOK_TOOLS = frozenset(
    {
        "edit_file",
        "write_file",
        "replace_file_content",
        "multi_replace_file_content",
        "write_to_file",
    }
)
READ_AND_EXEC_TOOLS = frozenset({"run_command", "read_file", "view_file"})
DEFAULT_POST_TOOL_TRUNCATE_CHARS = 24000

PATH_ARG_KEYS = ("Path", "TargetFile", "FilePath", "AbsolutePath", "path")
COMMAND_ARG_KEYS = ("CommandLine", "command", "Command", "cmd")

RM_ROOT_HOME_RE = re.compile(
    r"(?:^|[\s;&|(])rm\b[^\n;|&]*(?:-[A-Za-z]*[rf][A-Za-z]*|--recursive\b|--force\b)[^\n;|&]*"
    r"\s+(?:['\"])?(?:/\*?|~(?:/\*?)?|\$HOME(?:/\*?)?|\$\{HOME\}(?:/\*?)?)(?:['\"])?(?=$|[\s;&|)])",
    re.IGNORECASE,
)
DISK_WIPE_RE = re.compile(
    r"(?:^|[\s;&|(])(?:mkfs(?:\.\w+)?|diskutil\s+erase\w*|shutdown|reboot)\b",
    re.IGNORECASE,
)
DD_DEVICE_RE = re.compile(
    r"(?:^|[\s;&|(])dd\b[^\n;|&]*\bof=/dev/(?:sd|nvme|hd|vd|disk|xvd|mmcblk)\w*",
    re.IGNORECASE,
)
PIPE_TO_SHELL_RE = re.compile(
    r"\b(?:curl|wget)\b[^\n|]*\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b",
    re.IGNORECASE,
)
ROOT_CHMOD_CHOWN_RE = re.compile(
    r"(?:^|[\s;&|(])(?:chown|chmod)\b[^\n;|&]*\s-[A-Za-z]*R[A-Za-z]*\b[^\n;|&]*"
    r"\s+(?:['\"])?/\*?(?:['\"])?(?=$|[\s;&|)])",
    re.IGNORECASE,
)

FORCE_PUSH_RE = re.compile(
    r"(?:^|[\s;&|(])git\s+(?:[^\n;|&]*\s+)?push\b[^\n;|&]*\s-(?:[A-Za-z]*f[A-Za-z]*\b|-force(?![-\w]))",
    re.IGNORECASE,
)
GIT_RESET_HARD_RE = re.compile(
    r"(?:^|[\s;&|(])git\s+(?:[^\n;|&]*\s+)?reset\b[^\n;|&]*--hard\b",
    re.IGNORECASE,
)
GIT_CLEAN_FORCE_RE = re.compile(
    r"(?:^|[\s;&|(])git\s+(?:[^\n;|&]*\s+)?clean\b[^\n;|&]*\s-(?:[A-Za-z]*f[A-Za-z]*\b|-force\b)",
    re.IGNORECASE,
)
PRIV_ESCALATION_RE = re.compile(r"(?:^|[\s;&|(])(?:sudo|doas)\b", re.IGNORECASE)

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "PRIVATE_KEY",
        re.compile(
            r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"
            r"[\s\S]+?"
            r"-----END (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"
        ),
        "[REDACTED:PRIVATE_KEY]",
    ),
    (
        "GOOGLE_API_KEY",
        re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
        "[REDACTED:GOOGLE_API_KEY]",
    ),
    (
        "GITHUB_TOKEN",
        re.compile(r"\b(?:(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,})\b"),
        "[REDACTED:GITHUB_TOKEN]",
    ),
    (
        "API_SECRET_KEY",
        re.compile(r"\bsk-(?:proj-|ant-api\d+-|live-|test-)?[A-Za-z0-9_-]{20,}\b"),
        "[REDACTED:API_SECRET_KEY]",
    ),
    (
        "AWS_ACCESS_KEY",
        re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
        "[REDACTED:AWS_ACCESS_KEY]",
    ),
    (
        "SLACK_TOKEN",
        re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b"),
        "[REDACTED:SLACK_TOKEN]",
    ),
    (
        "BEARER_JWT",
        re.compile(r"(Authorization:\s*Bearer\s+)eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", re.IGNORECASE),
        r"\1[REDACTED:BEARER_JWT]",
    ),
)

DIAGNOSTIC_LINE_RE = re.compile(
    r"(?:error|fail|exception|traceback|assertionerror|panic:)",
    re.IGNORECASE,
)


def parse_stdin_payload() -> dict[str, Any] | None:
    """Read and decode a JSON object from stdin, returning None on malformed or non-dict input."""
    raw = sys.stdin.read().strip()
    try:
        parsed = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def resolve_abs_target_path(raw_path: str, repo: Path | None) -> Path | None:
    """Resolve a tool path argument (with optional file:// URI or ~) against repo."""
    text = raw_path.strip()
    if not text:
        return None
    if text.startswith("file://"):
        text = text[len("file://") :]
    try:
        candidate = Path(os.path.expanduser(text))
        if not candidate.is_absolute():
            if repo is None:
                return None
            candidate = repo / candidate
        return candidate.resolve()
    except OSError:
        return None


def normalize_hook_rel_path(raw_path: str, repo: Path) -> str | None:
    """Normalize a tool target path relative to repo, or return None if outside repo."""
    resolved = resolve_abs_target_path(raw_path, repo)
    if resolved is None:
        return None
    try:
        return resolved.relative_to(repo.resolve()).as_posix()
    except (OSError, ValueError):
        return None


def extract_tool_call(payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Extract (tool_name, args_dict) from an Antigravity PreToolUse or PostToolUse payload."""
    tc = payload.get("toolCall") or payload.get("tool_call") or {}
    if not isinstance(tc, dict):
        return "", {}
    name = str(tc.get("name") or tc.get("tool_name") or "").strip()
    raw_args = tc.get("args") or tc.get("arguments") or {}
    if isinstance(raw_args, str):
        try:
            raw_args = json.loads(raw_args)
        except json.JSONDecodeError:
            raw_args = {}
    if not isinstance(raw_args, dict):
        raw_args = {}
    return name, raw_args


def extract_target_path(args: dict[str, Any]) -> str:
    """Extract the target file path string from tool call arguments."""
    for key in PATH_ARG_KEYS:
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def extract_command_text(args: dict[str, Any]) -> str:
    """Extract the shell command string from run_command tool arguments."""
    for key in COMMAND_ARG_KEYS:
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def resolve_workspace_and_artifact(payload: dict[str, Any]) -> tuple[Path | None, Path | None]:
    """Resolve workspace repo root and optional artifact directory from hook payload."""
    cwd = payload.get("cwd") or (payload.get("workspacePaths") or [None])[0]
    repo = Path(cwd).resolve() if isinstance(cwd, str) and cwd and Path(cwd).is_dir() else None
    art_raw = payload.get("artifactDirectoryPath") or payload.get("artifact_directory_path") or ""
    artifact_dir = Path(art_raw.strip()).resolve() if isinstance(art_raw, str) and art_raw.strip() else None
    return repo, artifact_dir


def resolve_hook_telemetry_target(
    repo: Path | None,
    artifact_dir: Path | None,
    telemetry_resolver: Callable[..., Path | None] | None,
) -> Path | None:
    """Resolve existing telemetry destination without creating <repo>/.podo/ implicitly."""
    state_hint = artifact_dir / "podo-dag.state.json" if artifact_dir is not None else None
    target: Path | None = None
    if telemetry_resolver is not None:
        target = telemetry_resolver(repo=repo, state_path=state_hint if state_hint and state_hint.is_file() else None)
    if target is None and artifact_dir is not None:
        target = artifact_dir / "podo-telemetry.jsonl"
    return target


def evaluate_destructive_command(command: str) -> tuple[str, str] | None:
    """Classify dangerous shell commands into ('deny', reason) or ('force_ask', reason)."""
    cmd = (command or "").strip()
    if not cmd:
        return None
    if RM_ROOT_HOME_RE.search(cmd):
        return ("deny", "Blocked recursive/force deletion targeting root or home directory.")
    if DISK_WIPE_RE.search(cmd) or DD_DEVICE_RE.search(cmd):
        return ("deny", "Blocked destructive filesystem/disk wipe or host shutdown command.")
    if PIPE_TO_SHELL_RE.search(cmd):
        return ("deny", "Blocked piping untrusted remote script output directly into a shell.")
    if ROOT_CHMOD_CHOWN_RE.search(cmd):
        return ("deny", "Blocked recursive root permission/ownership mutation.")
    if FORCE_PUSH_RE.search(cmd):
        return ("force_ask", "Confirm forced git push (`--force` / `-f`; prefer `--force-with-lease`).")
    if GIT_RESET_HARD_RE.search(cmd):
        return ("force_ask", "Confirm destructive `git reset --hard` that discards uncommitted changes.")
    if GIT_CLEAN_FORCE_RE.search(cmd):
        return ("force_ask", "Confirm `git clean -f` that permanently deletes untracked files.")
    if PRIV_ESCALATION_RE.search(cmd):
        return ("force_ask", "Confirm privileged command execution (`sudo` / `doas`).")
    return None


def evaluate_pre_edit_write_scope(
    tool_name: str,
    args: dict[str, Any],
    repo: Path,
    *,
    artifact_dir: Path | None = None,
) -> tuple[str, str] | None:
    """Block edits to repo files outside the active worker's assigned write scope."""
    if tool_name not in EDIT_HOOK_TOOLS:
        return None
    raw_target = extract_target_path(args)
    if not raw_target:
        return None

    patterns: list[str] = []
    seen: set[str] = set()
    env_allowed = os.environ.get("PODO_ALLOWED_FILES", "").strip()
    if env_allowed:
        for item in env_allowed.split(","):
            norm = normalize_scope_pattern(item)
            if norm and norm not in seen:
                seen.add(norm)
                patterns.append(norm)

    worker = os.environ.get("PODO_WORKER", "").strip()
    phase = os.environ.get("PODO_PHASE", "").strip()
    state_raw = os.environ.get("PODO_STATE_FILE", "").strip()
    state_path = Path(state_raw).resolve() if state_raw else None
    if state_path is None and artifact_dir is not None:
        cand = artifact_dir / "podo-dag.state.json"
        if cand.is_file():
            state_path = cand
    if state_path is not None and worker:
        for pat in resolve_worker_allowed_files(state_path, worker, phase=phase):
            if pat not in seen:
                seen.add(pat)
                patterns.append(pat)

    if not patterns:
        return None
    rel_path = normalize_hook_rel_path(raw_target, repo)
    if rel_path is None:
        return None
    violations = check_write_scope([rel_path], patterns)
    if violations:
        return ("deny", violations[0])
    return None


def redact_secrets(text: str) -> tuple[str, list[str]]:
    """Redact common API keys, tokens, and private key blocks from tool output text."""
    if not text:
        return text, []
    redacted = text
    labels: set[str] = set()
    for label, pattern, replacement in SECRET_PATTERNS:
        new_text, count = pattern.subn(replacement, redacted)
        if count > 0:
            labels.add(label)
            redacted = new_text
    return redacted, sorted(labels)


def truncate_oversized_output(
    text: str,
    max_chars: int = DEFAULT_POST_TOOL_TRUNCATE_CHARS,
) -> tuple[str, bool]:
    """Compress oversized command output while preserving head, diagnostic lines, and tail."""
    if max_chars <= 0 or len(text) <= max_chars:
        return text, False
    head_len = min(6000, max(200, max_chars // 3))
    tail_len = min(10000, max(200, max_chars // 2))
    if head_len + tail_len >= len(text):
        return text, False

    head = text[:head_len]
    tail = text[-tail_len:]
    middle = text[head_len : len(text) - tail_len]

    diag_lines: list[str] = []
    seen_diag: set[str] = set()
    for raw_line in middle.splitlines():
        stripped = raw_line.strip()
        if not stripped or not DIAGNOSTIC_LINE_RE.search(stripped):
            continue
        clipped = stripped[:400]
        if clipped not in seen_diag:
            seen_diag.add(clipped)
            diag_lines.append(clipped)
        if len(diag_lines) >= 25:
            break

    marker = (
        f"\n\n... [podo-guard: truncated {len(middle)} chars from run_command output "
        "to protect context & prompt cache] ...\n\n"
    )
    diag_block = ""
    if diag_lines:
        diag_block = "[podo-guard: key diagnostic lines from omitted middle]\n" + "\n".join(diag_lines) + "\n\n"
    return f"{head}{marker}{diag_block}{tail}", True


def handle_hook_session_start(
    config_path: Path = DEFAULT_CONFIG_PATH,
    *,
    cfg_loader: Callable[[Path], dict[str, Any]] | None = None,
    doctor_runner: Callable[..., dict[str, Any]] | None = None,
) -> int:
    """Emit zero-token {} when healthy or inject high-signal SessionStart config/trust drift notices."""
    if os.environ.get("PODO_SESSION_START", "").strip().lower() in {"off", "false", "0"}:
        print("{}")
        return 0
    if os.environ.get("PODO_GUARD_MODE", "").strip().lower() in {"off", "false", "0"}:
        print("{}")
        return 0
    if os.environ.get("PODO_ROLE", "").strip().lower() in AUTOPILOT_SKIP_ROLES:
        print("{}")
        return 0

    payload = parse_stdin_payload()
    if payload is None:
        print("{}")
        return 0

    _, _, is_subagent = extract_conversation_ids(payload)
    if is_subagent:
        print("{}")
        return 0

    loader = cfg_loader or load_effective_config
    cfg = loader(config_path)
    gates = cfg.get("gates") if isinstance(cfg.get("gates"), dict) else {}
    if not bool(gates.get("session_start_doctor", True)):
        print("{}")
        return 0

    repo, _ = resolve_workspace_and_artifact(payload)
    if repo is None or doctor_runner is None:
        print("{}")
        return 0

    report = doctor_runner(
        repo,
        config_path,
        cfg,
        explicit_config=(config_path.resolve() != DEFAULT_CONFIG_PATH.resolve()),
    )
    notices: list[str] = []
    for err in report.get("errors") or []:
        if isinstance(err, str) and err.strip():
            notices.append(err.strip())
    for warn in report.get("warnings") or []:
        if isinstance(warn, str) and ("gemini-decision-1" in warn or "not trusted yet" in warn):
            notices.append(warn.strip())

    if notices:
        message = "[podo-stuff SessionStart] " + " | ".join(notices)
        print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": message}}]}, ensure_ascii=False))
        return 0

    print("{}")
    return 0


def handle_hook_pre_tool_use(
    config_path: Path = DEFAULT_CONFIG_PATH,
    *,
    cfg_loader: Callable[[Path], dict[str, Any]] | None = None,
    telemetry_emitter: Callable[..., bool] | None = None,
    telemetry_resolver: Callable[..., Path | None] | None = None,
) -> int:
    """Enforce deterministic pre-execution command guards and worker write-scope locks."""
    t0 = time.monotonic()
    if os.environ.get("PODO_PRE_TOOL_GUARD", "").strip().lower() in {"off", "false", "0"}:
        print("{}")
        return 0
    if os.environ.get("PODO_GUARD_MODE", "").strip().lower() in {"off", "false", "0"}:
        print("{}")
        return 0

    payload = parse_stdin_payload()
    if payload is None:
        print("{}")
        return 0

    loader = cfg_loader or load_effective_config
    cfg = loader(config_path)
    gates = cfg.get("gates") if isinstance(cfg.get("gates"), dict) else {}
    if not bool(gates.get("pre_tool_guard", True)):
        print("{}")
        return 0

    tool_name, args = extract_tool_call(payload)
    if not tool_name:
        print("{}")
        return 0

    conv_id, root_conv_id, _ = extract_conversation_ids(payload)
    repo, artifact_dir = resolve_workspace_and_artifact(payload)

    verdict: tuple[str, str] | None = None
    event_files: list[str] = []
    if tool_name == "run_command" and bool(gates.get("pre_tool_destructive_guard", True)):
        cmd_text = extract_command_text(args)
        if cmd_text:
            verdict = evaluate_destructive_command(cmd_text)
    elif tool_name in EDIT_HOOK_TOOLS and bool(gates.get("pre_tool_write_scope", True)) and repo is not None:
        verdict = evaluate_pre_edit_write_scope(tool_name, args, repo, artifact_dir=artifact_dir)
        if verdict is not None:
            raw_target = extract_target_path(args)
            rel = normalize_hook_rel_path(raw_target, repo) if raw_target else None
            if rel:
                event_files = [rel]

    if verdict is None:
        print("{}")
        return 0

    decision, reason = verdict
    if telemetry_emitter is not None:
        target = resolve_hook_telemetry_target(repo, artifact_dir, telemetry_resolver)
        telemetry_emitter(
            cfg,
            target,
            "hook_pre_tool_use",
            conversation_id=conv_id,
            root_conversation_id=root_conv_id,
            phase=os.environ.get("PODO_PHASE", "").strip(),
            worker=os.environ.get("PODO_WORKER", "").strip(),
            role=os.environ.get("PODO_ROLE", "").strip().lower(),
            gate="pre-tool-guard",
            result=decision,
            violation_count=1,
            files=event_files,
            duration_ms=(time.monotonic() - t0) * 1000.0,
        )

    print(json.dumps({"decision": decision, "reason": f"[podo-guard:pre-tool] {reason}"}, ensure_ascii=False))
    return 0


def handle_hook_post_tool_use(
    config_path: Path = DEFAULT_CONFIG_PATH,
    *,
    cfg_loader: Callable[[Path], dict[str, Any]] | None = None,
    gate_runner: Callable[[Path, dict[str, Any], Path], list[str]] | None = None,
    telemetry_emitter: Callable[..., bool] | None = None,
    telemetry_resolver: Callable[..., Path | None] | None = None,
) -> int:
    """Redact secrets, compress huge command logs, and inject instant per-edit lint notices via overwriteResult."""
    t0 = time.monotonic()
    if os.environ.get("PODO_POST_TOOL_GUARD", "").strip().lower() in {"off", "false", "0"}:
        print("{}")
        return 0
    if os.environ.get("PODO_GUARD_MODE", "").strip().lower() in {"off", "false", "0"}:
        print("{}")
        return 0

    payload = parse_stdin_payload()
    if payload is None:
        print("{}")
        return 0

    loader = cfg_loader or load_effective_config
    cfg = loader(config_path)
    gates = cfg.get("gates") if isinstance(cfg.get("gates"), dict) else {}
    if not bool(gates.get("post_tool_guard", True)):
        print("{}")
        return 0

    tool_name, args = extract_tool_call(payload)
    if not tool_name:
        print("{}")
        return 0

    result_raw = payload.get("result")
    current_result = result_raw if isinstance(result_raw, str) else ""
    conv_id, root_conv_id, _ = extract_conversation_ids(payload)
    repo, artifact_dir = resolve_workspace_and_artifact(payload)

    modified = False
    gate_tags: list[str] = []
    viol_count = 0
    event_files: list[str] = []

    if tool_name in READ_AND_EXEC_TOOLS and current_result:
        if bool(gates.get("post_tool_redact_secrets", True)):
            redacted, labels = redact_secrets(current_result)
            if labels:
                current_result = redacted
                modified = True
                gate_tags.append(f"redacted:{','.join(labels)}")
        if tool_name == "run_command":
            raw_max = gates.get("post_tool_truncate_chars", DEFAULT_POST_TOOL_TRUNCATE_CHARS)
            try:
                max_chars = int(raw_max)
            except (TypeError, ValueError):
                max_chars = DEFAULT_POST_TOOL_TRUNCATE_CHARS
            truncated, did_truncate = truncate_oversized_output(current_result, max_chars=max_chars)
            if did_truncate:
                current_result = truncated
                modified = True
                gate_tags.append("truncated")

    stop_mode = os.environ.get("PODO_GUARD_MODE", "").strip().lower() or str(
        gates.get("stop_hook_mode", "enforce")
    ).strip().lower()
    if (
        tool_name in EDIT_HOOK_TOOLS
        and bool(gates.get("post_tool_instant_lint", True))
        and repo is not None
        and stop_mode != "off"
        and gate_runner is not None
    ):
        raw_target = extract_target_path(args)
        abs_target = resolve_abs_target_path(raw_target, repo) if raw_target else None
        if abs_target is not None:
            violations = gate_runner(repo, cfg, abs_target)
            if violations:
                rel_display = normalize_hook_rel_path(str(abs_target), repo) or abs_target.name
                modified = True
                viol_count = len(violations)
                event_files = [rel_display]
                gate_tags.append("instant-lint")
                notice = (
                    f"[podo-guard:instant] Detected {len(violations)} issue(s) in {rel_display} "
                    "(fix before finishing):\n" + "\n".join(violations[:5])
                )
                current_result = f"{current_result}\n\n{notice}" if current_result else notice

    if not modified:
        print("{}")
        return 0

    if telemetry_emitter is not None:
        target = resolve_hook_telemetry_target(repo, artifact_dir, telemetry_resolver)
        telemetry_emitter(
            cfg,
            target,
            "hook_post_tool_use",
            conversation_id=conv_id,
            root_conversation_id=root_conv_id,
            phase=os.environ.get("PODO_PHASE", "").strip(),
            worker=os.environ.get("PODO_WORKER", "").strip(),
            role=os.environ.get("PODO_ROLE", "").strip().lower(),
            gate="+".join(gate_tags) if gate_tags else "post-tool-guard",
            result="modified",
            violation_count=viol_count,
            files=event_files,
            duration_ms=(time.monotonic() - t0) * 1000.0,
        )

    print(json.dumps({"overwriteResult": current_result}, ensure_ascii=False))
    return 0
