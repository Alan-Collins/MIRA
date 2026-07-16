"""Public LTI endpoints. Session 01 ships only ``GET /lti/jwks``.

``/lti/jwks`` publishes MIRA's public key set so Canvas can verify the JWTs MIRA
signs (service calls / Deep Linking, added later). No auth — it is a public key set
by design. When LTI is not configured (no tool key), the endpoint 404s so the
feature stays dormant. The login/launch/exchange endpoints arrive in Session 03.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/lti")


@router.get("/jwks")
async def get_jwks(request: Request) -> JSONResponse:
    """Return MIRA's public JWK set, or 404 when LTI is not configured.

    The public JWK is derived once at startup and stored on ``app.state.lti_public_jwk``
    (``None`` when dormant).
    """
    public_jwk = getattr(request.app.state, "lti_public_jwk", None)
    if public_jwk is None:
        raise HTTPException(status_code=404, detail="LTI is not configured")
    return JSONResponse({"keys": [public_jwk]})
