"""LTI 1.3 ``id_token`` verification primitive (Session 01).

Given a raw launch ``id_token`` and the platform registration it claims to come from,
this fetches (and caches) the platform's JWKS, verifies the RS256 signature by ``kid``,
and validates ``iss`` / ``aud`` / ``exp`` / ``iat`` / ``nonce`` / ``deployment_id``,
returning the parsed claims or raising ``LtiVerificationError``. It does **not** touch
users — Session 03's ``/lti/launch`` calls this, then maps claims to a MIRA session.

Security hardening (review V5/V11):

* **Algorithm pinned to ``["RS256"]``.** A token with ``alg: none`` or ``alg: HS256``
  (the classic key-confusion attack — HMAC "signed" with our RSA *public* key as the
  secret) is rejected by PyJWT regardless of the header, because only RS256 with an
  RSA key object is ever permitted.
* **``aud`` may be a JSON array.** If so, our ``client_id`` must be present *and*
  ``azp`` must equal our ``client_id``; otherwise the launch is rejected.
* **JWKS fetching is bounded.** The key set is cached with a multi-hour TTL; an unknown
  ``kid`` triggers at most one throttled refresh; fetches use short connect/read
  timeouts and cap the response size. A down or hanging Canvas JWKS endpoint fails the
  launch fast with a typed error and never lets a forged launch drive unbounded
  outbound fetches.
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable
from urllib.error import URLError

import jwt as pyjwt

if TYPE_CHECKING:
    from ..storage.lti_registration_repository import LtiRegistration

# LTI claim URIs (IMS Global spec).
DEPLOYMENT_ID_CLAIM = "https://purl.imsglobal.org/spec/lti/claim/deployment_id"

# JWKS fetch bounds (review V11).
_JWKS_CACHE_TTL_SECONDS = 6 * 60 * 60  # 6 hours — keys rotate rarely
_JWKS_CONNECT_READ_TIMEOUT = 5.0  # seconds; a hanging Canvas must fail the launch fast
_JWKS_MAX_BYTES = 256 * 1024  # cap response size; real key sets are a few KB
# Minimum gap between forced refreshes per URL, so a flood of forged unknown-`kid`
# launches cannot drive unbounded outbound fetches.
_JWKS_MIN_REFRESH_INTERVAL_SECONDS = 60.0


class LtiVerificationError(Exception):
    """Raised for any failure to verify or validate an LTI launch ``id_token``."""


@dataclass
class _CachedKeySet:
    keys_by_kid: dict[str, dict[str, Any]]
    fetched_at: float  # monotonic clock
    last_refresh_attempt: float  # monotonic clock; throttles forced refreshes


def _fetch_jwks_bytes(url: str, timeout: float, max_bytes: int) -> bytes:
    """Fetch a JWKS document over http(s) with a timeout and hard size cap.

    Kept as a module-level function (not a method) so tests can monkeypatch the
    network boundary directly. Reads one byte past the cap to detect oversize
    responses without buffering the whole body.
    """
    scheme = urllib.parse.urlparse(url).scheme.lower()
    if scheme not in ("http", "https"):
        raise LtiVerificationError(f"Refusing to fetch JWKS from non-http(s) URL: {url!r}")
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (scheme checked)
            raw = resp.read(max_bytes + 1)
    except (URLError, OSError, ValueError) as exc:
        raise LtiVerificationError(f"JWKS fetch failed for {url!r}: {exc}") from exc
    if len(raw) > max_bytes:
        raise LtiVerificationError(f"JWKS response from {url!r} exceeds {max_bytes} bytes")
    return raw


class PlatformKeyCache:
    """TTL cache of platform JWKS documents, keyed by ``key_set_url``.

    One instance is shared across launches (wired onto ``app.state``). ``clock`` and
    ``fetch`` are injectable for deterministic tests.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = _JWKS_CACHE_TTL_SECONDS,
        min_refresh_interval: float = _JWKS_MIN_REFRESH_INTERVAL_SECONDS,
        timeout: float = _JWKS_CONNECT_READ_TIMEOUT,
        max_bytes: int = _JWKS_MAX_BYTES,
        clock: Callable[[], float] = time.monotonic,
        fetch: Callable[[str, float, int], bytes] = _fetch_jwks_bytes,
    ) -> None:
        self._ttl = ttl_seconds
        self._min_refresh = min_refresh_interval
        self._timeout = timeout
        self._max_bytes = max_bytes
        self._clock = clock
        self._fetch = fetch
        self._cache: dict[str, _CachedKeySet] = {}

    def _load(self, url: str) -> _CachedKeySet:
        try:
            raw = self._fetch(url, self._timeout, self._max_bytes)
        except LtiVerificationError:
            raise
        except Exception as exc:  # noqa: BLE001 — any fetch failure/timeout is a typed error
            raise LtiVerificationError(f"JWKS fetch failed for {url!r}: {exc}") from exc
        try:
            doc = json.loads(raw.decode("utf-8"))
            keys = doc["keys"]
        except (ValueError, KeyError, TypeError) as exc:
            raise LtiVerificationError(f"Malformed JWKS from {url!r}: {exc}") from exc
        by_kid = {k["kid"]: k for k in keys if isinstance(k, dict) and k.get("kid")}
        if not by_kid:
            raise LtiVerificationError(f"JWKS from {url!r} contained no usable keys")
        now = self._clock()
        return _CachedKeySet(keys_by_kid=by_kid, fetched_at=now, last_refresh_attempt=now)

    def get_key(self, url: str, kid: str) -> dict[str, Any]:
        """Return the JWK for ``kid`` from ``url``, fetching/refreshing as needed.

        Serves from cache while fresh. On an unknown ``kid`` (rotation) it forces at
        most one refresh, throttled per ``min_refresh_interval`` so forged launches
        with random ``kid``s cannot trigger unbounded fetches.
        """
        cached = self._cache.get(url)
        now = self._clock()
        loaded_fresh = False
        if cached is None or now - cached.fetched_at > self._ttl:
            cached = self._load(url)
            self._cache[url] = cached
            loaded_fresh = True

        key = cached.keys_by_kid.get(kid)
        if key is not None:
            return key

        # A just-loaded full key set that lacks the kid won't gain it by refetching;
        # only a stale-but-live cache (platform rotated keys mid-TTL) benefits from a
        # refresh. Throttle it so forged unknown-`kid` floods can't drive fetches.
        if not loaded_fresh and now - cached.last_refresh_attempt >= self._min_refresh:
            cached.last_refresh_attempt = now  # throttle even if the refresh fails
            refreshed = self._load(url)
            self._cache[url] = refreshed
            key = refreshed.keys_by_kid.get(kid)
            if key is not None:
                return key

        raise LtiVerificationError(f"No JWKS key matching kid {kid!r} at {url!r}")


# A default shared cache for callers that don't inject one.
_default_key_cache = PlatformKeyCache()


def verify_launch_token(
    id_token: str,
    registration: "LtiRegistration",
    *,
    expected_nonce: str,
    key_cache: PlatformKeyCache | None = None,
    leeway_seconds: float = 60.0,
) -> dict[str, Any]:
    """Verify an LTI launch ``id_token`` against ``registration``; return its claims.

    Validates signature (RS256, by ``kid``), ``iss`` = registration issuer, ``aud`` =
    our ``client_id`` (array form requires matching ``azp``), ``exp``/``iat`` (with a
    small clock-skew ``leeway``), ``deployment_id``, and that ``nonce`` equals the
    ``expected_nonce`` minted at login-init. Raises ``LtiVerificationError`` on any
    failure.
    """
    cache = key_cache if key_cache is not None else _default_key_cache

    # Read the header WITHOUT trusting it, only to select the verification key by kid.
    try:
        header = pyjwt.get_unverified_header(id_token)
    except pyjwt.PyJWTError as exc:
        raise LtiVerificationError(f"Malformed id_token header: {exc}") from exc
    kid = header.get("kid")
    if not kid:
        raise LtiVerificationError("id_token header is missing 'kid'")

    jwk = cache.get_key(registration.key_set_url, kid)
    try:
        signing_key = pyjwt.PyJWK.from_dict(jwk).key
    except pyjwt.PyJWTError as exc:
        raise LtiVerificationError(f"Unusable platform JWK: {exc}") from exc

    try:
        claims: dict[str, Any] = pyjwt.decode(
            id_token,
            signing_key,
            algorithms=["RS256"],  # pin: rejects alg:none / HS256 key-confusion
            audience=registration.client_id,
            issuer=registration.issuer,
            leeway=leeway_seconds,
            options={
                "require": ["exp", "iat", "iss", "aud"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_iat": True,
                "verify_aud": True,
                "verify_iss": True,
            },
        )
    except pyjwt.PyJWTError as exc:
        raise LtiVerificationError(f"id_token rejected: {exc}") from exc

    # aud-as-array: PyJWT accepts if our client_id is among the list; additionally
    # require azp == our client_id (spec §5.1.3) so a token minted for a different
    # party but merely listing us cannot be replayed against MIRA.
    raw_aud = claims.get("aud")
    if isinstance(raw_aud, list) and len(raw_aud) > 1:
        if claims.get("azp") != registration.client_id:
            raise LtiVerificationError(
                "id_token 'aud' is an array but 'azp' does not match our client_id"
            )

    deployment_id = claims.get(DEPLOYMENT_ID_CLAIM)
    if not deployment_id:
        raise LtiVerificationError("id_token is missing the deployment_id claim")
    if deployment_id != registration.deployment_id:
        raise LtiVerificationError(
            f"id_token deployment_id {deployment_id!r} is not registered"
        )

    nonce = claims.get("nonce")
    if not nonce:
        raise LtiVerificationError("id_token is missing 'nonce'")
    if nonce != expected_nonce:
        raise LtiVerificationError("id_token 'nonce' does not match the expected value")

    return claims
