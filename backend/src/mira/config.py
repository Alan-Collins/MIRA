"""Application settings loaded from env / .env."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # No longer required: a deployment may run a non-Anthropic provider whose key
    # lives in a different env var. The lifespan fails fast if *no* registered
    # provider is configured. AnthropicProvider reads ANTHROPIC_API_KEY itself.
    anthropic_api_key: str | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    jwt_secret: str = Field(default="change-me-in-production", alias="MIRA_JWT_SECRET")

    @property
    def allowed_origins_set(self) -> frozenset[str]:
        return frozenset(s.strip() for s in self.allowed_origins.split(",") if s.strip())

    @field_validator("jwt_secret")
    @classmethod
    def jwt_secret_must_be_strong(cls, v: str) -> str:
        if v == "change-me-in-production" or len(v) < 32:
            raise ValueError(
                "MIRA_JWT_SECRET must be set to a strong random value "
                "(minimum 32 characters, not the default placeholder). "
                "Generate one with: python3 -c \"import secrets; print(secrets.token_hex(32))\""
            )
        return v
    admin_password: str | None = Field(default=None, alias="MIRA_ADMIN_PASSWORD")
    docker_runner_image: str = Field(default="mira-runner:1", alias="MIRA_DOCKER_IMAGE")
    docker_host: str | None = Field(default=None, alias="DOCKER_HOST")
    # Maximum containers executing at once. This is the real protection for the
    # host; the former pre-warm pool was measured at ~20ms of a ~236ms run (it
    # pre-created containers but never pre-*started* them), so it was removed in
    # favour of an explicit concurrency bound that also works across many images.
    docker_max_concurrent: int = Field(default=8, alias="MIRA_DOCKER_MAX_CONCURRENT")
    docker_queue_timeout: float = Field(default=5.0, alias="MIRA_DOCKER_QUEUE_TIMEOUT")
    # Whether managers may build their own runner images in-app. A Dockerfile
    # build is root-level code execution on the host daemon with network access —
    # a step up from a `before_script`, which only ever runs inside the locked
    # down sandbox. Runtime isolation is unaffected by Dockerfile content (the
    # runner forces user=nobody, cap_drop=ALL, no-new-privileges and
    # network_disabled at create time regardless), but a deployment whose
    # managers are not trusted as root should turn this off.
    allow_image_builds: bool = Field(default=True, alias="MIRA_ALLOW_IMAGE_BUILDS")
    # Ceiling on how long one `docker build` may run before it is abandoned.
    image_build_timeout_s: float = Field(
        default=600.0, alias="MIRA_IMAGE_BUILD_TIMEOUT_S"
    )
    # Cap on manager-authored images. Each is GB-scale on disk, so an unbounded
    # count fills the volume the DB and LLM traces also live on.
    max_runner_images: int = Field(default=10, alias="MIRA_MAX_RUNNER_IMAGES")
    # Files staged into an image's build context (a manager's own scripts, small
    # reference data). Bytes on disk under <dir>/<image_id>/<filename>; the DB
    # holds only metadata. Capped well below the exercise data-file budget
    # because every byte here is baked into an image layer and paid for on every
    # pull, not mounted per run.
    runner_image_files_dir: Path = Field(
        default=Path("runner_image_files"), alias="MIRA_RUNNER_IMAGE_FILES_DIR"
    )
    max_runner_image_files_bytes: int = Field(
        default=20 * 1024 * 1024, alias="MIRA_MAX_RUNNER_IMAGE_FILES_BYTES"
    )
    allowed_origins: str = Field(
        # Dev defaults cover both loopback spellings: with the WS now proxied
        # through Vite, the backend sees the browser's real Origin, which may be
        # localhost or 127.0.0.1 depending on how the dev page is opened.
        default=(
            "http://localhost:5173,http://localhost:8765,"
            "http://127.0.0.1:5173,http://127.0.0.1:8765"
        ),
        alias="MIRA_ALLOWED_ORIGINS",
    )
    # There is deliberately no deployment-wide model setting: the model is chosen
    # by the `llm_model_tier` system-config key (fast/balanced/best), mapped to a
    # concrete model by the *active* provider. An exact-model pin belongs to the
    # provider that owns the id, and each provider reads its own env var
    # (MIRA_ANTHROPIC_MODEL / MIRA_OPENAI_MODEL / LOCAL_LLM_MODEL) so switching
    # providers in-app can never carry another vendor's model id along.
    #
    # Deployment-wide active LLM provider. The system-config store's
    # `llm_provider` key takes precedence; this env var is the next fallback,
    # then "anthropic". Resolved per-call by LLMService (no restart to switch).
    llm_provider: str | None = Field(default=None, alias="MIRA_LLM_PROVIDER")
    # Drop-in provider plugin directory, scanned once at startup. Resolved
    # relative to the backend working directory like `prompts_dir`. A missing
    # directory is a no-op.
    llm_provider_dir: Path = Field(
        default=Path("llm_providers"), alias="MIRA_LLM_PROVIDER_DIR"
    )
    db_path: Path = Field(default=Path("mira.sqlite"), alias="MIRA_DB_PATH")
    host: str = Field(default="localhost", alias="MIRA_HOST")
    port: int = Field(default=8765, alias="MIRA_PORT")
    log_level: str = Field(default="INFO", alias="MIRA_LOG_LEVEL")
    log_file: str | None = Field(default=None, alias="MIRA_LOG_FILE")
    prompts_dir: Path = Field(default=Path("prompts"), alias="MIRA_PROMPTS_DIR")
    summarisation_sweep_interval_seconds: float = Field(
        default=30.0, alias="MIRA_SUMMARISATION_SWEEP_INTERVAL_SECONDS"
    )
    # Candidate cap per sweep pass. A throughput cap, not a correctness one: the
    # query now excludes connected sessions and parked failures and drains
    # oldest-first, so nothing eligible can be starved out of a full window.
    summarisation_sweep_limit: int = Field(
        default=200, alias="MIRA_SUMMARISATION_SWEEP_LIMIT"
    )
    # Grace period before the connection-aware sweep summarises a disconnected
    # session, so transient drops (HMR, network blips, tab-switches) that
    # reconnect quickly don't trigger the (expensive) pipeline mid-session.
    summarisation_disconnect_grace_seconds: float = Field(
        default=30.0, alias="MIRA_SUMMARISATION_DISCONNECT_GRACE_SECONDS"
    )
    # How often to poll for finished batch (deferred) LLM work. The provider's
    # completion window runs to 24h, but measured turnaround on a single-session
    # summary batch is minutes — and this interval is added to every one of them
    # before the student sees a debrief, so it is the student-visible half of the
    # latency and worth spending a cheap poll on.
    batch_poll_interval_seconds: float = Field(
        default=30.0, alias="MIRA_BATCH_POLL_INTERVAL_SECONDS"
    )
    # Optional full LLM request/response trace logging. Off by default; when on,
    # every Anthropic call appends one JSONL record (request + response) to a
    # size-rotated file set, capped by max_bytes * max_files total. Safe to run
    # in prod under the 25GB disk thanks to the cap.
    llm_trace_enabled: bool = Field(default=False, alias="MIRA_LLM_TRACE_ENABLED")
    llm_trace_dir: Path = Field(default=Path("llm_traces"), alias="MIRA_LLM_TRACE_DIR")
    llm_trace_max_bytes: int = Field(
        default=50_000_000, alias="MIRA_LLM_TRACE_MAX_BYTES"
    )
    llm_trace_max_files: int = Field(default=20, alias="MIRA_LLM_TRACE_MAX_FILES")

    # Per-exercise data files: bytes stored on disk under
    # <data_files_dir>/<exercise_id>/<filename>; the DB only holds metadata. A
    # copy of each file is injected into the sandbox container's /sandbox/data on
    # every run for that exercise.
    data_files_dir: Path = Field(
        default=Path("exercise_data_files"), alias="MIRA_DATA_FILES_DIR"
    )
    max_exercise_files_bytes: int = Field(
        default=50 * 1024 * 1024, alias="MIRA_MAX_EXERCISE_FILES_BYTES"
    )
    max_single_file_bytes: int = Field(
        default=50 * 1024 * 1024, alias="MIRA_MAX_SINGLE_FILE_BYTES"
    )

    # Code-playground scratch files: bytes on disk under
    # <playground_files_dir>/<user_id>/<filename>, mounted into /sandbox/data on
    # that manager's playground runs. No table — the directory is the whole
    # record (see playground/file_service.py). Shares the exercise data-file
    # budget: same bytes, same place in the container, same cost per run.
    playground_files_dir: Path = Field(
        default=Path("playground_files"), alias="MIRA_PLAYGROUND_FILES_DIR"
    )

    # --- Canvas LTI 1.3 SSO (all optional; feature is dormant unless a key is set) ---
    # The tool's RSA private key (PEM) used to sign LTI service/Deep-Link JWTs and
    # whose public half is published at /lti/jwks. Provide EITHER the PEM inline
    # (MIRA_LTI_PRIVATE_KEY) or a path to a PEM file (MIRA_LTI_PRIVATE_KEY_PATH).
    # Never commit a real key; generate one with backend/scripts/generate_lti_keypair.py.
    lti_private_key: str | None = Field(default=None, alias="MIRA_LTI_PRIVATE_KEY")
    lti_private_key_path: Path | None = Field(
        default=None, alias="MIRA_LTI_PRIVATE_KEY_PATH"
    )
    # Stable key id advertised in the published JWK and each signed JWT header.
    lti_kid: str = Field(default="mira-lti-1", alias="MIRA_LTI_KID")
    # Public, Canvas-reachable base URL of this deployment (e.g. https://mira.example.edu).
    # SECURITY (review V7): every absolute URL the LTI subsystem emits — login/launch/
    # jwks URLs, the OIDC redirect_uri, the post-launch redirect — MUST be built from
    # this value, never from the request's Host / X-Forwarded-Host headers, because the
    # LTI endpoints are unauthenticated and thus Host-header-poisonable.
    public_base_url: str | None = Field(default=None, alias="MIRA_PUBLIC_BASE_URL")
    # Optional single-course registration seed (mirrors the admin-account seed): a JSON
    # object with issuer, client_id, deployment_id, auth_login_url, token_url,
    # key_set_url, and optional audience / context_id. Inserted once on startup if no
    # matching row exists. Multi-registration management is out of scope.
    lti_registration_json: str | None = Field(
        default=None, alias="MIRA_LTI_REGISTRATION_JSON"
    )
    # Extra Canvas origins allowed to frame MIRA (comma-separated), added to the
    # CSP ``frame-ancestors`` list beyond what the registration's issuer/auth host
    # imply. Needed when the institution's Canvas course pages render on a host that
    # differs from the LTI issuer (e.g. school.instructure.com vs canvas.instructure.com).
    # Bare hosts are treated as https. Never a wildcard.
    lti_frame_ancestors: str = Field(default="", alias="MIRA_LTI_FRAME_ANCESTORS")

    @property
    def lti_frame_ancestors_list(self) -> list[str]:
        return [s.strip() for s in self.lti_frame_ancestors.split(",") if s.strip()]

    @property
    def lti_enabled(self) -> bool:
        """LTI is active only when a tool private key is configured (inline or file)."""
        return bool(self.lti_private_key or self.lti_private_key_path)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    # Populate os.environ from .env before anything reads it. pydantic-settings
    # loads .env only into the Settings object, but the LLM providers detect
    # their API keys straight off os.environ (env-only key handling per the
    # plugin contract). Without this, a valid .env yields "No LLM provider is
    # configured" at startup. Real environment variables take precedence (no
    # override), matching pydantic's own env > .env ordering.
    #
    # Tests set MIRA_DISABLE_DOTENV=1 so the suite stays isolated from whatever
    # a developer happens to have in their local .env (provider selection, model
    # pins, etc.).
    if not os.environ.get("MIRA_DISABLE_DOTENV"):
        env_file = Settings.model_config.get("env_file") or ".env"
        load_dotenv(env_file)
    return Settings()  # type: ignore[call-arg]
