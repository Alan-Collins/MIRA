"""Tool keypair loading and public-JWK derivation for LTI 1.3.

MIRA (the *Tool*) signs later service-call / Deep-Link JWTs with its own RSA private
key and must publish the matching public key at ``/lti/jwks`` so Canvas can verify
them. This module loads the private key (from an inline PEM env var or a file path)
and derives the public JWK — annotated with the configured ``kid`` plus
``use: "sig"`` / ``alg: "RS256"`` as required by the spec.

The feature is dormant unless a key is configured; ``load_tool_private_key_pem``
returns ``None`` and callers must treat LTI as off, never raising at import/startup.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from jwcrypto.jwk import JWK  # type: ignore[import-untyped]

if TYPE_CHECKING:
    from ..config import Settings


class LtiKeyError(RuntimeError):
    """Raised when a configured LTI key is present but unusable (bad PEM, missing file)."""


def load_tool_private_key_pem(settings: "Settings") -> str | None:
    """Return the tool's RSA private key PEM, or ``None`` when LTI is not configured.

    Prefers the inline ``MIRA_LTI_PRIVATE_KEY`` PEM; otherwise reads
    ``MIRA_LTI_PRIVATE_KEY_PATH``. A configured-but-broken key raises ``LtiKeyError``
    so misconfiguration is loud, while the fully-unconfigured case stays silent.
    """
    if settings.lti_private_key:
        return settings.lti_private_key
    if settings.lti_private_key_path is not None:
        path = settings.lti_private_key_path
        try:
            return path.read_text(encoding="utf-8")
        except OSError as exc:  # missing / unreadable file
            raise LtiKeyError(
                f"MIRA_LTI_PRIVATE_KEY_PATH is set to {path!r} but could not be read: {exc}"
            ) from exc
    return None


def derive_public_jwk(private_key_pem: str, kid: str) -> dict[str, Any]:
    """Derive the public JWK for ``/lti/jwks`` from the tool's private key PEM.

    Annotates the JWK with the operator-chosen ``kid`` (stable across restarts, so
    Canvas key selection is deterministic) and the spec-required ``use``/``alg``.
    """
    try:
        key = JWK.from_pem(private_key_pem.encode("utf-8"))
    except Exception as exc:  # jwcrypto raises assorted types on bad PEM
        raise LtiKeyError(f"LTI private key is not a valid PEM keypair: {exc}") from exc
    public_jwk: dict[str, Any] = json.loads(key.export_public())
    public_jwk["kid"] = kid
    public_jwk["use"] = "sig"
    public_jwk["alg"] = "RS256"
    return public_jwk


def load_public_jwk(settings: "Settings") -> dict[str, Any] | None:
    """Convenience: load the configured key and return its public JWK, or ``None``.

    Returns ``None`` when LTI is unconfigured; raises ``LtiKeyError`` when a key is
    configured but invalid.
    """
    pem = load_tool_private_key_pem(settings)
    if pem is None:
        return None
    return derive_public_jwk(pem, settings.lti_kid)
