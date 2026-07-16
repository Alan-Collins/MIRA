"""Absolute-URL construction for the LTI subsystem.

SECURITY (review V7): the LTI endpoints (``/lti/login`` / ``/lti/launch``) are
unauthenticated, so any URL derived from the request's ``Host`` / ``X-Forwarded-Host``
header is attacker-influenced (Host-header poisoning). Every absolute URL the LTI
subsystem emits — the login/launch/jwks URLs, the OIDC ``redirect_uri``, and the
post-launch redirect — MUST therefore be built from the operator-configured
``MIRA_PUBLIC_BASE_URL`` and never from the request. This module is the single choke
point that enforces that; Session 03 builds its redirect targets through it.

The functions here deliberately do **not** accept a request object.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..config import Settings


class LtiConfigError(RuntimeError):
    """Raised when an absolute URL is needed but MIRA_PUBLIC_BASE_URL is unset."""


def build_absolute_url(public_base_url: str, path: str) -> str:
    """Join ``public_base_url`` and ``path`` into one absolute URL.

    Trailing/leading slashes are normalized so callers can pass either form.
    """
    base = public_base_url.rstrip("/")
    suffix = path if path.startswith("/") else "/" + path
    return base + suffix


def lti_absolute_url(settings: "Settings", path: str) -> str:
    """Build an absolute LTI URL from config, raising if the base URL is unset.

    Never reads the incoming request, by design — see the module docstring (V7).
    """
    if not settings.public_base_url:
        raise LtiConfigError(
            "MIRA_PUBLIC_BASE_URL must be set to build absolute LTI URLs "
            "(login/launch/jwks/redirect). Refusing to derive it from the request."
        )
    return build_absolute_url(settings.public_base_url, path)
