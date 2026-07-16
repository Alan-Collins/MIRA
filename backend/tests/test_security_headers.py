"""Frame-embedding headers on the deny-by-default (LTI-unconfigured) app (Session 04).

The shared ``client`` fixture builds an app with no LTI key / registration, so the
frame-ancestors posture must be the new deny-by-default one: ``'self'`` only, with no
Canvas host and no wildcard. Existing route bodies must be otherwise unchanged.
"""

from __future__ import annotations

from fastapi.testclient import TestClient


def _csp(resp) -> str:
    return resp.headers.get("content-security-policy", "")


def test_spa_response_denies_framing_by_default(client: TestClient):
    resp = client.get("/")
    assert resp.status_code == 200
    assert _csp(resp) == "frame-ancestors 'self'"
    assert resp.headers.get("x-frame-options") == "SAMEORIGIN"


def test_api_response_carries_deny_by_default_headers(client: TestClient):
    # An unauthenticated API route still carries the headers; never DENY.
    resp = client.get("/lti/jwks")  # 404 when dormant, but headers still apply
    assert _csp(resp) == "frame-ancestors 'self'"
    assert "*" not in _csp(resp)
    assert resp.headers.get("x-frame-options") == "SAMEORIGIN"
    assert resp.headers.get("x-frame-options") != "DENY"


def test_no_wildcard_frame_ancestors_when_unconfigured(client: TestClient):
    resp = client.get("/")
    assert "https://" not in _csp(resp)  # no Canvas host without a registration
