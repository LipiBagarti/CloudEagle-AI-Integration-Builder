"""Static syntax and 7-category security scanner service for generated integration code."""
from __future__ import annotations

import ast
import json
import re
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from app.models.schemas import (
    CodeValidateResponse,
    CodeValidationCheck,
    GeneratedFile,
    SecurityFinding,
)

# 1. Hardcoded API keys, passwords, and exposed secrets
HARDCODED_SECRET_PATTERNS = [
    (
        re.compile(r"\bsk-(?:live-|test-|proj-|ant-)?[A-Za-z0-9_-]{12,}\b"),
        "HARDCODED_API_KEY",
        "hardcoded_secrets",
        "critical",
        "Hardcoded API key prefix detected in source code.",
        "Move the key to an environment variable (`os.getenv`) and rotate the exposed token immediately.",
    ),
    (
        re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b"),
        "HARDCODED_GITHUB_TOKEN",
        "exposed_secrets",
        "critical",
        "Hardcoded GitHub token detected.",
        "Revoke the token and inject via environment configuration instead.",
    ),
    (
        re.compile(r"\bAIza[A-Za-z0-9_-]{20,}\b"),
        "HARDCODED_GOOGLE_KEY",
        "exposed_secrets",
        "critical",
        "Hardcoded Google/Gemini API key literal detected.",
        "Store the credential in GEMINI_API_KEY and read it via os.getenv().",
    ),
    (
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "HARDCODED_AWS_ACCESS_KEY",
        "exposed_secrets",
        "critical",
        "Hardcoded AWS Access Key ID detected.",
        "Remove the static key and load short-lived IAM credentials from the runtime environment.",
    ),
    (
        re.compile(r"Authorization[\"']\s*:\s*[\"']Bearer\s+[A-Za-z0-9._\-]{16,}[\"']", re.I),
        "HARDCODED_BEARER_TOKEN",
        "exposed_secrets",
        "critical",
        "Hardcoded Bearer Authorization header detected.",
        "Construct Authorization headers dynamically from `os.getenv(...)` or OAuth token exchange.",
    ),
    (
        re.compile(r"-----BEGIN\s+(?:RSA\s+|EC\s+|OPENSSH\s+)?PRIVATE\s+KEY-----"),
        "EXPOSED_PRIVATE_KEY",
        "exposed_secrets",
        "critical",
        "Embedded PEM private key block detected.",
        "Never embed private keys inside connector code; load from secret manager or mounted vault.",
    ),
    (
        re.compile(
            r"""\b(?:password|passwd|client_secret|secret_key|api_key|access_token)\s*=\s*["']([^"'\s{]{8,})["']""",
            re.I,
        ),
        "HARDCODED_CREDENTIAL_ASSIGNMENT",
        "hardcoded_secrets",
        "critical",
        "Credential assignment uses a non-empty hardcoded string literal instead of os.getenv().",
        "Replace the literal value with `os.getenv(\"ENV_VAR_NAME\", \"\")` and define an empty entry in .env.example.",
    ),
]

# 2. Unsafe code execution & transport rules
UNSAFE_PATTERNS = [
    (
        re.compile(r"\b(eval|exec)\s*\("),
        "UNSAFE_DYNAMIC_EXECUTION",
        "unsafe_execution",
        "critical",
        "Dynamic eval()/exec() executes arbitrary code and creates a remote code execution risk.",
        "Replace eval()/exec() with deterministic data parsing (e.g., json.loads).",
    ),
    (
        re.compile(r"verify\s*=\s*False"),
        "TLS_VERIFICATION_DISABLED",
        "insecure_http",
        "critical",
        "Disabling TLS certificate validation (`verify=False`) exposes OAuth tokens and PII to MITM interception.",
        "Remove `verify=False` so httpx enforces standard CA certificate validation.",
    ),
    (
        re.compile(r"_create_unverified_context"),
        "INSECURE_SSL_CONTEXT",
        "insecure_http",
        "high",
        "ssl._create_unverified_context() bypasses TLS certificate checks.",
        "Use `ssl.create_default_context()` for encrypted SaaS API transport.",
    ),
    (
        re.compile(r"shell\s*=\s*True"),
        "UNSAFE_SUBPROCESS_SHELL",
        "unsafe_execution",
        "critical",
        "Subprocess invocation with `shell=True` risks shell command injection.",
        "Avoid subprocess inside connectors or pass argument lists with `shell=False`.",
    ),
    (
        re.compile(r"\byaml\.load\s*\((?![^)]*SafeLoader)"),
        "UNSAFE_YAML_DESERIALIZATION",
        "unsafe_execution",
        "high",
        "Unbounded `yaml.load()` without `Loader=yaml.SafeLoader` can instantiate arbitrary Python objects.",
        "Switch to `yaml.safe_load(...)`.",
    ),
    (
        re.compile(r"""["']http://(?!localhost\b|127\.0\.0\.1\b|\[::1\]|example\.com)[A-Za-z0-9.-]+\.[A-Za-z]{2,}"""),
        "INSECURE_HTTP_ENDPOINT",
        "insecure_http",
        "high",
        "Cleartext `http://` external API URL detected; bearer tokens and user data would be sent unencrypted.",
        "Upgrade all SaaS API base and token endpoints to `https://`.",
    ),
]

# 3. Excessive permissions / broad OAuth scopes
EXCESSIVE_SCOPE_PATTERN = re.compile(
    r"""(?:scope|scopes|read_only_scope)["']?\s*[:=]\s*["'][^"']*\b(admin(?::[a-z*]+)?|\*|root|superuser|write:all|delete:\*|org:admin)\b""",
    re.I,
)

# 4. Sensitive data leaked in logs
SENSITIVE_LOG_PATTERN = re.compile(
    r"""(?:logger|logging)\.(?:debug|info|warning|error|critical)\s*\([^)]*(?:password|client_secret|access_token|api_key|authorization\s*header|raw_secret)""",
    re.I,
)

# 5. Dangerous or unpinned dependencies in requirements.txt
DANGEROUS_PACKAGES = {
    "pickle5": ("critical", "Legacy pickle serialization package can execute arbitrary payloads."),
    "pycrypto": ("high", "Unmaintained cryptography library with known CVEs; use `cryptography` instead."),
    "telnetlib": ("high", "Cleartext protocol dependency is disallowed for SaaS connectors."),
}

DANGEROUS_SANDBOX_MODULES = {
    "subprocess",
    "ctypes",
    "pty",
    "pickle",
    "marshal",
    "commands",
    "popen2",
}

DANGEROUS_SANDBOX_ATTRS = {
    ("os", "system"),
    ("os", "popen"),
    ("os", "spawnl"),
    ("os", "spawnv"),
    ("os", "execv"),
    ("os", "execl"),
    ("importlib", "import_module"),
}

SCAN_CHECKS_RUN = [
    "Hardcoded API keys & passwords",
    "Exposed secrets & populated .env.example check",
    "Unsafe code execution (AST + dynamic eval/subprocess)",
    "Insecure HTTP connections & TLS certificate validation",
    "Dangerous or unpinned dependencies (requirements.txt)",
    "Excessive OAuth API permissions & wildcard scopes",
    "Sensitive information in structured logs",
]


def _find_line_snippet(content: str, pattern: re.Pattern[str]) -> Tuple[Optional[int], str]:
    for idx, line in enumerate(content.splitlines(), start=1):
        if pattern.search(line):
            return idx, line.strip()[:160]
    return None, ""


def _check_balanced_delimiters(content: str) -> bool:
    pairs = {"(": ")", "{": "}", "[": "]"}
    closing = {")": "(", "}": "{", "]": "["}
    stack: List[str] = []
    in_single = False
    in_double = False
    in_backtick = False
    escaped = False

    for ch in content:
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == "'" and not in_double and not in_backtick:
            in_single = not in_single
            continue
        if ch == '"' and not in_single and not in_backtick:
            in_double = not in_double
            continue
        if ch == "`" and not in_single and not in_double:
            in_backtick = not in_backtick
            continue
        if in_single or in_double or in_backtick:
            continue

        if ch in pairs:
            stack.append(ch)
        elif ch in closing:
            if not stack or stack[-1] != closing[ch]:
                return False
            stack.pop()
    return len(stack) == 0


def _ast_security_scan(tree: ast.AST, file_path: str, lines: List[str]) -> List[SecurityFinding]:
    """Inspect Python AST for banned process/system primitives before sandbox execution."""
    findings: List[SecurityFinding] = []
    for node in ast.walk(tree):
        lineno = getattr(node, "lineno", None)
        snippet = lines[lineno - 1].strip()[:160] if lineno and lineno <= len(lines) else ""
        if isinstance(node, ast.Import):
            for alias in node.names:
                top_mod = alias.name.split(".")[0]
                if top_mod in DANGEROUS_SANDBOX_MODULES:
                    findings.append(
                        SecurityFinding(
                            severity="critical",
                            category="unsafe_execution",
                            rule="DISALLOWED_SANDBOX_IMPORT",
                            file_path=file_path,
                            line_number=lineno,
                            code_snippet=snippet,
                            message=f"Import of '{alias.name}' is blocked by sandbox security policy.",
                            explanation="System process, ctypes, or unsafe binary deserialization modules violate isolated connector policy.",
                            recommendation="Remove the restricted import and use typed httpx REST calls and JSON serialization.",
                        )
                    )
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".")[0]
            if mod in DANGEROUS_SANDBOX_MODULES:
                findings.append(
                    SecurityFinding(
                        severity="critical",
                        category="unsafe_execution",
                        rule="DISALLOWED_SANDBOX_IMPORT",
                        file_path=file_path,
                        line_number=lineno,
                        code_snippet=snippet,
                        message=f"Import from '{node.module}' is blocked by sandbox security policy.",
                        explanation="Importing restricted execution primitives allows bypassing sandbox guarantees.",
                        recommendation="Remove the unsafe import and rely solely on vetted SDK/HTTP modules.",
                    )
                )
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec", "__import__", "compile"):
                findings.append(
                    SecurityFinding(
                        severity="critical",
                        category="unsafe_execution",
                        rule="DISALLOWED_BUILTIN_CALL",
                        file_path=file_path,
                        line_number=lineno,
                        code_snippet=snippet,
                        message=f"Call to '{node.func.id}()' is prohibited by sandbox security policy.",
                        explanation="Dynamic code compilation/execution builtins are disallowed in generated integrations.",
                        recommendation="Use safe declarative mapping or JSON deserialization instead.",
                    )
                )
            elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
                pair = (node.func.value.id, node.func.attr)
                if pair in DANGEROUS_SANDBOX_ATTRS:
                    findings.append(
                        SecurityFinding(
                            severity="critical",
                            category="unsafe_execution",
                            rule="DISALLOWED_SYSTEM_CALL",
                            file_path=file_path,
                            line_number=lineno,
                            code_snippet=snippet,
                            message=f"Call to '{pair[0]}.{pair[1]}()' is prohibited by sandbox security policy.",
                            explanation="Operating system shell/process execution APIs are forbidden in SaaS connectors.",
                            recommendation="Remove OS command invocations and communicate strictly via HTTPS APIs.",
                        )
                    )
    return findings


def _scan_requirements_file(file_obj: GeneratedFile) -> List[SecurityFinding]:
    findings: List[SecurityFinding] = []
    for idx, raw_line in enumerate(file_obj.content.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        low = line.lower()
        if "git+http://" in low or "http://" in low:
            findings.append(
                SecurityFinding(
                    severity="high",
                    category="dangerous_dependencies",
                    rule="INSECURE_DEPENDENCY_URL",
                    file_path=file_obj.path,
                    line_number=idx,
                    code_snippet=line[:160],
                    message=f"Unencrypted remote dependency URI detected: '{line}'.",
                    explanation="Installing dependencies over cleartext http:// or arbitrary git URLs exposes builds to supply-chain tampering.",
                    recommendation="Depend only on version-constrained packages published to HTTPS PyPI.",
                )
            )
            continue

        pkg_name = re.split(r"[=<>!~;\s\[]", low, maxsplit=1)[0]
        if pkg_name in DANGEROUS_PACKAGES:
            sev, expl = DANGEROUS_PACKAGES[pkg_name]
            findings.append(
                SecurityFinding(
                    severity=sev,  # type: ignore[arg-type]
                    category="dangerous_dependencies",
                    rule="DANGEROUS_DEPENDENCY",
                    file_path=file_obj.path,
                    line_number=idx,
                    code_snippet=line[:160],
                    message=f"Disallowed or risky dependency '{pkg_name}' in requirements.txt.",
                    explanation=expl,
                    recommendation=f"Remove '{pkg_name}' from requirements.txt.",
                )
            )
        elif "==" not in line and ">=" not in line and "~=" not in line:
            findings.append(
                SecurityFinding(
                    severity="low",
                    category="dangerous_dependencies",
                    rule="UNPINNED_DEPENDENCY",
                    file_path=file_obj.path,
                    line_number=idx,
                    code_snippet=line[:160],
                    message=f"Dependency '{line}' lacks a minimum or exact version pin.",
                    explanation="Unpinned dependencies can introduce unexpected breaking changes or vulnerable transitive releases.",
                    recommendation=f"Pin version constraints (for example `{pkg_name}>=...` or `{pkg_name}==...`).",
                )
            )
    return findings


def validate_code_bundle(files: List[GeneratedFile], language: str) -> CodeValidateResponse:
    """Run AST/structural syntax checks and 7-category static security scanner across files."""
    checks: List[CodeValidationCheck] = []
    findings: List[SecurityFinding] = []
    all_syntax_ok = True

    for f in files:
        syntax_ok = True
        msg = "Syntax verified"
        file_lines = f.content.splitlines()

        if f.path.endswith(".py"):
            try:
                tree = ast.parse(f.content, filename=f.path)
                msg = "Python AST parsed cleanly"
                findings.extend(_ast_security_scan(tree, f.path, file_lines))
            except SyntaxError as exc:
                syntax_ok = False
                msg = f"Python syntax error at line {exc.lineno}: {exc.msg}"
                findings.append(
                    SecurityFinding(
                        severity="critical",
                        category="unsafe_execution",
                        rule="PYTHON_SYNTAX_ERROR",
                        file_path=f.path,
                        line_number=exc.lineno,
                        code_snippet=file_lines[exc.lineno - 1].strip()[:160]
                        if exc.lineno and exc.lineno <= len(file_lines)
                        else "",
                        message=msg,
                        explanation="Syntax errors prevent safe static analysis and isolated container execution.",
                        recommendation="Fix the syntax error or apply an AI Debug patch.",
                    )
                )
        elif f.path.endswith(".json"):
            try:
                json.loads(f.content)
                msg = "Valid JSON document"
            except json.JSONDecodeError as exc:
                syntax_ok = False
                msg = f"Invalid JSON at line {exc.lineno}: {exc.msg}"
        elif f.path.endswith(".env.example"):
            for idx, line in enumerate(file_lines, start=1):
                stripped_line = line.strip()
                if not stripped_line or stripped_line.startswith("#") or "=" not in stripped_line:
                    continue
                k, v = stripped_line.split("=", 1)
                if any(tok in k.upper() for tok in ("SECRET", "TOKEN", "PASSWORD", "API_KEY")) and v.strip():
                    findings.append(
                        SecurityFinding(
                            severity="critical",
                            category="exposed_secrets",
                            rule="NON_EMPTY_ENV_EXAMPLE_CREDENTIAL",
                            file_path=f.path,
                            line_number=idx,
                            code_snippet=f"{k.strip()}=***",
                            message=f".env.example key '{k.strip()}' must not contain a real credential value.",
                            explanation=".env.example is intended to be committed to source control; populated credentials risk immediate repository leakage.",
                            recommendation=f"Leave `{k.strip()}=` empty in .env.example and populate secrets only in untracked .env files.",
                        )
                    )
            msg = ".env.example credential safety verified"
        elif f.name == "requirements.txt" or f.path.endswith("requirements.txt"):
            findings.extend(_scan_requirements_file(f))
            msg = "Dependency manifest scanned"
        elif f.path.endswith((".ts", ".js", ".go")):
            if not f.content.strip():
                syntax_ok = False
                msg = "File content is empty"
            elif not _check_balanced_delimiters(f.content):
                syntax_ok = False
                msg = "Unbalanced brackets or braces detected"
            else:
                msg = f"{f.language.title()} structural checks passed"

        if not syntax_ok:
            all_syntax_ok = False

        checks.append(
            CodeValidationCheck(
                file_path=f.path,
                language=f.language,
                syntax_valid=syntax_ok,
                message=msg,
            )
        )

        # Skip credential/HTTP scans on markdown documentation files except secret token regexes
        for pattern, rule_name, cat, sev, expl, rec in HARDCODED_SECRET_PATTERNS:
            if pattern.search(f.content):
                lineno, snippet = _find_line_snippet(f.content, pattern)
                findings.append(
                    SecurityFinding(
                        severity=sev,  # type: ignore[arg-type]
                        category=cat,
                        rule=rule_name,
                        file_path=f.path,
                        line_number=lineno,
                        code_snippet=snippet,
                        message="Potential hardcoded secret or API key detected; secrets must load from environment or vault.",
                        explanation=expl,
                        recommendation=rec,
                    )
                )

        if f.path.endswith((".py", ".ts", ".js", ".go")):
            for pattern, rule_name, cat, sev, expl, rec in UNSAFE_PATTERNS:
                if pattern.search(f.content):
                    lineno, snippet = _find_line_snippet(f.content, pattern)
                    findings.append(
                        SecurityFinding(
                            severity=sev,  # type: ignore[arg-type]
                            category=cat,
                            rule=rule_name,
                            file_path=f.path,
                            line_number=lineno,
                            code_snippet=snippet,
                            message=expl,
                            explanation=expl,
                            recommendation=rec,
                        )
                    )

            if EXCESSIVE_SCOPE_PATTERN.search(f.content):
                lineno, snippet = _find_line_snippet(f.content, EXCESSIVE_SCOPE_PATTERN)
                findings.append(
                    SecurityFinding(
                        severity="high",
                        category="excessive_permissions",
                        rule="EXCESSIVE_API_PERMISSIONS",
                        file_path=f.path,
                        line_number=lineno,
                        code_snippet=snippet,
                        message="Overly permissive OAuth/API scope (`admin`, `*`, or write scope) requested.",
                        explanation="CloudEagle connectors only require least-privilege read scopes (such as `users:read usage:read`) to sync directory and license usage.",
                        recommendation="Restrict requested scopes to read-only directory and usage telemetry.",
                    )
                )

            if SENSITIVE_LOG_PATTERN.search(f.content) and "REDACTED" not in f.content and "redact" not in f.content.lower():
                lineno, snippet = _find_line_snippet(f.content, SENSITIVE_LOG_PATTERN)
                findings.append(
                    SecurityFinding(
                        severity="high",
                        category="sensitive_logging",
                        rule="SENSITIVE_DATA_IN_LOGS",
                        file_path=f.path,
                        line_number=lineno,
                        code_snippet=snippet,
                        message="Potential sensitive credential or Authorization value referenced inside log call without redaction.",
                        explanation="Unfiltered logging calls can persist bearer tokens or API keys into central observability sinks.",
                        recommendation="Route logs through `SecretRedactionFilter` and never pass secrets or auth headers into log messages.",
                    )
                )

    combined_source = "\n".join(f.content for f in files)
    if "429" not in combined_source and "Retry-After" not in combined_source:
        findings.append(
            SecurityFinding(
                severity="medium",
                category="resilience",
                rule="RATE_LIMIT_GUARDRAIL_MISSING",
                file_path="bundle",
                line_number=None,
                code_snippet="",
                message="Rate-limit 429 / Retry-After handling was not detected; enable Error Handling before prod.",
                explanation="Missing HTTP 429 Retry-After backoff risks account throttling or retry storms.",
                recommendation="Enable the Error Handling module in Configure Integration to emit `execute_with_backoff()`.",
            )
        )
    if "REDACTED" not in combined_source:
        findings.append(
            SecurityFinding(
                severity="medium",
                category="sensitive_logging",
                rule="LOG_REDACTION_MISSING",
                file_path="bundle",
                line_number=None,
                code_snippet="",
                message="Secret redaction filter was not detected; enable Logging safeguards before prod.",
                explanation="Without a redaction logging filter, accidental token strings or exception traces may leak credentials.",
                recommendation="Enable the Logging module in Configure Integration to include `SecretRedactionFilter`.",
            )
        )

    counts: Dict[str, int] = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for item in findings:
        if item.severity in counts:
            counts[item.severity] += 1
        elif item.severity == "warning":
            counts["medium"] += 1

    penalty = (
        counts["critical"] * 25
        + counts["high"] * 12
        + counts["medium"] * 5
        + counts["low"] * 2
    )
    security_score = max(0, min(100, 100 - penalty))
    if security_score >= 90 and counts["critical"] == 0:
        grade = "A"
    elif security_score >= 75 and counts["critical"] == 0:
        grade = "B"
    elif security_score >= 60:
        grade = "C"
    elif security_score >= 40:
        grade = "D"
    else:
        grade = "F"

    sandbox_blocked = counts["critical"] > 0 or not all_syntax_ok
    valid = not sandbox_blocked
    summary = (
        f"Security Score {security_score}/100 ({grade}): scanned {len(files)} file(s) — "
        f"{counts['critical']} Critical, {counts['high']} High, {counts['medium']} Medium, {counts['low']} Low."
    )
    return CodeValidateResponse(
        valid=valid,
        language=language,
        files_checked=len(files),
        security_score=security_score,
        grade=grade,
        sandbox_blocked=sandbox_blocked,
        severity_counts=counts,
        checks_run=list(SCAN_CHECKS_RUN),
        scanned_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        checks=checks,
        security_findings=findings,
        summary=summary,
    )


def scan_code_for_sandbox(files: List[GeneratedFile], language: str) -> CodeValidateResponse:
    """Mandatory pre-execution static + security scan before launching any sandbox container."""
    return validate_code_bundle(files=files, language=language)
