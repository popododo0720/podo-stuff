#!/usr/bin/env python3
"""Verification stack helpers for Browser QA detection, TLA+ TLC execution, and closed-loop learning."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

FRONTEND_EXTENSIONS = {
    ".html",
    ".htm",
    ".css",
    ".scss",
    ".sass",
    ".less",
    ".jsx",
    ".tsx",
    ".vue",
    ".svelte",
    ".astro",
}

FRONTEND_PATH_HINTS = (
    "src/client/",
    "client/",
    "frontend/",
    "web/",
    "ui/",
    "public/",
    "pages/",
    "components/",
)

STATEFUL_PATH_HINTS = (
    "lock",
    "mutex",
    "queue",
    "retry",
    "raft",
    "consensus",
    "state_machine",
    "statemachine",
    "room",
    "phase",
    "workflow",
    "transaction",
    "scheduler",
    "coordinator",
    "session",
    "auth",
    "billing",
    "payment",
)

IGNORED_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
    "__pycache__",
    ".podo",
}


def is_test_path(rel_path: str) -> bool:
    """Return True if a relative path looks like an automated test file."""
    lowered = rel_path.replace("\\", "/").lower()
    name = Path(lowered).name
    if "/tests/" in f"/{lowered}" or "/__tests__/" in f"/{lowered}":
        return True
    return (
        ".test." in name
        or ".spec." in name
        or name.startswith("test_")
        or name.endswith("_test.py")
        or name.endswith("_test.go")
    )


def detect_frontend_changes(changed_files: list[str]) -> list[str]:
    """Identify changed non-test frontend or UI files that warrant live Browser QA."""
    matched: list[str] = []
    for raw in changed_files:
        rel = raw.replace("\\", "/").lstrip("./")
        if not rel or is_test_path(rel):
            continue
        lowered = rel.lower()
        suffix = Path(lowered).suffix
        if suffix in FRONTEND_EXTENSIONS or any(hint in lowered for hint in FRONTEND_PATH_HINTS):
            matched.append(rel)
    return sorted(set(matched))


def detect_tla_specs(repo: Path) -> list[str]:
    """Discover all TLA+ specification files in the repository."""
    specs: list[str] = []
    if not repo.is_dir():
        return specs
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
        for fname in files:
            if fname.endswith(".tla"):
                full = Path(root) / fname
                try:
                    specs.append(full.relative_to(repo).as_posix())
                except ValueError:
                    continue
    return sorted(set(specs))


def detect_stateful_changes(changed_files: list[str]) -> list[str]:
    """Identify changed concurrency, protocol, or state-machine files suited for TLA+ verification."""
    matched: list[str] = []
    for raw in changed_files:
        rel = raw.replace("\\", "/").lstrip("./")
        if not rel:
            continue
        lowered = rel.lower()
        if lowered.endswith(".tla") or lowered.endswith(".cfg"):
            matched.append(rel)
            continue
        if is_test_path(rel):
            continue
        if any(hint in lowered for hint in STATEFUL_PATH_HINTS):
            matched.append(rel)
    return sorted(set(matched))


def find_tlc_command() -> list[str] | None:
    """Resolve an available TLC model checker command from PATH or TLA2TOOLS_JAR."""
    for binary in ("tlc", "tlc2"):
        found = shutil.which(binary)
        if found:
            return [found]
    java_bin = shutil.which("java")
    if not java_bin:
        return None
    candidates: list[Path] = []
    env_jar = os.environ.get("TLA2TOOLS_JAR", "").strip()
    if env_jar:
        candidates.append(Path(env_jar).expanduser())
    candidates.extend(
        [
            Path.home() / "tla2tools.jar",
            Path("/usr/local/lib/tla2tools.jar"),
            Path("/opt/tla/tla2tools.jar"),
        ]
    )
    for jar in candidates:
        if jar.is_file():
            return [java_bin, "-XX:+UseParallelGC", "-cp", str(jar), "tlc2.TLC"]
    return None


def run_tla_checks(
    repo: Path,
    spec_paths: list[str] | None = None,
    *,
    timeout_s: int = 30,
    strict: bool = False,
) -> dict[str, Any]:
    """Run TLC model checking across discovered or specified .tla specs."""
    specs = sorted(set(spec_paths)) if spec_paths is not None else detect_tla_specs(repo)
    tlc_cmd = find_tlc_command()
    result: dict[str, Any] = {
        "status": "skipped",
        "tlc_available": tlc_cmd is not None,
        "specs": specs,
        "checked": [],
        "passed": [],
        "failed": [],
        "violations": [],
        "advisories": [],
    }
    if not specs:
        return result
    if tlc_cmd is None:
        msg = (
            "[TLA+] Found .tla spec(s) "
            f"({', '.join(specs[:5])}) but TLC is not installed (install `tlc` or set `TLA2TOOLS_JAR`)."
        )
        if strict:
            result["status"] = "fail"
            result["violations"].append(msg)
        else:
            result["status"] = "advisory"
            result["advisories"].append(msg)
        return result

    for rel_spec in specs:
        spec_file = (repo / rel_spec).resolve()
        if not spec_file.is_file():
            continue
        cmd = [*tlc_cmd, "-workers", "auto", "-cleanup"]
        cfg_file = spec_file.with_suffix(".cfg")
        if cfg_file.is_file():
            cmd.extend(["-config", str(cfg_file)])
        cmd.append(str(spec_file))
        result["checked"].append(rel_spec)
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(spec_file.parent),
                capture_output=True,
                text=True,
                timeout=max(5, int(timeout_s)),
                check=False,
            )
        except subprocess.TimeoutExpired:
            result["failed"].append(rel_spec)
            result["violations"].append(f"[TLA+] {rel_spec}: TLC timed out after {timeout_s}s.")
            continue
        except OSError as exc:
            result["failed"].append(rel_spec)
            result["violations"].append(f"[TLA+] {rel_spec}: failed to invoke TLC ({exc}).")
            continue

        if proc.returncode == 0:
            result["passed"].append(rel_spec)
        else:
            result["failed"].append(rel_spec)
            combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip().splitlines()
            tail = " | ".join(line.strip() for line in combined[-3:] if line.strip())
            result["violations"].append(f"[TLA+] {rel_spec}: TLC failed (exit {proc.returncode}) {tail}".strip())

    if result["violations"]:
        result["status"] = "fail"
    elif result["checked"]:
        result["status"] = "pass"
    return result


def build_verification_stack_plan(
    repo: Path,
    changed_files: list[str],
    *,
    run_tla: bool = False,
    tla_strict: bool = False,
    tla_timeout_s: int = 30,
    evolve_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute the 3-axis Verification Stack plan (Browser QA, TLA+, Closed-Loop Learning)."""
    frontend_files = detect_frontend_changes(changed_files)
    tla_specs = detect_tla_specs(repo)
    stateful_files = detect_stateful_changes(changed_files)

    if run_tla and tla_specs:
        tlc_result = run_tla_checks(repo, tla_specs, timeout_s=tla_timeout_s, strict=tla_strict)
    else:
        tlc_result = {
            "status": "pending" if tla_specs else "skipped",
            "tlc_available": find_tlc_command() is not None,
            "specs": tla_specs,
            "checked": [],
            "passed": [],
            "failed": [],
            "violations": [],
            "advisories": [],
        }

    tla_required = bool(tla_specs or stateful_files)
    if tla_specs:
        tla_action = (
            "Run TLC model checking on existing `specs/*.tla` (`podo-guard.py verify-stack --repo . --run-tla`) "
            "and ensure all safety/liveness invariants pass."
        )
    elif stateful_files:
        tla_action = (
            "Stateful/concurrency files changed without a TLA+ spec. Add or update `specs/<module>.tla` "
            "(or deterministic property tests) for phase transitions, locks, retries, or race invariants."
        )
    else:
        tla_action = ""

    suggestions = list((evolve_report or {}).get("suggestions") or [])
    stale_rules = list((evolve_report or {}).get("stale_rules") or [])
    learn_recommended = bool(suggestions)

    return {
        "repo": str(repo),
        "changed_files": sorted(set(changed_files)),
        "browser_qa": {
            "required": bool(frontend_files),
            "matched_files": frontend_files,
            "recommended_action": (
                "Launch the local dev server and invoke the `browser` subagent (with `chrome-devtools` / `a11y-debugging` "
                "as needed) to verify live rendering, interactive flows, console errors, and network requests."
                if frontend_files
                else ""
            ),
        },
        "tla_plus": {
            "required": tla_required,
            "specs": tla_specs,
            "stateful_files": stateful_files,
            "tlc": tlc_result,
            "recommended_action": tla_action,
        },
        "learn_loop": {
            "recommended": learn_recommended,
            "codify_suggestions": suggestions,
            "stale_rules": stale_rules,
            "recommended_action": (
                "Encode recurring code defects permanently with `podo-guard.py codify` and suggest `/learn` "
                "for recurring workflow or preference corrections."
                if learn_recommended
                else "No recurring gate failures detected; suggest `/learn` if the user corrected workflow/preferences."
            ),
        },
        "violations": list(tlc_result.get("violations") or []),
    }


def format_verification_stack_report(plan: dict[str, Any]) -> str:
    """Format a Verification Stack plan into a concise terminal summary."""
    lines = ["=== Podo Verification Stack ==="]
    bqa = plan["browser_qa"]
    if bqa["required"]:
        lines.append(f"[Browser QA] REQUIRED ({len(bqa['matched_files'])} UI file(s)): {', '.join(bqa['matched_files'][:6])}")
        lines.append(f"  -> {bqa['recommended_action']}")
    else:
        lines.append("[Browser QA] optional (no frontend/UI file changes detected)")

    tla = plan["tla_plus"]
    tlc = tla["tlc"]
    if tla["required"]:
        lines.append(
            f"[TLA+] REQUIRED (specs={len(tla['specs'])}, stateful_files={len(tla['stateful_files'])}, "
            f"tlc_status={tlc['status']}, tlc_available={tlc['tlc_available']})"
        )
        if tla["recommended_action"]:
            lines.append(f"  -> {tla['recommended_action']}")
        for adv in tlc.get("advisories") or []:
            lines.append(f"  ! {adv}")
        for viol in tlc.get("violations") or []:
            lines.append(f"  X {viol}")
    else:
        lines.append("[TLA+] optional (no .tla specs or stateful/concurrency file changes detected)")

    learn = plan["learn_loop"]
    lines.append(
        f"[Learn Loop] codify_suggestions={len(learn['codify_suggestions'])}, "
        f"stale_rules={len(learn['stale_rules'])}, recommend_learn={learn['recommended']}"
    )
    lines.append(f"  -> {learn['recommended_action']}")
    return "\n".join(lines)
