#!/usr/bin/env python3
"""Verification stack helpers for Browser QA detection, TLA+ TLC execution, and closed-loop learning."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

E2E_CONFIG_FILES = (
    "e2e.config.ts",
    "e2e.config.mts",
    "e2e.config.js",
    "e2e.config.mjs",
)

E2E_TEST_SUFFIXES = (
    ".e2e.ts",
    ".e2e.tsx",
    ".e2e.js",
    ".e2e.mjs",
)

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
    """Identify changed non-UI concurrency, protocol, or state-machine files suited for TLA+ verification."""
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
        suffix = Path(lowered).suffix
        if suffix in FRONTEND_EXTENSIONS or any(hint in lowered for hint in FRONTEND_PATH_HINTS):
            continue
        if any(hint in lowered for hint in STATEFUL_PATH_HINTS):
            matched.append(rel)
    return sorted(set(matched))


def detect_e2e_suite(repo: Path) -> dict[str, Any]:
    """Discover e2e (e2e-inc/e2e) configuration, test files, and replay cache in the repository."""
    config_rel = ""
    test_files: list[str] = []
    has_cache = False
    if not repo.is_dir():
        return {"config": "", "test_files": [], "has_cache": False}

    for candidate in E2E_CONFIG_FILES:
        if (repo / candidate).is_file():
            config_rel = candidate
            break
    has_cache = (repo / ".e2e" / "cache").is_dir()

    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS and d != ".e2e"]
        for fname in files:
            lowered = fname.lower()
            if lowered.endswith(E2E_TEST_SUFFIXES):
                full = Path(root) / fname
                try:
                    test_files.append(full.relative_to(repo).as_posix())
                except ValueError:
                    continue
    return {
        "config": config_rel,
        "test_files": sorted(set(test_files)),
        "has_cache": has_cache,
    }


def find_e2e_command(repo: Path) -> list[str] | None:
    """Resolve an available e2e CLI command from local node_modules, PATH, or package.json."""
    if repo.is_dir():
        bin_dir = repo / "node_modules" / ".bin"
        for name in ("e2e.cmd", "e2e"):
            local_bin = bin_dir / name
            if local_bin.is_file():
                return [str(local_bin)]
    global_bin = shutil.which("e2e")
    if global_bin:
        return [global_bin]
    pkg_json = repo / "package.json"
    if pkg_json.is_file():
        try:
            pkg = json.loads(pkg_json.read_text(encoding="utf-8", errors="replace"))
        except (OSError, json.JSONDecodeError):
            pkg = {}
        if isinstance(pkg, dict):
            deps = {
                **(pkg.get("dependencies") if isinstance(pkg.get("dependencies"), dict) else {}),
                **(pkg.get("devDependencies") if isinstance(pkg.get("devDependencies"), dict) else {}),
            }
            if "e2e" in deps:
                npx_bin = shutil.which("npx")
                if npx_bin:
                    return [npx_bin, "--no-install", "e2e"]
    return None


def run_e2e_checks(
    repo: Path,
    *,
    strict_cache: bool = False,
    strict: bool = False,
    timeout_s: int = 120,
) -> dict[str, Any]:
    """Execute the repository's e2e-inc/e2e test suite when configured."""
    suite = detect_e2e_suite(repo)
    e2e_cmd = find_e2e_command(repo)
    has_suite = bool(suite["config"] or suite["test_files"])
    result: dict[str, Any] = {
        "status": "skipped",
        "available": e2e_cmd is not None,
        "config": suite["config"],
        "test_files": suite["test_files"],
        "has_cache": suite["has_cache"],
        "returncode": None,
        "violations": [],
        "advisories": [],
    }
    if not has_suite:
        return result
    if e2e_cmd is None:
        msg = (
            "[E2E] Found e2e suite "
            f"({suite['config'] or ', '.join(suite['test_files'][:3])}) but `e2e` CLI is not installed "
            "(install `e2e` via `npm install -D e2e` or run `npx e2e init`)."
        )
        if strict:
            result["status"] = "fail"
            result["violations"].append(msg)
        else:
            result["status"] = "advisory"
            result["advisories"].append(msg)
        return result

    cmd = [*e2e_cmd, "run"]
    if strict_cache:
        cmd.append("--strict-cache")
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(repo),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(10, int(timeout_s)),
            check=False,
        )
    except subprocess.TimeoutExpired:
        result["status"] = "fail"
        result["violations"].append(f"[E2E] `e2e run` timed out after {timeout_s}s.")
        return result
    except OSError as exc:
        result["status"] = "fail"
        result["violations"].append(f"[E2E] failed to invoke e2e ({exc}).")
        return result

    result["returncode"] = proc.returncode
    if proc.returncode == 0:
        result["status"] = "pass"
    else:
        result["status"] = "fail"
        combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip().splitlines()
        tail = " | ".join(line.strip() for line in combined[-4:] if line.strip())
        result["violations"].append(f"[E2E] `e2e run` failed (exit {proc.returncode}) {tail}".strip())
    return result


def is_everystate_command(cmd: list[str] | None) -> bool:
    """Return True if the resolved TLA+ command invokes everystate."""
    if not cmd:
        return False
    return any("everystate" in Path(part).stem.lower() or "everystate" in part.lower() for part in cmd[:3])


def find_tlc_command(repo: Path | None = None) -> list[str] | None:
    """Resolve an available TLA+ model checker, preferring everystate (Rust, no Java) over TLC."""
    if repo is not None and repo.is_dir():
        bin_dir = repo / "node_modules" / ".bin"
        for name in ("everystate.cmd", "everystate"):
            local_es = bin_dir / name
            if local_es.is_file():
                return [str(local_es)]
    everystate_bin = shutil.which("everystate")
    if everystate_bin:
        return [everystate_bin]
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


def parse_everystate_json_output(stdout: str) -> dict[str, Any] | None:
    """Parse the final JSON result line emitted by `everystate -json`."""
    for line in reversed((stdout or "").splitlines()):
        stripped = line.strip()
        if not stripped.startswith("{"):
            continue
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict) and "status" in parsed:
            return parsed
    return None


def run_tla_checks(
    repo: Path,
    spec_paths: list[str] | None = None,
    *,
    timeout_s: int = 30,
    strict: bool = False,
) -> dict[str, Any]:
    """Run TLA+ model checking across discovered specs using everystate (preferred) or TLC."""
    specs = sorted(set(spec_paths)) if spec_paths is not None else detect_tla_specs(repo)
    tlc_cmd = find_tlc_command(repo)
    use_everystate = is_everystate_command(tlc_cmd)
    engine = "everystate" if use_everystate else ("tlc" if tlc_cmd is not None else None)
    result: dict[str, Any] = {
        "status": "skipped",
        "engine": engine,
        "tlc_available": tlc_cmd is not None,
        "specs": specs,
        "checked": [],
        "passed": [],
        "failed": [],
        "details": {},
        "violations": [],
        "advisories": [],
    }
    if not specs:
        return result
    if tlc_cmd is None:
        msg = (
            "[TLA+] Found .tla spec(s) "
            f"({', '.join(specs[:5])}) but no TLA+ checker is installed "
            "(recommended: `npm install -g everystate`, or install `tlc` / set `TLA2TOOLS_JAR`)."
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
        if use_everystate:
            cmd = [*tlc_cmd, "-json", "-workers", "auto"]
        else:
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
                encoding="utf-8",
                errors="replace",
                timeout=max(5, int(timeout_s)),
                check=False,
            )
        except subprocess.TimeoutExpired:
            result["failed"].append(rel_spec)
            result["violations"].append(f"[TLA+:{engine}] {rel_spec}: timed out after {timeout_s}s.")
            continue
        except OSError as exc:
            result["failed"].append(rel_spec)
            result["violations"].append(f"[TLA+:{engine}] {rel_spec}: failed to invoke {engine} ({exc}).")
            continue

        es_json = parse_everystate_json_output(proc.stdout) if use_everystate else None
        if es_json is not None:
            result["details"][rel_spec] = {
                "status": es_json.get("status"),
                "name": es_json.get("name"),
                "generated": es_json.get("generated"),
                "distinct": es_json.get("distinct"),
                "depth": es_json.get("depth"),
                "trace_len": len(es_json.get("trace") or []) if isinstance(es_json.get("trace"), list) else 0,
            }

        if proc.returncode == 0:
            result["passed"].append(rel_spec)
        else:
            result["failed"].append(rel_spec)
            if es_json is not None:
                status = es_json.get("status") or "error"
                prop_name = es_json.get("name")
                distinct = es_json.get("distinct")
                depth = es_json.get("depth")
                detail = f"{status}"
                if prop_name:
                    detail += f" '{prop_name}'"
                if distinct is not None:
                    detail += f" (distinct={distinct}, depth={depth})"
                result["violations"].append(
                    f"[TLA+:everystate] {rel_spec}: {detail} (exit {proc.returncode})"
                )
            else:
                combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip().splitlines()
                tail = " | ".join(line.strip() for line in combined[-3:] if line.strip())
                result["violations"].append(
                    f"[TLA+:{engine}] {rel_spec}: failed (exit {proc.returncode}) {tail}".strip()
                )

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
    run_e2e: bool = False,
    e2e_strict: bool = False,
    e2e_strict_cache: bool = False,
    e2e_timeout_s: int = 120,
    evolve_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute the 3-axis Verification Stack plan (Browser QA / e2e, TLA+ everystate, Closed-Loop Learning)."""
    frontend_files = detect_frontend_changes(changed_files)
    e2e_suite = detect_e2e_suite(repo)
    has_e2e_suite = bool(e2e_suite["config"] or e2e_suite["test_files"])
    tla_specs = detect_tla_specs(repo)
    stateful_files = detect_stateful_changes(changed_files)

    if run_e2e and has_e2e_suite:
        e2e_result = run_e2e_checks(
            repo,
            strict_cache=e2e_strict_cache,
            strict=e2e_strict,
            timeout_s=e2e_timeout_s,
        )
    else:
        e2e_result = {
            "status": "pending" if has_e2e_suite else "skipped",
            "available": find_e2e_command(repo) is not None,
            "config": e2e_suite["config"],
            "test_files": e2e_suite["test_files"],
            "has_cache": e2e_suite["has_cache"],
            "returncode": None,
            "violations": [],
            "advisories": [],
        }

    if run_tla and tla_specs:
        tlc_result = run_tla_checks(repo, tla_specs, timeout_s=tla_timeout_s, strict=tla_strict)
    else:
        tlc_cmd = find_tlc_command(repo)
        tlc_result = {
            "status": "pending" if tla_specs else "skipped",
            "engine": "everystate" if is_everystate_command(tlc_cmd) else ("tlc" if tlc_cmd is not None else None),
            "tlc_available": tlc_cmd is not None,
            "specs": tla_specs,
            "checked": [],
            "passed": [],
            "failed": [],
            "details": {},
            "violations": [],
            "advisories": [],
        }

    tla_required = bool(tla_specs or stateful_files)
    if tla_specs:
        tla_action = (
            "Run `everystate` TLA+ model checking on `specs/*.tla` (`podo-guard.py verify-stack --repo . --run-tla` "
            "or `everystate -json -workers auto <spec.tla>`) and ensure all safety/liveness invariants pass."
        )
    elif stateful_files:
        tla_action = (
            "Stateful/concurrency files changed without a TLA+ spec. Add or update `specs/<module>.tla` + `.cfg` "
            "and verify invariants with `everystate` (`npx everystate` / `everystate -json`, no Java needed)."
        )
    else:
        tla_action = ""

    browser_qa_required = bool(frontend_files)
    if frontend_files and has_e2e_suite:
        browser_qa_action = (
            "Run the `e2e` suite (`podo-guard.py verify-stack --repo . --run-e2e` or `npx e2e run`) "
            "and use `e2e mcp` or the `browser` subagent (`chrome-devtools`) to verify live UI flows and console/network health."
        )
    elif frontend_files:
        browser_qa_action = (
            "Verify live rendering, interactive flows, and console/network errors using `e2e` (`npx e2e init` / `npx e2e mcp`) "
            "or the `browser` subagent (`chrome-devtools` / `a11y-debugging`)."
        )
    elif has_e2e_suite:
        browser_qa_action = "Run existing `e2e` regression tests (`npx e2e run`) if behavior or API contracts changed."
    else:
        browser_qa_action = ""

    suggestions = list((evolve_report or {}).get("suggestions") or [])
    stale_rules = list((evolve_report or {}).get("stale_rules") or [])
    learn_recommended = bool(suggestions)

    combined_violations = list(tlc_result.get("violations") or []) + list(e2e_result.get("violations") or [])

    return {
        "repo": str(repo),
        "changed_files": sorted(set(changed_files)),
        "browser_qa": {
            "required": browser_qa_required,
            "matched_files": frontend_files,
            "e2e": e2e_result,
            "recommended_action": browser_qa_action,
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
        "violations": combined_violations,
    }


def format_verification_stack_report(plan: dict[str, Any]) -> str:
    """Format a Verification Stack plan into a concise terminal summary."""
    lines = ["=== Podo Verification Stack ==="]
    bqa = plan["browser_qa"]
    e2e = bqa.get("e2e") or {}
    if bqa["required"] or e2e.get("config") or e2e.get("test_files"):
        lines.append(
            f"[Browser QA / e2e] {'REQUIRED' if bqa['required'] else 'detected'} "
            f"(ui_files={len(bqa['matched_files'])}, e2e_tests={len(e2e.get('test_files') or [])}, "
            f"e2e_status={e2e.get('status', 'skipped')}, e2e_available={e2e.get('available', False)})"
        )
        if bqa["recommended_action"]:
            lines.append(f"  -> {bqa['recommended_action']}")
        for adv in e2e.get("advisories") or []:
            lines.append(f"  ! {adv}")
        for viol in e2e.get("violations") or []:
            lines.append(f"  X {viol}")
    else:
        lines.append("[Browser QA / e2e] optional (no frontend/UI file changes or e2e suite detected)")

    tla = plan["tla_plus"]
    tlc = tla["tlc"]
    if tla["required"]:
        engine_label = tlc.get("engine") or "none"
        lines.append(
            f"[TLA+ ({engine_label})] REQUIRED (specs={len(tla['specs'])}, stateful_files={len(tla['stateful_files'])}, "
            f"status={tlc['status']}, available={tlc['tlc_available']})"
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
