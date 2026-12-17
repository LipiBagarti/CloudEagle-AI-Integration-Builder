"""Security helpers for secret redaction and URL sanitization."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse, urlunparse

REDACTED_VALUE = "***REDACTED***"

SENSITIVE_KEY_PATTERN = re.compile(
    r"(token|secret|password|passwd|api_?key|authorization|private_?key|credential|cookie|jwt)",
    re.IGNORECASE,
)

SECRET_VALUE_PATTERNS = [
    re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE),
    re.compile(r"(Basic\s+)[A-Za-z0-9+/=]{8,}", re.IGNORECASE),
    re.compile(r"\bsk-(?:live-|test-|proj-)?[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"(https?://)([^:/\s@]+):([^@/\s]+)@", re.IGNORECASE),
]


def redact_string(value: str) -> str:
    """Scrub embedded credentials and secret token formats from text."""
    if not value:
        return value
    sanitized = value
    for idx, pattern in enumerate(SECRET_VALUE_PATTERNS):
        if idx in (0, 1):
            sanitized = pattern.sub(rf"\1{REDACTED_VALUE}", sanitized)
        elif idx == 6:
            sanitized = pattern.sub(rf"\1{REDACTED_VALUE}@", sanitized)
        else:
            sanitized = pattern.sub(REDACTED_VALUE, sanitized)
    return sanitized


def redact_mapping(data: Any) -> Any:
    """Recursively redact sensitive keys and token-shaped strings from nested structures."""
    if isinstance(data, dict):
        result = {}
        for key, val in data.items():
            key_str = str(key)
            if SENSITIVE_KEY_PATTERN.search(key_str):
                result[key_str] = REDACTED_VALUE if val not in (None, "") else val
            else:
                result[key_str] = redact_mapping(val)
        return result
    if isinstance(data, list):
        return [redact_mapping(item) for item in data]
    if isinstance(data, tuple):
        return tuple(redact_mapping(item) for item in data)
    if isinstance(data, str):
        return redact_string(data)
    if isinstance(data, (int, float, bool)) or data is None:
        return data
    return redact_string(str(data))


def sanitize_docs_url(url: str) -> str:
    """Validate HTTP(S) URL and strip any embedded username/password userinfo."""
    raw = (url or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("Documentation URL must be a valid http:// or https:// URL.")

    hostname = parsed.hostname or ""
    if not hostname:
        raise ValueError("Documentation URL must contain a valid hostname.")

    host_part = f"[{hostname}]" if ":" in hostname else hostname
    port_part = f":{parsed.port}" if parsed.port else ""
    clean_netloc = f"{host_part}{port_part}"
    return urlunparse(
        (parsed.scheme.lower(), clean_netloc, parsed.path or "", parsed.params, parsed.query, parsed.fragment)
    )
