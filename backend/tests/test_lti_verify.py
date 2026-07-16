"""verify_launch_token: happy path + the adversarial rejection matrix (review V5/V11).

A throwaway RSA "platform" key is generated in-process; its public JWK is served as the
registration's key set via an injected fetch (no network). Synthetic id_tokens are then
signed and mutated to assert every rejection path.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwcrypto.jwk import JWK

from mira.lti.verify import (
    DEPLOYMENT_ID_CLAIM,
    LtiVerificationError,
    PlatformKeyCache,
    verify_launch_token,
)
from mira.storage.lti_registration_repository import LtiRegistration

ISSUER = "https://canvas.instructure.com"
CLIENT_ID = "10000000000001"
DEPLOYMENT_ID = "1:abc123"
KEY_SET_URL = "https://canvas.instructure.com/api/lti/security/jwks"
PLATFORM_KID = "platform-1"
NONCE = "nonce-value-xyz"


def _registration() -> LtiRegistration:
    return LtiRegistration(
        id=1,
        issuer=ISSUER,
        client_id=CLIENT_ID,
        deployment_id=DEPLOYMENT_ID,
        auth_login_url="https://canvas/auth",
        token_url="https://canvas/token",
        key_set_url=KEY_SET_URL,
        audience=None,
        context_id=None,
        created_at="2026-07-16T00:00:00+00:00",
    )


class _Platform:
    """A throwaway platform keypair + helpers to sign / forge id_tokens."""

    def __init__(self) -> None:
        priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.private_pem = priv.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        ).decode()
        jwk = JWK.from_pem(self.private_pem.encode())
        self.public_jwk = json.loads(jwk.export_public())
        self.public_jwk.update(kid=PLATFORM_KID, use="sig", alg="RS256")
        self.public_pem = jwk.export_to_pem()  # bytes

    def jwks_bytes(self) -> bytes:
        return json.dumps({"keys": [self.public_jwk]}).encode()

    def base_claims(self, **overrides) -> dict:
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": CLIENT_ID,
            "exp": now + 300,
            "iat": now,
            "nonce": NONCE,
            DEPLOYMENT_ID_CLAIM: DEPLOYMENT_ID,
        }
        claims.update(overrides)
        return claims

    def sign(self, claims: dict, *, kid: str = PLATFORM_KID) -> str:
        return pyjwt.encode(
            claims, self.private_pem, algorithm="RS256", headers={"kid": kid}
        )


def _b64(data: bytes) -> bytes:
    return base64.urlsafe_b64encode(data).rstrip(b"=")


def _craft(header: dict, payload: dict, secret: bytes) -> str:
    """Hand-roll an HS256 JWT (used for the key-confusion attack)."""
    h = _b64(json.dumps(header).encode())
    p = _b64(json.dumps(payload).encode())
    signing_input = h + b"." + p
    sig = hmac.new(secret, signing_input, hashlib.sha256).digest()
    return (signing_input + b"." + _b64(sig)).decode()


def _cache_for(platform: _Platform, *, fetch=None) -> PlatformKeyCache:
    def _fetch(url: str, timeout: float, max_bytes: int) -> bytes:
        return platform.jwks_bytes()

    return PlatformKeyCache(fetch=fetch or _fetch)


@pytest.fixture
def platform() -> _Platform:
    return _Platform()


def test_valid_token_returns_claims(platform: _Platform):
    token = platform.sign(platform.base_claims())
    claims = verify_launch_token(
        token, _registration(), expected_nonce=NONCE, key_cache=_cache_for(platform)
    )
    assert claims["iss"] == ISSUER
    assert claims[DEPLOYMENT_ID_CLAIM] == DEPLOYMENT_ID


def test_wrong_aud_rejected(platform: _Platform):
    token = platform.sign(platform.base_claims(aud="someone-else"))
    with pytest.raises(LtiVerificationError):
        verify_launch_token(
            token, _registration(), expected_nonce=NONCE, key_cache=_cache_for(platform)
        )


def test_expired_token_rejected(platform: _Platform):
    now = int(time.time())
    token = platform.sign(platform.base_claims(exp=now - 3600, iat=now - 7200))
    with pytest.raises(LtiVerificationError):
        verify_launch_token(
            token, _registration(), expected_nonce=NONCE, key_cache=_cache_for(platform)
        )


def test_bad_signature_rejected(platform: _Platform):
    token = platform.sign(platform.base_claims())
    tampered = token[:-6] + ("AAAAAA" if not token.endswith("AAAAAA") else "BBBBBB")
    with pytest.raises(LtiVerificationError):
        verify_launch_token(
            tampered, _registration(), expected_nonce=NONCE, key_cache=_cache_for(platform)
        )


def test_unknown_deployment_id_rejected(platform: _Platform):
    token = platform.sign(platform.base_claims(**{DEPLOYMENT_ID_CLAIM: "9:other"}))
    with pytest.raises(LtiVerificationError, match="deployment_id"):
        verify_launch_token(
            token, _registration(), expected_nonce=NONCE, key_cache=_cache_for(platform)
        )


def test_absent_deployment_id_rejected(platform: _Platform):
    claims = platform.base_claims()
    del claims[DEPLOYMENT_ID_CLAIM]
    token = platform.sign(claims)
    with pytest.raises(LtiVerificationError, match="deployment_id"):
        verify_launch_token(
            token, _registration(), expected_nonce=NONCE, key_cache=_cache_for(platform)
        )


def test_wrong_nonce_rejected(platform: _Platform):
    token = platform.sign(platform.base_claims(nonce="attacker-nonce"))
    with pytest.raises(LtiVerificationError, match="nonce"):
        verify_launch_token(
            token, _registration(), expected_nonce=NONCE, key_cache=_cache_for(platform)
        )


def test_absent_nonce_rejected(platform: _Platform):
    claims = platform.base_claims()
    del claims["nonce"]
    token = platform.sign(claims)
    with pytest.raises(LtiVerificationError, match="nonce"):
        verify_launch_token(
            token, _registration(), expected_nonce=NONCE, key_cache=_cache_for(platform)
        )


def test_alg_none_rejected(platform: _Platform):
    header = {"alg": "none", "kid": PLATFORM_KID}
    payload = platform.base_claims()
    token = (
        _b64(json.dumps(header).encode()) + b"." + _b64(json.dumps(payload).encode()) + b"."
    ).decode()
    with pytest.raises(LtiVerificationError):
        verify_launch_token(
            token, _registration(), expected_nonce=NONCE, key_cache=_cache_for(platform)
        )


def test_alg_hs256_key_confusion_rejected(platform: _Platform):
    # Classic attack: HMAC-sign with the platform's PUBLIC key as the shared secret.
    forged = _craft(
        {"alg": "HS256", "kid": PLATFORM_KID, "typ": "JWT"},
        platform.base_claims(),
        platform.public_pem,
    )
    with pytest.raises(LtiVerificationError):
        verify_launch_token(
            forged, _registration(), expected_nonce=NONCE, key_cache=_cache_for(platform)
        )


def test_aud_array_without_matching_azp_rejected(platform: _Platform):
    token = platform.sign(
        platform.base_claims(aud=[CLIENT_ID, "other-party"], azp="other-party")
    )
    with pytest.raises(LtiVerificationError, match="azp"):
        verify_launch_token(
            token, _registration(), expected_nonce=NONCE, key_cache=_cache_for(platform)
        )


def test_aud_array_with_matching_azp_accepted(platform: _Platform):
    token = platform.sign(
        platform.base_claims(aud=[CLIENT_ID, "other-party"], azp=CLIENT_ID)
    )
    claims = verify_launch_token(
        token, _registration(), expected_nonce=NONCE, key_cache=_cache_for(platform)
    )
    assert claims["azp"] == CLIENT_ID


def test_jwks_fetch_failure_raises_typed_error_no_hang(platform: _Platform):
    def _boom(url: str, timeout: float, max_bytes: int) -> bytes:
        raise OSError("connection refused")

    cache = PlatformKeyCache(fetch=_boom)
    token = platform.sign(platform.base_claims())
    with pytest.raises(LtiVerificationError):
        verify_launch_token(
            token, _registration(), expected_nonce=NONCE, key_cache=cache
        )


class _FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_unknown_kid_triggers_one_throttled_refresh(platform: _Platform):
    calls = {"n": 0}

    def _counting_fetch(url: str, timeout: float, max_bytes: int) -> bytes:
        calls["n"] += 1
        return platform.jwks_bytes()

    clock = _FakeClock()
    cache = PlatformKeyCache(
        fetch=_counting_fetch, min_refresh_interval=60.0, clock=clock
    )
    # Initial full load with the real kid.
    assert cache.get_key(KEY_SET_URL, PLATFORM_KID) is not None
    assert calls["n"] == 1
    # Later, a launch arrives with a kid not in the cached set (rotation): one refresh.
    clock.advance(120.0)
    with pytest.raises(LtiVerificationError, match="kid"):
        cache.get_key(KEY_SET_URL, "rotated-away")
    assert calls["n"] == 2
    # A second unknown-kid launch within the throttle window must NOT re-fetch.
    with pytest.raises(LtiVerificationError, match="kid"):
        cache.get_key(KEY_SET_URL, "rotated-away-2")
    assert calls["n"] == 2


def test_cold_cache_missing_kid_does_not_double_fetch(platform: _Platform):
    """A just-loaded full key set that lacks the kid must fail without refetching."""
    calls = {"n": 0}

    def _counting_fetch(url: str, timeout: float, max_bytes: int) -> bytes:
        calls["n"] += 1
        return platform.jwks_bytes()

    cache = PlatformKeyCache(fetch=_counting_fetch)
    with pytest.raises(LtiVerificationError, match="kid"):
        cache.get_key(KEY_SET_URL, "never-existed")
    assert calls["n"] == 1


def test_oversize_jwks_response_rejected(platform: _Platform):
    def _huge(url: str, timeout: float, max_bytes: int) -> bytes:
        # The real fetch enforces the cap; simulate a helper that already refused.
        raise LtiVerificationError("JWKS response exceeds cap")

    cache = PlatformKeyCache(fetch=_huge)
    token = platform.sign(platform.base_claims())
    with pytest.raises(LtiVerificationError):
        verify_launch_token(token, _registration(), expected_nonce=NONCE, key_cache=cache)
