#!/usr/bin/env python3
"""Deterministic anti-tamper and worker write-scope gates for podo-stuff."""

from __future__ import annotations

import ast
import fnmatch
import io
import re
import textwrap
import tokenize
from pathlib import Path, PurePosixPath

from podo.common import load_json_dict
from podo.verify import is_test_path

DEFAULT_RATIONALE_TAGS = ("WHY:", "INVARIANT:", "SAFETY:", "NOTE(popododo):")
TRACKED_REF_RE = re.compile(r"(?:#\d+|[A-Z]{2,}-\d+|https?://)")
RATIONALE_TAG_RE = re.compile(r"\b(?:WHY|INVARIANT|SAFETY):|NOTE\(popododo\):")

NOQA_RE = re.compile(r"^#\s*noqa\b(.*)$", re.IGNORECASE)
NOQA_CODES_RE = re.compile(r"^:\s*[A-Za-z]{1,6}\d+[A-Za-z0-9]*(?:\s*,\s*[A-Za-z]{1,6}\d+[A-Za-z0-9]*)*\b")
TYPE_IGNORE_RE = re.compile(r"^#\s*type:\s*ignore\b(.*)$")
PYRIGHT_IGNORE_RE = re.compile(r"^#\s*pyright:\s*ignore\b(.*)$")
PYLINT_DISABLE_RE = re.compile(r"^#\s*pylint:\s*disable\b(.*)$")
BRACKET_CODE_RE = re.compile(r"^\[\s*[^\]]+\s*\]")
PYLINT_RULE_RE = re.compile(r"^=\s*(?!all\b)[A-Za-z0-9_,-]+")

BRACE_TS_NOCHECK_RE = re.compile(r"@ts-nocheck\b")
BRACE_TS_IGNORE_RE = re.compile(r"@ts-ignore\b(.*)$", re.DOTALL)
BRACE_ESLINT_DISABLE_RE = re.compile(r"eslint-disable(?:-next-line|-line)?\b(.*)$", re.DOTALL)
BRACE_SKIP_CALL_RE = re.compile(r"\b(?:it|test|describe)\.skip\s*\(|\bt\.Skip\s*\(")


def has_justification(text: str, allow_tags: tuple[str, ...] = DEFAULT_RATIONALE_TAGS) -> bool:
    """Return True when text contains a tracked reference or explicit rationale tag."""
    if TRACKED_REF_RE.search(text) or RATIONALE_TAG_RE.search(text):
        return True
    return any(tag in text for tag in allow_tags)


def tokenize_python_comments_safe(source: str) -> tuple[list[tuple[int, str]], bool]:
    """Extract (1-indexed line_no, comment_text) pairs via tokenize without raising on partials."""
    comments: list[tuple[int, str]] = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type == tokenize.COMMENT:
                comments.append((tok.start[0], tok.string))
        return comments, True
    except (tokenize.TokenError, IndentationError):
        return comments, False


def dotted_expr_name(node: ast.AST) -> str:
    """Resolve dotted attribute/name AST expressions like unittest.skip or pytest.mark.skip."""
    if isinstance(node, ast.Call):
        return dotted_expr_name(node.func)
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = dotted_expr_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return ""


def call_reason_text(node: ast.AST) -> str:
    """Extract string constant arguments from a decorator or skip call AST node."""
    if not isinstance(node, ast.Call):
        return ""
    parts: list[str] = []
    for arg in node.args:
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            parts.append(arg.value)
    for kw in node.keywords:
        if isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
            parts.append(kw.value.value)
    return " ".join(parts)


def check_python_anti_tamper(
    rel_path: str,
    added_lines: dict[int, str],
    full_source: str | None,
    allow_tags: tuple[str, ...] = DEFAULT_RATIONALE_TAGS,
) -> list[str]:
    """Flag bare lint/type suppressions and untracked unconditional test skips on added Python lines."""
    violations: list[str] = []
    if not added_lines:
        return violations

    if full_source is not None:
        source_text = full_source
        source_lines = {idx + 1: line for idx, line in enumerate(full_source.splitlines())}
        comments, _ = tokenize_python_comments_safe(full_source)
        comment_items = [(ln, text) for ln, text in comments if ln in added_lines]
        ordered_line_nos: list[int] | None = None
    else:
        ordered = sorted(added_lines.items())
        ordered_line_nos = [ln for ln, _ in ordered]
        orig_lines = [text for _, text in ordered]
        source_lines = dict(ordered)
        source_text = textwrap.dedent("\n".join(orig_lines))
        comments, complete = tokenize_python_comments_safe(source_text)
        if not complete:
            comments = []
            for idx, raw_text in enumerate(orig_lines, start=1):
                line_comments, line_ok = tokenize_python_comments_safe(raw_text.lstrip(" \t"))
                if line_ok:
                    for _, tok_text in line_comments:
                        comments.append((idx, tok_text))
                else:
                    stripped = raw_text.lstrip(" \t")
                    if stripped.startswith("#"):
                        comments.append((idx, stripped))
        comment_items = [
            (ordered_line_nos[ln - 1], text)
            for ln, text in comments
            if 1 <= ln <= len(ordered_line_nos)
        ]

    for line_no, tok_text in comment_items:
        stripped = tok_text.strip()
        prev_line = source_lines.get(line_no - 1, "")
        context_text = f"{stripped}\n{prev_line}"

        noqa_m = NOQA_RE.match(stripped)
        if noqa_m:
            rest = noqa_m.group(1).strip()
            if not NOQA_CODES_RE.match(rest) and not has_justification(context_text, allow_tags):
                violations.append(
                    f"[ANTI-TAMPER] {rel_path}:{line_no}: Bare '# noqa' without an explicit rule code "
                    "(e.g. '# noqa: F401') or 'WHY:' rationale"
                )
            continue

        ti_m = TYPE_IGNORE_RE.match(stripped)
        if ti_m:
            rest = ti_m.group(1).strip()
            if not BRACKET_CODE_RE.match(rest) and not has_justification(context_text, allow_tags):
                violations.append(
                    f"[ANTI-TAMPER] {rel_path}:{line_no}: Bare '# type: ignore' without a bracketed error code "
                    "(e.g. '# type: ignore[arg-type]') or 'WHY:' rationale"
                )
            continue

        pr_m = PYRIGHT_IGNORE_RE.match(stripped)
        if pr_m:
            rest = pr_m.group(1).strip()
            if not BRACKET_CODE_RE.match(rest) and not has_justification(context_text, allow_tags):
                violations.append(
                    f"[ANTI-TAMPER] {rel_path}:{line_no}: Bare '# pyright: ignore' without '[rule]' or 'WHY:' rationale"
                )
            continue

        pl_m = PYLINT_DISABLE_RE.match(stripped)
        if pl_m:
            rest = pl_m.group(1).strip()
            if not PYLINT_RULE_RE.match(rest) and not has_justification(context_text, allow_tags):
                violations.append(
                    f"[ANTI-TAMPER] {rel_path}:{line_no}: Broad '# pylint: disable' without specific rule name or 'WHY:' rationale"
                )

    if not is_test_path(rel_path):
        return violations

    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        return violations

    def map_line(ast_line: int) -> int:
        if ordered_line_nos is None:
            return ast_line
        if 1 <= ast_line <= len(ordered_line_nos):
            return ordered_line_nos[ast_line - 1]
        return ast_line

    has_unittest_or_pytest_skip = False
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in {"unittest", "pytest", "pytest.mark"}:
            if any(alias.name == "skip" for alias in node.names):
                has_unittest_or_pytest_skip = True

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for dec in node.decorator_list:
                dec_name = dotted_expr_name(dec)
                is_unconditional_skip = dec_name in {"unittest.skip", "pytest.mark.skip", "mark.skip"} or (
                    dec_name == "skip" and has_unittest_or_pytest_skip
                )
                if not is_unconditional_skip:
                    continue
                actual_line = map_line(getattr(dec, "lineno", node.lineno))
                if actual_line not in added_lines:
                    continue
                reason_text = call_reason_text(dec)
                line_text = added_lines.get(actual_line, "")
                prev_line = source_lines.get(actual_line - 1, "")
                if not has_justification(f"{reason_text}\n{line_text}\n{prev_line}", allow_tags):
                    violations.append(
                        f"[ANTI-TAMPER] {rel_path}:{actual_line}: Unconditional test skip '@{dec_name}' "
                        "without tracked issue ref (#123) or 'WHY:' rationale"
                    )
        elif isinstance(node, ast.Call):
            call_name = dotted_expr_name(node.func)
            if call_name not in {"pytest.skip", "self.skipTest"}:
                continue
            actual_line = map_line(node.lineno)
            if actual_line not in added_lines:
                continue
            reason_text = call_reason_text(node)
            line_text = added_lines.get(actual_line, "")
            prev_line = source_lines.get(actual_line - 1, "")
            if not has_justification(f"{reason_text}\n{line_text}\n{prev_line}", allow_tags):
                violations.append(
                    f"[ANTI-TAMPER] {rel_path}:{actual_line}: Unconditional test skip '{call_name}(...)' "
                    "without tracked issue ref (#123) or 'WHY:' rationale"
                )

    return violations


def scan_brace_comment_spans(source: str, suffix: str = "") -> list[tuple[int, str]]:
    """Extract (1-indexed start line, comment text) pairs from C-style brace source code."""
    results: list[tuple[int, str]] = []
    n = len(source)
    i = 0
    line_no = 1
    in_line_comment = False
    in_block_comment = False
    in_string: str | None = None
    comment_buf: list[str] = []
    comment_start_line = 1
    is_rust = suffix == ".rs"
    is_js_ts = suffix in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if ch == "\n":
                results.append((comment_start_line, "".join(comment_buf)))
                comment_buf.clear()
                in_line_comment = False
                line_no += 1
            else:
                comment_buf.append(ch)
            i += 1
            continue

        if in_block_comment:
            comment_buf.append(ch)
            if ch == "*" and nxt == "/":
                comment_buf.append("/")
                results.append((comment_start_line, "".join(comment_buf)))
                comment_buf.clear()
                in_block_comment = False
                i += 2
                continue
            if ch == "\n":
                line_no += 1
            i += 1
            continue

        if in_string is not None:
            if ch == "\\":
                if nxt == "\n":
                    line_no += 1
                i += 2
                continue
            if ch == in_string:
                in_string = None
            elif ch == "\n":
                line_no += 1
                if in_string in {'"', "'"}:
                    in_string = None
            i += 1
            continue

        if ch == "\n":
            line_no += 1
            i += 1
            continue

        if ch == "/" and nxt == "/":
            in_line_comment = True
            comment_start_line = line_no
            comment_buf = ["/", "/"]
            i += 2
            continue

        if ch == "/" and nxt == "*":
            in_block_comment = True
            comment_start_line = line_no
            comment_buf = ["/", "*"]
            i += 2
            continue

        if ch == "`" and (is_js_ts or suffix == ".go"):
            in_string = "`"
            i += 1
            continue

        if ch == '"' or (ch == "'" and not is_rust):
            in_string = ch
            i += 1
            continue

        i += 1

    if in_line_comment and comment_buf:
        results.append((comment_start_line, "".join(comment_buf)))
    elif in_block_comment and comment_buf:
        results.append((comment_start_line, "".join(comment_buf)))
    return results


def strip_brace_comment_wrapper(comment_text: str) -> str:
    """Strip leading // or /* ... */ markers from a brace-language comment."""
    text = comment_text.strip()
    if text.startswith("//"):
        return text[2:].strip()
    if text.startswith("/*"):
        text = text[2:]
        if text.endswith("*/"):
            text = text[:-2]
        return " ".join(ln.strip().lstrip("*").strip() for ln in text.splitlines()).strip()
    return text


def check_brace_anti_tamper(
    rel_path: str,
    added_lines: dict[int, str],
    full_source: str | None,
    allow_tags: tuple[str, ...] = DEFAULT_RATIONALE_TAGS,
) -> list[str]:
    """Flag bare TS/ESLint suppressions and untracked test skips on added brace-language lines."""
    violations: list[str] = []
    if not added_lines:
        return violations

    suffix = Path(rel_path).suffix.lower()
    if full_source is not None:
        source_lines = {idx + 1: line for idx, line in enumerate(full_source.splitlines())}
        scanned = scan_brace_comment_spans(full_source, suffix=suffix)
        comment_items = [(ln, text) for ln, text in scanned if ln in added_lines]
    else:
        ordered = sorted(added_lines.items())
        ordered_line_nos = [ln for ln, _ in ordered]
        orig_lines = [text for _, text in ordered]
        source_lines = dict(ordered)
        scanned = scan_brace_comment_spans("\n".join(orig_lines), suffix=suffix)
        comment_items = [
            (ordered_line_nos[ln - 1], text)
            for ln, text in scanned
            if 1 <= ln <= len(ordered_line_nos)
        ]

    for line_no, raw_comment in comment_items:
        body = strip_brace_comment_wrapper(raw_comment)
        prev_line = source_lines.get(line_no - 1, "")
        context_text = f"{body}\n{prev_line}"

        if BRACE_TS_NOCHECK_RE.search(body):
            if not has_justification(context_text, allow_tags):
                violations.append(
                    f"[ANTI-TAMPER] {rel_path}:{line_no}: '@ts-nocheck' disables type checking without a 'WHY:' rationale"
                )
            continue

        ts_ignore_m = BRACE_TS_IGNORE_RE.search(body)
        if ts_ignore_m:
            trailing = ts_ignore_m.group(1).lstrip(" \t:-")
            non_space = "".join(trailing.split())
            if len(non_space) < 8 and not has_justification(context_text, allow_tags):
                violations.append(
                    f"[ANTI-TAMPER] {rel_path}:{line_no}: Bare '@ts-ignore' without explanation (>=8 chars) or 'WHY:' rationale"
                )
            continue

        eslint_m = BRACE_ESLINT_DISABLE_RE.search(body)
        if eslint_m:
            trailing = eslint_m.group(1)
            rule_part = trailing.split("--", 1)[0].strip()
            if not rule_part and not has_justification(context_text, allow_tags):
                violations.append(
                    f"[ANTI-TAMPER] {rel_path}:{line_no}: Broad 'eslint-disable' without specific rule name or 'WHY:' rationale"
                )

    if is_test_path(rel_path):
        for line_no, line_text in sorted(added_lines.items()):
            stripped_line = line_text.lstrip()
            if stripped_line.startswith(("//", "/*", "*")):
                continue
            if not BRACE_SKIP_CALL_RE.search(line_text):
                continue
            prev_line = source_lines.get(line_no - 1, "")
            if not has_justification(f"{line_text}\n{prev_line}", allow_tags):
                violations.append(
                    f"[ANTI-TAMPER] {rel_path}:{line_no}: Unconditional test skip without tracked issue ref (#123) or 'WHY:' rationale"
                )

    return violations


def normalize_scope_pattern(raw: str) -> str:
    """Normalize a repo-relative file path or glob pattern for scope matching."""
    return raw.replace("\\", "/").strip().lstrip("./")


def resolve_worker_allowed_files(state_path: Path | None, worker: str, phase: str = "") -> list[str]:
    """Collect assigned file or glob patterns for a worker from podo-dag.state.json."""
    target_worker = worker.strip()
    if state_path is None or not target_worker:
        return []
    state = load_json_dict(state_path)
    phases = state.get("phases")
    if not isinstance(phases, list):
        return []

    patterns: list[str] = []
    seen: set[str] = set()
    target_phase = phase.strip()
    for ph in phases:
        if not isinstance(ph, dict):
            continue
        if target_phase and str(ph.get("id") or "").strip() != target_phase:
            continue
        nodes = ph.get("nodes")
        if not isinstance(nodes, list):
            continue
        for node in nodes:
            if not isinstance(node, dict):
                continue
            node_worker = str(node.get("worker") or "").strip()
            node_id = str(node.get("id") or "").strip()
            if target_worker not in {node_worker, node_id}:
                continue
            raw_list = node.get("allowed_files") or node.get("files") or []
            if not isinstance(raw_list, list):
                continue
            for item in raw_list:
                norm = normalize_scope_pattern(str(item))
                if norm and norm not in seen:
                    seen.add(norm)
                    patterns.append(norm)
    return patterns


def path_matches_scope(rel_path: str, pattern: str) -> bool:
    """Return True if a normalized repo-relative path falls within an allowed scope pattern."""
    if not pattern:
        return False
    if rel_path == pattern:
        return True
    if pattern.endswith("/"):
        return rel_path.startswith(pattern)
    if pattern.endswith("/**"):
        prefix = pattern[:-2]
        if rel_path.startswith(prefix):
            return True
    if fnmatch.fnmatch(rel_path, pattern):
        return True
    try:
        return PurePosixPath(rel_path).match(pattern)
    except ValueError:
        return False


def check_write_scope(changed_files: list[str], allowed_patterns: list[str]) -> list[str]:
    """Flag changed files falling outside the worker's assigned write-scope patterns."""
    norm_patterns = [normalize_scope_pattern(p) for p in allowed_patterns if normalize_scope_pattern(p)]
    if not norm_patterns:
        return []

    violations: list[str] = []
    preview = ", ".join(norm_patterns[:6])
    for raw in sorted({normalize_scope_pattern(f) for f in changed_files if normalize_scope_pattern(f)}):
        if any(path_matches_scope(raw, pat) for pat in norm_patterns):
            continue
        violations.append(
            f"[WRITE-SCOPE] {raw}:1: Modified outside assigned write scope (allowed: {preview})"
        )
    return violations
