"""Public LTI 1.3 endpoints: JWKS + the SSO launch flow (Sessions 01 + 03).

* ``GET /lti/jwks`` (Session 01) — publishes MIRA's public key set so Canvas can
  verify the JWTs MIRA signs. Dormant (404) until a tool key is configured.
* ``GET|POST /lti/login`` — OIDC third-party login init. Validates the issuer,
  mints+persists cookie-free ``state``/``nonce``, and 302-redirects the browser to
  Canvas's auth URL.
* ``POST /lti/launch`` — verifies the signed ``id_token``, consumes the
  ``state``/``nonce``, JIT-provisions the user (always role ``user``), mints the MIRA
  app JWT, and 302s the browser into the SPA carrying a one-time launch ticket.
* ``POST /lti/exchange`` — the SPA redeems the launch ticket for ``{token, role,
  username}`` (single-use), exactly like ``/auth/login``'s response.

All absolute URLs are built from ``MIRA_PUBLIC_BASE_URL`` via ``lti/urls.py`` (review
V7 — the endpoints are unauthenticated, so the request Host header is untrusted).
``/lti/login`` / ``/lti/launch`` / ``/lti/exchange`` are the app's only unauthenticated
POST surfaces besides ``/auth/login``; each is rate-limited (review V2/V3).
"""

from __future__ import annotations

import hashlib
import urllib.parse
from typing import Any, Mapping

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel

from ..auth.tokens import create_access_token
from ..rate_limit import limiter
from .launch_tickets import LaunchTicketStore
from .urls import lti_absolute_url
from .verify import LtiVerificationError, verify_launch_token

router = APIRouter(prefix="/lti")

# LTI claim URIs (IMS Global spec).
MESSAGE_TYPE_CLAIM = "https://purl.imsglobal.org/spec/lti/claim/message_type"
CONTEXT_CLAIM = "https://purl.imsglobal.org/spec/lti/claim/context"
RESOURCE_LINK_MESSAGE_TYPE = "LtiResourceLinkRequest"

# The SPA landing hash the browser is redirected into after a verified launch. The
# one-time ticket rides as a query param *inside* the hash so it never reaches the
# server (the SPA strips it from the URL as soon as it reads it).
_LANDING_HASH = "#/lti-launch"

# Best-effort browser-binding cookie (review V3). Present ⇒ must match the posted
# ``state``; absent (partitioned/blocked third-party cookies) ⇒ server-side-only path.
_STATE_COOKIE = "lti_state"

# Generous per-IP cap — real launches are one request; this only blunts floods against
# the unauthenticated surfaces.
_RATE_LIMIT = "20/minute"


def _state_cookie_value(state: str) -> str:
    """The value stored in the ``lti_state`` cookie: a hash of the OIDC ``state``.

    We store a hash, not the raw ``state``, so the cookie never carries the value that
    also indexes the server-side launch store.
    """
    return hashlib.sha256(state.encode("utf-8")).hexdigest()


def _require_public_base_url(request: Request) -> None:
    """404 the launch endpoints when LTI has no public base URL configured.

    Keeps the flow dormant on a default deployment (mirrors ``/lti/jwks`` 404ing when
    no tool key is set), and means every absolute URL the flow emits is config-derived.
    """
    settings = request.app.state.settings
    if not getattr(settings, "public_base_url", None):
        raise HTTPException(status_code=404, detail="LTI is not configured")


async def _params(request: Request) -> Mapping[str, Any]:
    """Read request params from the form (POST) or the query string (GET).

    Canvas POSTs both ``/lti/login`` (form-encoded) and ``/lti/launch``
    (``response_mode=form_post``); a GET login init reads the same names from the query.
    """
    if request.method == "POST":
        return await request.form()
    return request.query_params


@router.get("/jwks")
async def get_jwks(request: Request) -> JSONResponse:
    """Return MIRA's public JWK set, or 404 when LTI is not configured."""
    public_jwk = getattr(request.app.state, "lti_public_jwk", None)
    if public_jwk is None:
        raise HTTPException(status_code=404, detail="LTI is not configured")
    return JSONResponse({"keys": [public_jwk]})


@router.api_route("/login", methods=["GET", "POST"])
@limiter.limit(_RATE_LIMIT)
async def lti_login(request: Request) -> RedirectResponse:
    """OIDC third-party login init → 302 to the platform auth URL.

    Rejects an unknown issuer with a 400 **before** minting/storing any state (review
    V2 — unauthenticated garbage must not populate the launch store).
    """
    _require_public_base_url(request)
    params = await _params(request)
    issuer = (params.get("iss") or "").strip()
    client_id = (params.get("client_id") or "").strip() or None
    login_hint = params.get("login_hint")
    lti_message_hint = params.get("lti_message_hint")
    if not issuer:
        raise HTTPException(status_code=400, detail="Missing 'iss'")

    reg_repo = request.app.state.lti_registration_repo
    registration = None
    if client_id is not None:
        registration = await reg_repo.get_by_issuer_client(issuer, client_id)
    else:
        # No client_id in the init: accept only when the issuer has exactly one
        # registration (the single-course MVP shape).
        candidates = await reg_repo.get_by_issuer(issuer)
        if len(candidates) == 1:
            registration = candidates[0]
    if registration is None:
        # Nothing stored yet — reject before touching the launch store.
        raise HTTPException(status_code=400, detail="Unknown or ambiguous LTI issuer")

    # Only now (issuer validated) do we mint + persist state/nonce.
    launch_store = request.app.state.lti_launch_store
    launch_state = launch_store.mint(registration.issuer, registration.client_id)

    redirect_uri = lti_absolute_url(request.app.state.settings, "/lti/launch")
    query = {
        "scope": "openid",
        "response_type": "id_token",
        "response_mode": "form_post",
        "prompt": "none",
        "client_id": registration.client_id,
        "redirect_uri": redirect_uri,
        "login_hint": login_hint,
        "lti_message_hint": lti_message_hint,
        "nonce": launch_state.nonce,
        "state": launch_state.state,
    }
    # Drop params the platform didn't send (login_hint / lti_message_hint may be absent).
    query = {k: v for k, v in query.items() if v is not None}
    auth_url = registration.auth_login_url
    sep = "&" if "?" in auth_url else "?"
    location = f"{auth_url}{sep}{urllib.parse.urlencode(query)}"

    response = RedirectResponse(url=location, status_code=302)
    # Best-effort browser binding (review V3). Third-party iframe ⇒ SameSite=None; Secure.
    # HttpOnly: the SPA never reads it. Verified at /lti/launch *if* present.
    response.set_cookie(
        _STATE_COOKIE,
        _state_cookie_value(launch_state.state),
        max_age=300,
        httponly=True,
        secure=True,
        samesite="none",
    )
    return response


@router.post("/launch")
@limiter.limit(_RATE_LIMIT)
async def lti_launch(request: Request) -> RedirectResponse:
    """Verify the ``id_token``, provision the user, and 302 into the SPA with a ticket."""
    _require_public_base_url(request)
    params = await _params(request)
    id_token = params.get("id_token")
    state = params.get("state")
    if not id_token or not state:
        raise HTTPException(status_code=400, detail="Missing id_token or state")

    # Consume state/nonce single-use. Unknown/replayed/expired ⇒ 401.
    launch_store = request.app.state.lti_launch_store
    launch_state = launch_store.consume(state)
    if launch_state is None:
        raise HTTPException(status_code=401, detail="Invalid or expired launch state")

    # Best-effort browser binding (review V3): if the cookie is present it MUST match
    # the posted state; if absent (partitioned cookies) fall back to server-side only.
    cookie = request.cookies.get(_STATE_COOKIE)
    if cookie is not None and cookie != _state_cookie_value(state):
        raise HTTPException(status_code=401, detail="Launch state cookie mismatch")

    reg_repo = request.app.state.lti_registration_repo
    registration = await reg_repo.get_by_issuer_client(
        launch_state.issuer, launch_state.client_id
    )
    if registration is None:
        raise HTTPException(status_code=401, detail="Unknown LTI registration")

    try:
        claims = verify_launch_token(
            id_token,
            registration,
            expected_nonce=launch_state.nonce,
            key_cache=request.app.state.lti_key_cache,
        )
    except LtiVerificationError as exc:
        raise HTTPException(status_code=401, detail="Launch verification failed") from exc

    if claims.get(MESSAGE_TYPE_CLAIM) != RESOURCE_LINK_MESSAGE_TYPE:
        raise HTTPException(status_code=400, detail="Unsupported LTI message type")

    # Pin the Canvas course on first launch; fence subsequent launches to it (review V1).
    context = claims.get(CONTEXT_CLAIM)
    launch_context_id = context.get("id") if isinstance(context, dict) else None
    if registration.context_id is None:
        if launch_context_id:
            await reg_repo.set_context_id(registration.id, launch_context_id)
    elif launch_context_id != registration.context_id:
        raise HTTPException(status_code=403, detail="Launch is from a different course")

    # NOTE (review V6): we deliberately ignore the request/claim `target_link_uri`.
    # Every launch lands on the fixed SPA landing route below; we never redirect to a
    # request- or claim-supplied URL. If deep linking ever honors it, it must first be
    # validated same-origin with MIRA_PUBLIC_BASE_URL.
    subject = claims.get("sub")
    if not subject:
        raise HTTPException(status_code=400, detail="Launch id_token is missing 'sub'")
    display_name = claims.get("name") or claims.get("preferred_name")

    user_repo = request.app.state.user_repo
    user = await user_repo.get_or_create_lti_user(
        registration.issuer, str(subject), preferred_name=display_name
    )

    token = create_access_token(user)
    ticket = request.app.state.lti_launch_ticket_store.issue(
        token=token, role=user.role, username=user.username
    )

    # Hand the ticket to the SPA via the URL fragment — the JWT itself never travels in
    # the URL, and the fragment is not sent to the server on the SPA's own load.
    landing = lti_absolute_url(request.app.state.settings, "/")
    location = f"{landing.rstrip('/')}/{_LANDING_HASH}?ticket={urllib.parse.quote(ticket)}"
    return RedirectResponse(url=location, status_code=302)


class ExchangeRequest(BaseModel):
    ticket: str


class ExchangeResponse(BaseModel):
    token: str
    role: str
    username: str


@router.post("/exchange", response_model=ExchangeResponse)
@limiter.limit(_RATE_LIMIT)
async def lti_exchange(body: ExchangeRequest, request: Request) -> ExchangeResponse:
    """Redeem a one-time launch ticket for the MIRA session ``{token, role, username}``.

    Called by the SPA landing route (JSON body). Single-use: the ticket is consumed on
    **every** lookup (including failures), so a retry with the same ticket 401s.
    """
    store: LaunchTicketStore = request.app.state.lti_launch_ticket_store
    launch_ticket = store.consume(body.ticket) if body.ticket else None
    if launch_ticket is None:
        raise HTTPException(status_code=401, detail="Invalid or expired launch ticket")
    return ExchangeResponse(
        token=launch_ticket.token,
        role=launch_ticket.role,
        username=launch_ticket.username,
    )
