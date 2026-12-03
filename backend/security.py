"""Passive security checks for explicitly allowlisted AZER-owned web hosts.

This module performs one bounded HTTPS GET to the root path and inspects response
headers only. It does not exploit vulnerabilities, crawl, brute-force, or modify targets.
"""
from __future__ import annotations

import ipaddress
import os
import socket
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import urlsplit


@dataclass
class Finding:
    code: str
    severity: str
    title: str
    detail: str
    recommendation: str


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str):
        return None


def _allowed_hosts() -> set[str]:
    return {
        item.strip().lower().rstrip(".")
        for item in os.getenv("AZER_SECURITY_ALLOWED_HOSTS", "").split(",")
        if item.strip()
    }


def _validate_public_host(host: str) -> None:
    allowed = _allowed_hosts()
    normalized = host.lower().rstrip(".")
    if not allowed or normalized not in allowed:
        raise ValueError("Target host is not in AZER_SECURITY_ALLOWED_HOSTS.")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(normalized, 443, type=socket.SOCK_STREAM)}
    except socket.gaierror as exc:
        raise ValueError("Target hostname could not be resolved.") from exc
    if not addresses:
        raise ValueError("Target hostname has no resolved addresses.")
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global:
            raise ValueError("Target resolves to a non-public IP address; scan blocked.")


def scan_https_headers(host: str) -> dict[str, Any]:
    """Inspect security headers on https://<allowlisted-host>/ without following redirects."""
    normalized = host.strip().lower().rstrip(".")
    if not normalized or "/" in normalized or ":" in normalized or "@" in normalized:
        raise ValueError("Provide a hostname only, without scheme, path, or port.")
    _validate_public_host(normalized)

    request = urllib.request.Request(
        f"https://{normalized}/",
        headers={"User-Agent": "AZER-CyberDefense/1.0 (passive security audit)"},
        method="GET",
    )
    opener = urllib.request.build_opener(_NoRedirect())
    status = None
    headers = {}
    try:
        with opener.open(request, timeout=8) as response:
            status = response.status
            headers = dict(response.headers.items())
    except urllib.error.HTTPError as exc:
        status = exc.code
        headers = dict(exc.headers.items()) if exc.headers else {}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ValueError(f"HTTPS request failed: {type(exc).__name__}") from exc

    normalized_headers = {key.lower(): value for key, value in headers.items()}
    findings: list[Finding] = []
    checks = [
        ("strict-transport-security", "high", "HTTP Strict Transport Security is missing",
         "Enable HSTS after confirming the entire site is HTTPS.", "Add Strict-Transport-Security with an appropriate max-age; consider includeSubDomains only when all subdomains support HTTPS."),
        ("content-security-policy", "medium", "Content Security Policy is missing",
         "A CSP can reduce the impact of content-injection vulnerabilities.", "Define a restrictive Content-Security-Policy and test it in report-only mode before enforcement."),
        ("x-content-type-options", "low", "X-Content-Type-Options is missing",
         "Browsers may MIME-sniff responses.", "Set X-Content-Type-Options: nosniff."),
        ("referrer-policy", "low", "Referrer-Policy is missing",
         "Referrer information may be disclosed more broadly than intended.", "Set a policy such as strict-origin-when-cross-origin."),
        ("permissions-policy", "low", "Permissions-Policy is missing",
         "Browser features are not explicitly restricted by response policy.", "Set a Permissions-Policy appropriate to the site's required browser features."),
    ]
    for header, severity, title, detail, recommendation in checks:
        if header not in normalized_headers:
            findings.append(Finding(header, severity, title, detail, recommendation))

    if "x-frame-options" not in normalized_headers and "frame-ancestors" not in normalized_headers.get("content-security-policy", "").lower():
        findings.append(Finding(
            "clickjacking-protection", "medium", "No clear anti-framing policy detected",
            "Neither X-Frame-Options nor CSP frame-ancestors was detected.",
            "Set Content-Security-Policy frame-ancestors; use X-Frame-Options as a legacy fallback.",
        ))

    server = normalized_headers.get("server")
    if server and any(char.isdigit() for char in server):
        findings.append(Finding(
            "server-version-disclosure", "info", "Server header may disclose implementation details",
            "The Server response header appears to include version information.",
            "Consider minimizing server banners where supported.",
        ))

    severity_weight = {"high": 3, "medium": 2, "low": 1, "info": 0}
    risk_points = sum(severity_weight[item.severity] for item in findings)
    return {
        "target": f"https://{normalized}/",
        "http_status": status,
        "checks_performed": "HTTPS response-header review only",
        "findings_count": len(findings),
        "risk_points": risk_points,
        "findings": [asdict(item) for item in findings],
        "limitations": [
            "This is a passive, non-invasive header review, not a penetration test.",
            "A missing header is a hardening opportunity, not proof of an exploitable vulnerability.",
            "Only the configured allowlisted hostname is eligible; redirects are not followed.",
        ],
    }
