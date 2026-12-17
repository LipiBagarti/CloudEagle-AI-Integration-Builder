"""Safe HTTP documentation fetcher with strict SSRF protection, DNS revalidation, and redirect validation."""
from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass, field
from typing import List, Set, Tuple
from urllib.parse import urljoin, urlparse

import httpx

from app.core.exceptions import (
    DocumentationFetchError,
    DocumentationParseError,
    SsrfBlockedError,
)
from app.core.logging import get_logger
from app.core.security import sanitize_docs_url

logger = get_logger("integrateai.services.url_fetcher")

BLOCKED_HOSTNAMES: Set[str] = {
    "0",
    "0.0.0.0",
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata",
    "metadata.google.internal",
    "metadata.azure.internal",
    "metadata.aws.internal",
    "instance-data",
    "kubernetes.default",
    "kubernetes.default.svc",
}

BLOCKED_PORTS: Set[int] = {
    21,
    22,
    23,
    25,
    53,
    110,
    111,
    135,
    139,
    445,
    1433,
    1521,
    2049,
    2375,
    2376,
    3306,
    3389,
    5432,
    5900,
    6379,
    9200,
    11211,
    27017,
}

CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")
BENCHMARK_NETWORK = ipaddress.ip_network("198.18.0.0/15")
THIS_HOST_NETWORK = ipaddress.ip_network("0.0.0.0/8")

ALLOWED_CONTENT_PREFIXES = (
    "text/html",
    "application/json",
    "application/openapi+json",
    "application/vnd.oai.openapi",
    "application/yaml",
    "application/x-yaml",
    "text/yaml",
    "text/x-yaml",
    "text/plain",
    "application/xhtml+xml",
)

NON_STANDARD_IP_RE = re.compile(r"^(?:0x[0-9a-f]+|0[0-7]+|\d+)$", re.IGNORECASE)


@dataclass(frozen=True)
class FetchedDocument:
    final_url: str
    content_type: str
    text: str
    status_code: int = 200
    redirects_followed: int = 0
    dns_revalidations: int = 0
    validated_ips: List[str] = field(default_factory=list)
    bytes_read: int = 0


def _assert_public_ip(ip_str: str, hostname: str) -> str:
    """Reject private, loopback, link-local, multicast, CGNAT, or reserved IPs."""
    clean_ip = (ip_str or "").split("%", 1)[0].strip()
    try:
        ip_obj = ipaddress.ip_address(clean_ip)
    except ValueError as exc:
        raise SsrfBlockedError(f"Invalid IP address resolved for host '{hostname}'.") from exc

    if ip_obj.version == 6:
        if ip_obj.ipv4_mapped is not None:
            _assert_public_ip(str(ip_obj.ipv4_mapped), hostname)
        if ip_obj.sixtofour is not None:
            _assert_public_ip(str(ip_obj.sixtofour), hostname)

    is_special_v4 = ip_obj.version == 4 and (
        ip_obj in CGNAT_NETWORK
        or ip_obj in BENCHMARK_NETWORK
        or ip_obj in THIS_HOST_NETWORK
    )

    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or is_special_v4
    ):
        raise SsrfBlockedError(
            f"Access denied: documentation URL host '{hostname}' resolves to a restricted private, loopback, or internal network address.",
            details={"hostname": hostname},
        )
    return str(ip_obj)


def _has_obfuscated_ip_label(hostname: str) -> bool:
    """Detect decimal integer, octal, or hexadecimal IP literal bypass attempts."""
    if NON_STANDARD_IP_RE.match(hostname):
        return True
    labels = hostname.split(".")
    if len(labels) == 4 and all(
        re.match(r"^(?:0x[0-9a-f]+|0[0-7]+|\d+)$", lbl, re.IGNORECASE) for lbl in labels
    ):
        if any(lbl.lower().startswith("0x") or (len(lbl) > 1 and lbl.startswith("0")) for lbl in labels):
            return True
    return False


def resolve_and_validate_url(url: str, resolve_dns: bool = True) -> Tuple[str, List[str]]:
    """Validate URL syntax, port, hostname, and DNS resolution; returns (clean_url, validated_ips)."""
    try:
        clean_url = sanitize_docs_url(url)
    except ValueError as exc:
        raise SsrfBlockedError(str(exc)) from exc

    parsed = urlparse(clean_url)
    hostname = (parsed.hostname or "").strip().lower().rstrip(".")

    if not hostname:
        raise SsrfBlockedError("Documentation URL must specify a valid public hostname.")

    if parsed.port is not None and parsed.port in BLOCKED_PORTS:
        raise SsrfBlockedError(
            f"Access denied: TCP port {parsed.port} is blocked for external documentation fetches.",
            details={"hostname": hostname, "port": parsed.port},
        )

    if (
        hostname in BLOCKED_HOSTNAMES
        or hostname.endswith(".localhost")
        or hostname.endswith(".local")
        or hostname.endswith(".internal")
        or hostname.endswith(".localdomain")
        or hostname.endswith(".home.arpa")
    ):
        raise SsrfBlockedError(
            f"Access denied: internal or localhost domain '{hostname}' is not permitted.",
            details={"hostname": hostname},
        )

    # Check literal IP addresses before hostname obfuscation rules
    try:
        ipaddress.ip_address(hostname.split("%", 1)[0])
        normalized = _assert_public_ip(hostname, hostname)
        return clean_url, [normalized]
    except ValueError:
        pass

    if _has_obfuscated_ip_label(hostname):
        raise SsrfBlockedError(
            f"Access denied: non-standard IP host representation '{hostname}' is not permitted.",
            details={"hostname": hostname},
        )

    if not resolve_dns:
        return clean_url, []

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise DocumentationFetchError(
            f"Unable to resolve public documentation hostname '{hostname}'. Verify the URL or switch to Demo Fixture mode.",
            details={"hostname": hostname},
        ) from exc

    if not addr_info:
        raise DocumentationFetchError(
            f"No network addresses resolved for '{hostname}'.",
            details={"hostname": hostname},
        )

    validated_ips: List[str] = []
    for entry in addr_info:
        resolved_ip = _assert_public_ip(entry[4][0], hostname)
        if resolved_ip not in validated_ips:
            validated_ips.append(resolved_ip)

    return clean_url, validated_ips


def validate_public_url(url: str, resolve_dns: bool = True) -> str:
    """Validate URL syntax and ensure host does not target localhost or internal networks."""
    clean_url, _ = resolve_and_validate_url(url, resolve_dns=resolve_dns)
    return clean_url


def validate_redirect_url(current_url: str, location: str) -> str:
    """Resolve redirect Location against current_url and validate destination against SSRF rules."""
    resolved = urljoin(current_url, location)
    return validate_public_url(resolved, resolve_dns=True)


def _assert_connected_peer_public(resp: httpx.Response, hostname: str) -> None:
    """Verify actual connected socket peer IP on live streams before reading payload."""
    net_stream = resp.extensions.get("network_stream")
    if net_stream is None or not hasattr(net_stream, "get_extra_info"):
        return
    server_addr = net_stream.get_extra_info("server_addr")
    if isinstance(server_addr, (tuple, list)) and server_addr:
        _assert_public_ip(str(server_addr[0]), hostname)


def fetch_public_documentation(
    url: str,
    timeout_seconds: float = 10.0,
    max_bytes: int = 2 * 1024 * 1024,
    max_redirects: int = 5,
) -> FetchedDocument:
    """Safely fetch public HTML or OpenAPI JSON/YAML documentation with SSRF checks, DNS revalidation, and redirect validation."""
    current_url, initial_ips = resolve_and_validate_url(url, resolve_dns=True)
    visited_urls: Set[str] = {current_url}
    dns_revalidations = 0
    redirects_followed = 0
    latest_ips = list(initial_ips)

    headers = {
        "User-Agent": "IntegrateAI-DocAnalyzer/1.0 (+https://integrateai.io)",
        "Accept": "application/json, application/yaml, text/yaml, text/html;q=0.9, */*;q=0.1",
    }

    with httpx.Client(
        follow_redirects=False,
        timeout=httpx.Timeout(timeout_seconds),
        headers=headers,
    ) as client:
        for hop in range(max_redirects + 1):
            # Revalidate DNS immediately before each HTTP hop to mitigate DNS rebinding TOCTOU
            current_url, revalidated_ips = resolve_and_validate_url(current_url, resolve_dns=True)
            dns_revalidations += 1
            if revalidated_ips:
                latest_ips = revalidated_ips
            parsed_host = (urlparse(current_url).hostname or "").strip().lower()

            try:
                with client.stream("GET", current_url) as resp:
                    _assert_connected_peer_public(resp, parsed_host)

                    if resp.status_code in (301, 302, 303, 307, 308):
                        location = resp.headers.get("location")
                        if not location:
                            raise DocumentationFetchError(
                                f"Redirect response ({resp.status_code}) missing Location header."
                            )
                        if hop >= max_redirects:
                            raise DocumentationFetchError(
                                f"Exceeded maximum {max_redirects} redirects while fetching documentation URL."
                            )
                        next_url = validate_redirect_url(current_url, location)
                        if next_url in visited_urls:
                            raise DocumentationFetchError(
                                "Redirect loop detected while fetching documentation URL.",
                                details={"url": next_url},
                            )
                        visited_urls.add(next_url)
                        redirects_followed += 1
                        current_url = next_url
                        continue

                    if resp.status_code >= 400:
                        raise DocumentationFetchError(
                            f"Documentation server returned HTTP {resp.status_code} for '{current_url}'.",
                            details={"status_code": resp.status_code, "url": current_url},
                        )

                    content_type = (resp.headers.get("content-type") or "text/plain").split(";")[0].strip().lower()
                    if content_type and not any(
                        content_type.startswith(prefix) for prefix in ALLOWED_CONTENT_PREFIXES
                    ):
                        raise DocumentationParseError(
                            f"Unsupported documentation content type '{content_type}'. Expected OpenAPI JSON, YAML, or HTML.",
                            details={"content_type": content_type},
                        )

                    chunks = []
                    total_bytes = 0
                    for chunk in resp.iter_bytes():
                        total_bytes += len(chunk)
                        if total_bytes > max_bytes:
                            raise DocumentationParseError(
                                f"Documentation payload exceeded maximum safe limit ({max_bytes // 1024} KB)."
                            )
                        chunks.append(chunk)

                    raw_bytes = b"".join(chunks)
                    encoding = resp.encoding or "utf-8"
                    text = raw_bytes.decode(encoding, errors="replace")
                    logger.info(
                        "Fetched public documentation",
                        extra={
                            "structured_data": {
                                "url": current_url,
                                "content_type": content_type,
                                "bytes": len(raw_bytes),
                                "redirects_followed": redirects_followed,
                                "dns_revalidations": dns_revalidations,
                            }
                        },
                    )
                    return FetchedDocument(
                        final_url=current_url,
                        content_type=content_type,
                        text=text,
                        status_code=resp.status_code,
                        redirects_followed=redirects_followed,
                        dns_revalidations=dns_revalidations,
                        validated_ips=latest_ips,
                        bytes_read=len(raw_bytes),
                    )
            except httpx.TimeoutException as exc:
                raise DocumentationFetchError(
                    f"Timed out after {timeout_seconds}s fetching '{current_url}'."
                ) from exc
            except httpx.HTTPError as exc:
                raise DocumentationFetchError(
                    f"Network error while fetching '{current_url}': {type(exc).__name__}."
                ) from exc

    raise DocumentationFetchError("Exceeded redirect hops fetching documentation.")
