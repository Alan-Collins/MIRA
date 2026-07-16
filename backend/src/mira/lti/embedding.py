"""Frame-embedding (clickjacking) headers so Canvas may iframe MIRA (Session 04).

MIRA historically sent **no** anti-framing header, so *any* site could frame it and
there was no default-deny to preserve. This module introduces one: every SPA/LTI/API
response carries ``Content-Security-Policy: frame-ancestors 'self' …`` plus
``X-Frame-Options: SAMEORIGIN``.

* Unconfigured (no LTI registration): ``frame-ancestors 'self'`` — deny-by-default,
  strictly safer than today.
* Configured: ``'self'`` **plus** each Canvas origin derived from the registration(s)
  (issuer + auth-login host) and the optional ``MIRA_LTI_FRAME_ANCESTORS`` config —
  never a wildcard.

``X-Frame-Options: SAMEORIGIN`` rides along for legacy proxy/browser chains; modern
browsers let the CSP ``frame-ancestors`` directive win when both are present, so Canvas
embedding still works. ``SAMEORIGIN`` is used (never ``DENY``) so a reverse proxy that
mirrors it does not itself block the same-origin SPA.
"""

from __future__ import annotations

from typing import Iterable
from urllib.parse import urlsplit

# The XFO value sent alongside the CSP directive. SAMEORIGIN, never DENY.
X_FRAME_OPTIONS_VALUE = "SAMEORIGIN"


def origin_of(url: str | None) -> str | None:
    """Reduce a URL (or bare host) to its ``scheme://host[:port]`` origin.

    CSP ``frame-ancestors`` sources are origins, not full URLs, so any path/query is
    dropped. A bare host with no scheme (e.g. ``school.instructure.com``) is assumed
    ``https`` — LTI 1.3 mandates TLS. Returns ``None`` for blanks or non-http(s) schemes.
    """
    if not url or not url.strip():
        return None
    candidate = url.strip()
    if "://" not in candidate:
        candidate = "https://" + candidate
    parts = urlsplit(candidate)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    origin = f"{parts.scheme}://{parts.hostname}"
    if parts.port:
        origin = f"{origin}:{parts.port}"
    return origin


def compute_frame_ancestors(
    registrations: Iterable[object], extra: Iterable[str] = ()
) -> list[str]:
    """Ordered, de-duplicated Canvas origins allowed to frame MIRA.

    Draws from each registration's ``issuer`` and ``auth_login_url`` host, then any
    operator-supplied ``extra`` hosts (``MIRA_LTI_FRAME_ANCESTORS``) — the escape hatch
    for institutions whose course pages render on a host that differs from the LTI
    ``issuer`` (e.g. ``school.instructure.com`` vs the ``canvas.instructure.com``
    platform id). Never includes ``'self'`` (the header helper always prepends it) and
    never a wildcard.
    """
    origins: list[str] = []
    seen: set[str] = set()

    def _add(url: str | None) -> None:
        origin = origin_of(url)
        if origin is not None and origin not in seen:
            seen.add(origin)
            origins.append(origin)

    for reg in registrations:
        _add(getattr(reg, "issuer", None))
        _add(getattr(reg, "auth_login_url", None))
    for host in extra:
        _add(host)
    return origins


def frame_ancestors_header_value(origins: Iterable[str]) -> str:
    """Build the ``Content-Security-Policy`` value: ``'self'`` first, then the origins."""
    return " ".join(["frame-ancestors", "'self'", *origins])
