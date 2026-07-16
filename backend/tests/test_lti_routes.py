"""LTI keys, /lti/jwks endpoint, and config-derived URL construction (review V7)."""

from __future__ import annotations

import os
from pathlib import Path

import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from mira.lti.keys import LtiKeyError, derive_public_jwk, load_public_jwk
from mira.lti.urls import LtiConfigError, build_absolute_url, lti_absolute_url

TEST_ADMIN_PASSWORD = "StrongAdminPass1"


def _make_private_pem() -> str:
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    ).decode()


# ---------------------------------------------------------------------------
# keys.py (unit, no app)
# ---------------------------------------------------------------------------

def test_derive_public_jwk_shape():
    jwk = derive_public_jwk(_make_private_pem(), "mira-lti-1")
    assert jwk["kty"] == "RSA"
    assert jwk["use"] == "sig"
    assert jwk["alg"] == "RS256"
    assert jwk["kid"] == "mira-lti-1"
    # Public JWK must not leak private components.
    assert "d" not in jwk and "p" not in jwk


def test_published_jwk_verifies_token_signed_by_private_key():
    pem = _make_private_pem()
    jwk = derive_public_jwk(pem, "mira-lti-1")
    token = pyjwt.encode({"hello": "world"}, pem, algorithm="RS256")
    verifying_key = pyjwt.PyJWK.from_dict(jwk).key
    claims = pyjwt.decode(token, verifying_key, algorithms=["RS256"])
    assert claims["hello"] == "world"


def test_derive_public_jwk_rejects_bad_pem():
    with pytest.raises(LtiKeyError):
        derive_public_jwk("not a pem", "kid")


class _FakeSettings:
    def __init__(self, *, key=None, key_path=None, kid="mira-lti-1", base=None):
        self.lti_private_key = key
        self.lti_private_key_path = key_path
        self.lti_kid = kid
        self.public_base_url = base


def test_load_public_jwk_none_when_unconfigured():
    assert load_public_jwk(_FakeSettings()) is None


def test_load_public_jwk_from_file_path(tmp_path: Path):
    pem = _make_private_pem()
    path = tmp_path / "lti_key.pem"
    path.write_text(pem)
    jwk = load_public_jwk(_FakeSettings(key_path=path, kid="from-file"))
    assert jwk is not None
    assert jwk["kid"] == "from-file"


# ---------------------------------------------------------------------------
# urls.py — V7: always config-derived, never request-derived
# ---------------------------------------------------------------------------

def test_build_absolute_url_normalizes_slashes():
    assert build_absolute_url("https://m.edu/", "lti/login") == "https://m.edu/lti/login"
    assert build_absolute_url("https://m.edu", "/lti/login") == "https://m.edu/lti/login"


def test_lti_absolute_url_uses_config_not_request():
    settings = _FakeSettings(base="https://mira.example.edu")
    # Even though an attacker might send Host: evil.com, the URL is built from config.
    url = lti_absolute_url(settings, "/lti/launch")
    assert url == "https://mira.example.edu/lti/launch"
    assert "evil" not in url


def test_lti_absolute_url_raises_when_base_unset():
    with pytest.raises(LtiConfigError):
        lti_absolute_url(_FakeSettings(base=None), "/lti/launch")


# ---------------------------------------------------------------------------
# /lti/jwks endpoint
# ---------------------------------------------------------------------------

def test_jwks_dormant_returns_404(client: TestClient):
    """The shared app has no LTI key configured, so the feature is dormant."""
    resp = client.get("/lti/jwks")
    assert resp.status_code == 404


@pytest.fixture(scope="module")
def lti_client(tmp_path_factory):
    """A TestClient whose app has LTI configured with a real tool key."""
    from mira.config import get_settings
    from mira.server import create_app

    tmp = tmp_path_factory.mktemp("mira_lti_routes")
    pem_path = tmp / "lti_key.pem"
    pem_path.write_text(_make_private_pem())

    prev = {k: os.environ.get(k) for k in (
        "ANTHROPIC_API_KEY", "MIRA_JWT_SECRET", "MIRA_ADMIN_PASSWORD", "MIRA_DB_PATH",
        "MIRA_DATA_FILES_DIR", "MIRA_LTI_PRIVATE_KEY_PATH", "MIRA_LTI_KID",
        "MIRA_PUBLIC_BASE_URL", "MIRA_TEST_FAST_BCRYPT",
    )}
    os.environ.update({
        "ANTHROPIC_API_KEY": "test-key",
        "MIRA_JWT_SECRET": "test-secret-for-testing-purposes-only",
        "MIRA_ADMIN_PASSWORD": TEST_ADMIN_PASSWORD,
        "MIRA_DB_PATH": str(tmp / "test.sqlite"),
        "MIRA_DATA_FILES_DIR": str(tmp / "exercise_data_files"),
        "MIRA_LTI_PRIVATE_KEY_PATH": str(pem_path),
        "MIRA_LTI_KID": "mira-lti-test",
        "MIRA_PUBLIC_BASE_URL": "https://mira.example.edu",
        "MIRA_TEST_FAST_BCRYPT": "1",
    })
    get_settings.cache_clear()
    app = create_app()
    try:
        with TestClient(app, raise_server_exceptions=True) as c:
            yield c
    finally:
        get_settings.cache_clear()
        for k, v in prev.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_jwks_returns_configured_key(lti_client: TestClient):
    resp = lti_client.get("/lti/jwks")
    assert resp.status_code == 200
    body = resp.json()
    assert "keys" in body and len(body["keys"]) == 1
    jwk = body["keys"][0]
    assert jwk["kid"] == "mira-lti-test"
    assert jwk["kty"] == "RSA"
    assert jwk["use"] == "sig"
    assert jwk["alg"] == "RS256"
    assert "d" not in jwk  # no private material leaked


def test_jwks_forged_host_header_does_not_affect_response(lti_client: TestClient):
    """V7: response is config-derived; a spoofed Host cannot influence it."""
    resp = lti_client.get("/lti/jwks", headers={"Host": "evil.attacker.example"})
    assert resp.status_code == 200
    assert resp.json()["keys"][0]["kid"] == "mira-lti-test"
