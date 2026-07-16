"""Canvas LTI 1.3 SSO subsystem.

Scope (decided 2026-07-16): SSO launch only, one Canvas course per MIRA instance,
no Deep Linking / NRPS / AGS. See ``.scratch/canvas_integration/requirements.md`` §0
and ``implementation_plan.md``.

Library decision: this subsystem uses **pylti1p3** for LTI message/claims validation
and JWK derivation (Session 03 wraps its ``MessageLaunch`` in thin FastAPI adapters
over a DB-backed, cookie-free launch-data store). The low-level token-verification
primitive here (``verify.py``) is built directly on ``PyJWT`` — the JOSE library
pylti1p3 itself depends on — so we retain precise control over the security-critical
knobs the review demands: pinning ``algorithms=["RS256"]`` (defeating ``alg: none`` /
HS256 key-confusion), ``aud``-array + ``azp`` handling, and bounded/timeout-capped
platform-JWKS fetching. Rationale recorded here and in ``PROGRESS.md``.
"""
