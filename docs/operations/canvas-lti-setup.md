# Canvas LTI 1.3 setup (operator runbook)

How to connect MIRA to a Canvas course as an LTI 1.3 / LTI Advantage tool, so students
launch MIRA from Canvas with single sign-on (no MIRA password). This is the concise
operator path; for background and design rationale see
[`.scratch/canvas_integration/requirements.md`](../../.scratch/canvas_integration/requirements.md).

The feature is **dormant** until both a tool key **and** `MIRA_PUBLIC_BASE_URL` are set —
a default MIRA deployment exposes no LTI surface (`/lti/jwks` and the launch endpoints
return 404).

## Prerequisites

- MIRA reachable at a **public HTTPS URL** (LTI 1.3 mandates TLS). Call it
  `https://mira.example.edu` below.
- Admin access to the Canvas account (to create a Developer Key) and to the **one**
  target course.

## 1. Generate the tool keypair

MIRA signs LTI JWTs with an RSA private key and publishes the public half at `/lti/jwks`.

```bash
cd backend
uv run python scripts/generate_lti_keypair.py > lti_private_key.pem   # never commit this
```

Then in MIRA's `.env`:

```
MIRA_LTI_PRIVATE_KEY_PATH=lti_private_key.pem
MIRA_LTI_KID=mira-lti-1          # any stable id; keep it constant
MIRA_PUBLIC_BASE_URL=https://mira.example.edu
```

Restart MIRA and confirm the public key is live:

```bash
curl https://mira.example.edu/lti/jwks     # → {"keys":[{...,"kid":"mira-lti-1"}]}
```

## 2. URLs to give Canvas

All are built from `MIRA_PUBLIC_BASE_URL` (never from request Host headers):

| Canvas Developer Key field        | Value                                   |
| --------------------------------- | --------------------------------------- |
| Target Link URI                   | `https://mira.example.edu/`             |
| OpenID Connect Initiation Url     | `https://mira.example.edu/lti/login`    |
| Redirect URIs                     | `https://mira.example.edu/lti/launch`   |
| Public JWK URL (**JWK Method**)   | `https://mira.example.edu/lti/jwks`     |

Use the **JWK URL** method (not a pasted JWK) so key rotation is just a MIRA-side redeploy.

## 3. Create the Canvas Developer Key (LTI)

In Canvas: **Admin → Developer Keys → + Developer Key → + LTI Key**.

- **Method:** *Public JWK URL* → the `/lti/jwks` URL above.
- **Redirect URIs / Target Link URI / OIDC init URL:** as in the table above.
- **Privacy Level:** *Public* sends the user's name, which MIRA shows as
  `preferred_name`. *Anonymous* is fine too — MIRA works either way; the name simply
  stays empty. (MIRA never depends on Canvas roles: **every** launched user is
  provisioned as role `user`.)
- **Placement:** a course navigation link (or an assignment/module link) is enough.

**Scope the key to the one course (important).** Ask the Canvas admin to keep the key
**OFF** account-wide (leave state *Off* at the account level, or restrict availability),
then **install/enable it in the single target course only**. MIRA additionally pins the
Canvas `context_id` on the first launch and rejects launches from any other course
(HTTP 403), so even an over-broadly-enabled key cannot JIT-provision accounts outside
the intended course — but scoping the key is the first fence.

After saving, Canvas shows the key's **Client ID** (a long number). You also need the
**Deployment ID** (course → the placement → *deployment id*, or from the key details).

## 4. Seed the registration in MIRA

MIRA stores one platform registration row per Canvas deployment. Seed it from env (it is
inserted once on startup if no matching row exists):

```
MIRA_LTI_REGISTRATION_JSON={"issuer":"https://canvas.instructure.com","client_id":"<CLIENT_ID>","deployment_id":"<DEPLOYMENT_ID>","auth_login_url":"https://canvas.instructure.com/api/lti/authorize_redirect","token_url":"https://canvas.instructure.com/login/oauth2/token","key_set_url":"https://canvas.instructure.com/api/lti/security/jwks"}
```

Field mapping:

| JSON field       | Where it comes from                                              |
| ---------------- | --------------------------------------------------------------- |
| `issuer`         | Canvas platform issuer (cloud: `https://canvas.instructure.com`; region-hosted instances differ — check the platform's OIDC config) |
| `client_id`      | Developer Key **Client ID**                                     |
| `deployment_id`  | The course **Deployment ID**                                    |
| `auth_login_url` | Canvas OIDC auth redirect endpoint                              |
| `token_url`      | Canvas OAuth2 token endpoint                                    |
| `key_set_url`    | Canvas public JWKS endpoint                                     |

`context_id` and `audience` are optional and left unset — MIRA pins `context_id` itself
on first launch.

Restart MIRA. Place the tool link in the course (**Course → Settings → Navigation**, or
add it to a module/assignment) and click it as a test student: you should land in MIRA,
signed in, inside the Canvas iframe.

## 5. Reverse proxy — proxy headers (REQUIRED)

A public HTTPS deployment runs behind a TLS-terminating reverse proxy. Start uvicorn so
it trusts the proxy's forwarding headers:

```bash
uv run uvicorn mira.server:app --host 0.0.0.0 --port 8765 \
    --proxy-headers --forwarded-allow-ips=<proxy-ip>
```

**Why it's mandatory:** MIRA's rate limits (login, and the LTI login/launch/exchange
limits) key on the client IP. Without `--proxy-headers` every request appears to come
from the proxy's IP, so all per-IP limits collapse into **one global bucket** — a single
abuser can rate-limit the entire class.

**How to verify:** trip a per-IP limit from one client and confirm it hits *only that
client* (others still succeed), or confirm real client IPs (not the proxy's) appear in
MIRA's logs. If `MIRA_PUBLIC_BASE_URL` is `https://…` but MIRA sees plain-`http`
requests with no forwarding header, MIRA logs a one-time startup-style warning to this
effect.

## 6. Framing / iframe headers

Canvas renders MIRA in an `<iframe>`. MIRA sends, on every response:

- `Content-Security-Policy: frame-ancestors 'self' https://<canvas-host>` (deny-by-
  default `'self'` only when LTI is unconfigured — never a wildcard), and
- `X-Frame-Options: SAMEORIGIN` for legacy proxy/browser chains.

Modern browsers let the CSP `frame-ancestors` directive win when both are present, so
the Canvas iframe works. The Canvas origin(s) are derived from the registration's
`issuer` / `auth_login_url` host.

**If your course pages render on a host that differs from the LTI `issuer`** (e.g.
`https://school.instructure.com` while the issuer is the `canvas.instructure.com`
platform id), add the framing host explicitly:

```
MIRA_LTI_FRAME_ANCESTORS=https://school.instructure.com
```

**If your reverse proxy injects its own `X-Frame-Options`** (many do by default), drop
or override it. A proxy `X-Frame-Options: DENY` will break the Canvas iframe; MIRA's own
`SAMEORIGIN` + CSP already provide the correct posture.

## Notes

- No `CORSMiddleware` is needed: MIRA serves the SPA, REST API, and `/ws` from one
  same-origin app, so there is no cross-origin API call inside the iframe.
- The launch is **cookie-free by design**. MIRA sets one optional, best-effort
  `SameSite=None; Secure; HttpOnly` state-binding cookie at `/lti/login`; if the browser
  drops it (partitioned/blocked third-party cookies) the launch still succeeds via the
  server-side state store.
- Passwordless LTI users have no MIRA password. When their session expires they simply
  re-open MIRA from the Canvas course link.
