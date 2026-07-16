"""End-to-end LTI SSO launch flow: /lti/login, /lti/launch, /lti/exchange (Session 03).

A throwaway RSA "platform" key signs synthetic id_tokens; its JWKS is served to the
verifier via an injected key cache (no network). The full browser round trip is driven
through a TestClient with redirect following disabled so each 302 can be inspected.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
import urllib.parse

import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwcrypto.jwk import JWK

from mira.lti.routes import (
    CONTEXT_CLAIM,
    MESSAGE_TYPE_CLAIM,
    RESOURCE_LINK_MESSAGE_TYPE,
    _state_cookie_value,
)
from mira.lti.verify import DEPLOYMENT_ID_CLAIM, PlatformKeyCache

TEST_ADMIN_PASSWORD = "StrongAdminPass1"

ISSUER = "https://canvas.instructure.com"
CLIENT_ID = "10000000000001"
DEPLOYMENT_ID = "1:abc123"
AUTH_LOGIN_URL = "https://canvas.instructure.com/api/lti/authorize_redirect"
KEY_SET_URL = "https://canvas.instructure.com/api/lti/security/jwks"
DEFAULT_CONTEXT_ID = "course-101"
PLATFORM_KID = "platform-1"


def _make_private_pem() -> str:
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    ).decode()


class _Platform:
    """A throwaway platform keypair + helpers to sign launch id_tokens."""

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

    def jwks_bytes(self) -> bytes:
        return json.dumps({"keys": [self.public_jwk]}).encode()

    def id_token(
        self,
        *,
        nonce: str,
        sub: str = "user-abc",
        name: str | None = "Ada Lovelace",
        context_id: str | None = DEFAULT_CONTEXT_ID,
        message_type: str = RESOURCE_LINK_MESSAGE_TYPE,
        roles: list[str] | None = None,
        aud: str = CLIENT_ID,
        kid: str = PLATFORM_KID,
        deployment_id: str = DEPLOYMENT_ID,
    ) -> str:
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": aud,
            "exp": now + 300,
            "iat": now,
            "nonce": nonce,
            "sub": sub,
            DEPLOYMENT_ID_CLAIM: deployment_id,
            MESSAGE_TYPE_CLAIM: message_type,
        }
        if name is not None:
            claims["name"] = name
        if context_id is not None:
            claims[CONTEXT_CLAIM] = {"id": context_id, "label": "CS101"}
        if roles is not None:
            claims["https://purl.imsglobal.org/spec/lti/claim/roles"] = roles
        return pyjwt.encode(
            claims, self.private_pem, algorithm="RS256", headers={"kid": kid}
        )


@pytest.fixture(scope="module")
def platform() -> _Platform:
    return _Platform()


@pytest.fixture(scope="module")
def lti_app(tmp_path_factory, platform: _Platform):
    """A TestClient whose app has LTI fully configured with a seeded registration."""
    from mira.config import get_settings
    from mira.server import create_app

    tmp = tmp_path_factory.mktemp("mira_lti_flow")
    pem_path = tmp / "lti_key.pem"
    pem_path.write_text(_make_private_pem())
    db_path = tmp / "test.sqlite"

    registration = {
        "issuer": ISSUER,
        "client_id": CLIENT_ID,
        "deployment_id": DEPLOYMENT_ID,
        "auth_login_url": AUTH_LOGIN_URL,
        "token_url": "https://canvas.instructure.com/login/oauth2/token",
        "key_set_url": KEY_SET_URL,
    }

    keys = (
        "ANTHROPIC_API_KEY", "MIRA_JWT_SECRET", "MIRA_ADMIN_PASSWORD", "MIRA_DB_PATH",
        "MIRA_DATA_FILES_DIR", "MIRA_LTI_PRIVATE_KEY_PATH", "MIRA_LTI_KID",
        "MIRA_PUBLIC_BASE_URL", "MIRA_LTI_REGISTRATION_JSON", "MIRA_TEST_FAST_BCRYPT",
    )
    prev = {k: os.environ.get(k) for k in keys}
    os.environ.update({
        "ANTHROPIC_API_KEY": "test-key",
        "MIRA_JWT_SECRET": "test-secret-for-testing-purposes-only",
        "MIRA_ADMIN_PASSWORD": TEST_ADMIN_PASSWORD,
        "MIRA_DB_PATH": str(db_path),
        "MIRA_DATA_FILES_DIR": str(tmp / "exercise_data_files"),
        "MIRA_LTI_PRIVATE_KEY_PATH": str(pem_path),
        "MIRA_LTI_KID": "mira-lti-test",
        "MIRA_PUBLIC_BASE_URL": "https://mira.example.edu",
        "MIRA_LTI_REGISTRATION_JSON": json.dumps(registration),
        "MIRA_TEST_FAST_BCRYPT": "1",
    })
    get_settings.cache_clear()
    app = create_app()
    with TestClient(app, raise_server_exceptions=True) as c:
        # Serve the throwaway platform's JWKS to the verifier without hitting the net.
        app.state.lti_key_cache = PlatformKeyCache(
            fetch=lambda url, timeout, max_bytes: platform.jwks_bytes()
        )
        c._db_path = str(db_path)  # type: ignore[attr-defined]
        yield c
    get_settings.cache_clear()
    for k, v in prev.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


@pytest.fixture(autouse=True)
def _reset_lti_flow_state(lti_app: TestClient):
    """Isolate tests: unpin the registration's context_id and clear launch stores."""
    con = sqlite3.connect(lti_app._db_path)  # type: ignore[attr-defined]
    try:
        con.execute("UPDATE lti_registrations SET context_id = NULL")
        con.commit()
    finally:
        con.close()
    lti_app.app.state.lti_launch_store._entries.clear()
    lti_app.app.state.lti_launch_ticket_store._entries.clear()
    yield


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _login(client: TestClient, **params) -> tuple[str, str]:
    """Drive /lti/login and return (state, nonce) parsed from the 302 Location."""
    body = {"iss": ISSUER, "client_id": CLIENT_ID,
            "login_hint": "canvas-user-1", "lti_message_hint": "hint-xyz"}
    body.update(params)
    resp = client.post("/lti/login", data=body, follow_redirects=False)
    assert resp.status_code == 302, resp.text
    location = resp.headers["location"]
    query = urllib.parse.parse_qs(urllib.parse.urlparse(location).query)
    return query["state"][0], query["nonce"][0]


def _launch(client: TestClient, id_token: str, state: str, **kwargs):
    return client.post(
        "/lti/launch",
        data={"id_token": id_token, "state": state},
        follow_redirects=False,
        **kwargs,
    )


def _ticket_from_launch(resp) -> str:
    location = resp.headers["location"]
    # location = https://mira.example.edu/#/lti-launch?ticket=...
    _, _, after = location.partition("?ticket=")
    return urllib.parse.unquote(after)


# ---------------------------------------------------------------------------
# /lti/login
# ---------------------------------------------------------------------------

def test_login_redirects_with_oidc_params_and_persists_state(lti_app: TestClient):
    resp = lti_app.post(
        "/lti/login",
        data={"iss": ISSUER, "client_id": CLIENT_ID, "login_hint": "u1",
              "lti_message_hint": "h"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    location = resp.headers["location"]
    assert location.startswith(AUTH_LOGIN_URL)
    q = urllib.parse.parse_qs(urllib.parse.urlparse(location).query)
    assert q["scope"] == ["openid"]
    assert q["response_type"] == ["id_token"]
    assert q["response_mode"] == ["form_post"]
    assert q["prompt"] == ["none"]
    assert q["client_id"] == [CLIENT_ID]
    assert q["redirect_uri"] == ["https://mira.example.edu/lti/launch"]
    assert q["login_hint"] == ["u1"]
    assert q["lti_message_hint"] == ["h"]
    assert q["state"] and q["nonce"]
    # State was persisted server-side.
    state = q["state"][0]
    assert lti_app.app.state.lti_launch_store.consume(state) is not None


def test_login_unknown_issuer_400_and_nothing_stored(lti_app: TestClient):
    store = lti_app.app.state.lti_launch_store
    before = len(store)
    resp = lti_app.post(
        "/lti/login",
        data={"iss": "https://evil.example", "client_id": CLIENT_ID},
        follow_redirects=False,
    )
    assert resp.status_code == 400
    assert len(store) == before  # unauthenticated garbage never populated the store


def test_login_sets_state_binding_cookie(lti_app: TestClient):
    resp = lti_app.post(
        "/lti/login",
        data={"iss": ISSUER, "client_id": CLIENT_ID},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    set_cookie = resp.headers.get("set-cookie", "")
    lowered = set_cookie.lower()
    assert "lti_state=" in lowered
    assert "httponly" in lowered
    assert "samesite=none" in lowered
    assert "secure" in lowered


# ---------------------------------------------------------------------------
# /lti/launch (+ exchange)
# ---------------------------------------------------------------------------

def test_launch_provisions_user_and_lands_on_spa(lti_app: TestClient, platform: _Platform):
    state, nonce = _login(lti_app)
    token = platform.id_token(nonce=nonce, sub="learner-1")
    resp = _launch(lti_app, token, state)
    assert resp.status_code == 302
    location = resp.headers["location"]
    assert location.startswith("https://mira.example.edu/#/lti-launch?ticket=")
    # The JWT itself must not be in the URL.
    ticket = _ticket_from_launch(resp)
    assert "eyJ" not in location  # no JWT payload leaked

    # Exchange the ticket for the session.
    ex = lti_app.post("/lti/exchange", json={"ticket": ticket})
    assert ex.status_code == 200
    body = ex.json()
    assert body["role"] == "user"
    assert body["username"].startswith("lti:")
    assert body["token"]


def test_instructor_roles_still_provision_plain_user(lti_app: TestClient, platform: _Platform):
    state, nonce = _login(lti_app)
    token = platform.id_token(
        nonce=nonce,
        sub="instructor-1",
        roles=["http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor"],
    )
    resp = _launch(lti_app, token, state)
    ticket = _ticket_from_launch(resp)
    body = lti_app.post("/lti/exchange", json={"ticket": ticket}).json()
    assert body["role"] == "user"  # role claims grant nothing


def test_second_launch_same_sub_reuses_user(lti_app: TestClient, platform: _Platform):
    state1, nonce1 = _login(lti_app)
    r1 = _launch(lti_app, platform.id_token(nonce=nonce1, sub="repeat-1"), state1)
    u1 = lti_app.post("/lti/exchange", json={"ticket": _ticket_from_launch(r1)}).json()

    state2, nonce2 = _login(lti_app)
    r2 = _launch(lti_app, platform.id_token(nonce=nonce2, sub="repeat-1"), state2)
    u2 = lti_app.post("/lti/exchange", json={"ticket": _ticket_from_launch(r2)}).json()

    assert u1["username"] == u2["username"]


def test_bad_signature_rejected_401(lti_app: TestClient, platform: _Platform):
    state, nonce = _login(lti_app)
    token = platform.id_token(nonce=nonce)
    tampered = token[:-6] + ("AAAAAA" if not token.endswith("AAAAAA") else "BBBBBB")
    resp = _launch(lti_app, tampered, state)
    assert resp.status_code == 401


def test_replayed_state_rejected_401(lti_app: TestClient, platform: _Platform):
    state, nonce = _login(lti_app)
    token = platform.id_token(nonce=nonce)
    assert _launch(lti_app, token, state).status_code == 302
    # Reusing the same state (single-use) after a fresh token fails.
    state2, nonce2 = _login(lti_app)
    token2 = platform.id_token(nonce=nonce2)
    assert _launch(lti_app, token2, state).status_code == 401


def test_unknown_state_rejected_401(lti_app: TestClient, platform: _Platform):
    _, nonce = _login(lti_app)
    token = platform.id_token(nonce=nonce)
    assert _launch(lti_app, token, "not-a-real-state").status_code == 401


def test_wrong_message_type_rejected_400(lti_app: TestClient, platform: _Platform):
    state, nonce = _login(lti_app)
    token = platform.id_token(nonce=nonce, message_type="LtiDeepLinkingRequest")
    assert _launch(lti_app, token, state).status_code == 400


def test_foreign_target_link_uri_still_lands_on_our_spa(lti_app: TestClient, platform: _Platform):
    # target_link_uri is attacker-influenced; it must be ignored (no open redirect).
    state, nonce = _login(lti_app, target_link_uri="https://evil.example/steal")
    token = platform.id_token(nonce=nonce)
    resp = _launch(lti_app, token, state)
    assert resp.status_code == 302
    assert resp.headers["location"].startswith("https://mira.example.edu/#/lti-launch")
    assert "evil.example" not in resp.headers["location"]


def test_context_pinning_rejects_different_course_403(lti_app: TestClient, platform: _Platform):
    # First launch pins context_id = course-101.
    state1, nonce1 = _login(lti_app)
    assert _launch(lti_app, platform.id_token(nonce=nonce1), state1).status_code == 302
    # A launch from a different Canvas course is fenced out.
    state2, nonce2 = _login(lti_app)
    token2 = platform.id_token(nonce=nonce2, context_id="course-999")
    assert _launch(lti_app, token2, state2).status_code == 403


def test_state_cookie_present_but_mismatched_rejected_401(lti_app: TestClient, platform: _Platform):
    state, nonce = _login(lti_app)
    token = platform.id_token(nonce=nonce)
    resp = _launch(
        lti_app, token, state,
        headers={"Cookie": f"lti_state={_state_cookie_value('some-other-state')}"},
    )
    assert resp.status_code == 401


def test_state_cookie_absent_launch_still_succeeds(lti_app: TestClient, platform: _Platform):
    # No cookie at all (partitioned/blocked third-party cookies): cookie-free path works.
    state, nonce = _login(lti_app)
    token = platform.id_token(nonce=nonce)
    resp = _launch(lti_app, token, state)
    assert resp.status_code == 302


def test_matching_state_cookie_accepted(lti_app: TestClient, platform: _Platform):
    state, nonce = _login(lti_app)
    token = platform.id_token(nonce=nonce)
    resp = _launch(
        lti_app, token, state,
        headers={"Cookie": f"lti_state={_state_cookie_value(state)}"},
    )
    assert resp.status_code == 302


# ---------------------------------------------------------------------------
# Frame-embedding headers (Session 04): Canvas must be allowed to iframe MIRA
# ---------------------------------------------------------------------------

_EXPECTED_CSP = "frame-ancestors 'self' https://canvas.instructure.com"


def test_spa_response_allows_canvas_frame_ancestor(lti_app: TestClient):
    resp = lti_app.get("/")
    assert resp.status_code == 200
    assert resp.headers.get("content-security-policy") == _EXPECTED_CSP
    assert "*" not in resp.headers.get("content-security-policy", "")
    assert resp.headers.get("x-frame-options") == "SAMEORIGIN"
    assert resp.headers.get("x-frame-options") != "DENY"


def test_lti_response_allows_canvas_frame_ancestor(lti_app: TestClient):
    resp = lti_app.get("/lti/jwks")
    assert resp.status_code == 200
    assert resp.headers.get("content-security-policy") == _EXPECTED_CSP
    assert resp.headers.get("x-frame-options") == "SAMEORIGIN"


def test_launch_redirect_still_carries_frame_headers(lti_app: TestClient, platform: _Platform):
    state, nonce = _login(lti_app)
    resp = _launch(lti_app, platform.id_token(nonce=nonce), state)
    assert resp.status_code == 302
    assert resp.headers.get("content-security-policy") == _EXPECTED_CSP
    assert resp.headers.get("x-frame-options") == "SAMEORIGIN"


# ---------------------------------------------------------------------------
# Cookie posture (Session 04): the only Set-Cookie in the flow is lti_state
# ---------------------------------------------------------------------------

def test_launch_and_exchange_set_no_cookies(lti_app: TestClient, platform: _Platform):
    state, nonce = _login(lti_app)
    launch = _launch(lti_app, platform.id_token(nonce=nonce), state)
    assert "set-cookie" not in {k.lower() for k in launch.headers}
    ticket = _ticket_from_launch(launch)
    ex = lti_app.post("/lti/exchange", json={"ticket": ticket})
    assert ex.status_code == 200
    assert "set-cookie" not in {k.lower() for k in ex.headers}


def test_only_login_sets_the_state_binding_cookie(lti_app: TestClient):
    resp = lti_app.post(
        "/lti/login",
        data={"iss": ISSUER, "client_id": CLIENT_ID},
        follow_redirects=False,
    )
    # Exactly one Set-Cookie, and it is the documented best-effort state cookie.
    set_cookies = [v for k, v in resp.headers.multi_items() if k.lower() == "set-cookie"]
    assert len(set_cookies) == 1
    assert set_cookies[0].lower().startswith("lti_state=")


# ---------------------------------------------------------------------------
# /lti/exchange
# ---------------------------------------------------------------------------

def test_exchange_reused_ticket_rejected_401(lti_app: TestClient, platform: _Platform):
    state, nonce = _login(lti_app)
    resp = _launch(lti_app, platform.id_token(nonce=nonce), state)
    ticket = _ticket_from_launch(resp)
    assert lti_app.post("/lti/exchange", json={"ticket": ticket}).status_code == 200
    # Single-use: a replay fails.
    assert lti_app.post("/lti/exchange", json={"ticket": ticket}).status_code == 401


def test_exchange_unknown_ticket_rejected_401(lti_app: TestClient):
    assert lti_app.post("/lti/exchange", json={"ticket": "nope"}).status_code == 401


def test_failed_exchange_consumes_ticket(lti_app: TestClient, platform: _Platform):
    # A ticket that is expired at exchange time must still be consumed (pop-first),
    # so a retry can never find it live. We simulate by consuming it directly, then
    # confirming a second exchange 401s.
    state, nonce = _login(lti_app)
    resp = _launch(lti_app, platform.id_token(nonce=nonce), state)
    ticket = _ticket_from_launch(resp)
    store = lti_app.app.state.lti_launch_ticket_store
    # Force expiry: rewrite the entry's deadline to the past.
    entry = store._entries[ticket]
    store._entries[ticket] = (entry[0], -1.0)
    assert lti_app.post("/lti/exchange", json={"ticket": ticket}).status_code == 401
    assert ticket not in store._entries  # consumed even on the failure path


def test_launch_dormant_when_public_base_url_unset(
    lti_app: TestClient, monkeypatch: pytest.MonkeyPatch
):
    # With no MIRA_PUBLIC_BASE_URL the launch surface is dormant (404), mirroring the
    # way /lti/jwks 404s when no tool key is configured.
    monkeypatch.setattr(lti_app.app.state.settings, "public_base_url", None)
    assert lti_app.post("/lti/login", data={"iss": ISSUER}).status_code == 404
    assert lti_app.post(
        "/lti/launch", data={"id_token": "x", "state": "y"}
    ).status_code == 404
