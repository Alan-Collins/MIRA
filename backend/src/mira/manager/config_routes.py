"""Manager config endpoints: GET/PATCH /manager/config, GET /manager/llm/providers."""

from __future__ import annotations

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..auth.middleware import require_role
from ..auth.models import User
from ..llm.base import (
    DEFAULT_MODEL_TIER,
    DEFAULT_REASONING_EFFORT,
    MODEL_TIER_NAMES,
    REASONING_EFFORT_LEVELS,
)
from ..llm.pricing import PRICE_CONFIG_KEYS
from ..llm.service import (
    DEFAULT_PROVIDER_NAME,
    MODEL_TIER_CONFIG_KEY,
    PROVIDER_CONFIG_KEY,
    REASONING_EFFORT_CONFIG_KEY,
)
from ..usage.periods import SPEND_LIMIT_PERIODS, USAGE_TIMEZONE_CONFIG_KEY
from ..usage.spend_limit import (
    SPEND_LIMIT_CONFIG_KEY,
    SPEND_LIMIT_PERIOD_CONFIG_KEY,
)

router = APIRouter(prefix="/manager/config")

# Providers live under /manager/llm (a sibling of the config store they complement).
llm_router = APIRouter(prefix="/manager/llm")


class ConfigResponse(BaseModel):
    config: dict[str, str]


class ConfigPatchRequest(BaseModel):
    updates: dict[str, str]


class ProviderInfoResponse(BaseModel):
    name: str
    display_name: str
    configured: bool
    active: bool
    # {tier: concrete model id} for the active provider's model-quality selector.
    tiers: dict[str, str]
    # Whether this provider applies `llm_reasoning_effort`. False ⇒ the manager
    # UI locks the reasoning selector rather than showing an inert control.
    supports_reasoning_effort: bool
    # Whether this provider has a batch API. False ⇒ the manager UI disables the
    # deferred-summaries toggle instead of offering an inert switch.
    supports_batch: bool


class ProvidersResponse(BaseModel):
    providers: list[ProviderInfoResponse]
    # Ordered tier names (fast/balanced/best) and the currently selected tier.
    model_tier_names: list[str]
    model_tier: str
    # Ordered reasoning-effort levels and the currently selected value. The
    # "default" sentinel means "use the model's own default effort".
    reasoning_effort_levels: list[str]
    reasoning_effort: str


@router.get("", response_model=ConfigResponse)
async def get_config(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> ConfigResponse:
    config_repo = request.app.state.config_repo
    return ConfigResponse(config=await config_repo.list_all())


@router.patch("", response_model=ConfigResponse)
async def patch_config(
    body: ConfigPatchRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> ConfigResponse:
    config_repo = request.app.state.config_repo
    registry = request.app.state.provider_registry
    # The config store is otherwise a blind key-value write; guard the one key
    # whose bad value would silently disable every LLM call.
    if PROVIDER_CONFIG_KEY in body.updates:
        name = body.updates[PROVIDER_CONFIG_KEY]
        if not registry.is_registered(name):
            raise HTTPException(
                status_code=400,
                detail=f"Unknown LLM provider {name!r}.",
            )
        if not registry.is_configured(name):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"LLM provider {name!r} has no API key configured on the "
                    "server; cannot make it active."
                ),
            )
    if MODEL_TIER_CONFIG_KEY in body.updates:
        tier = body.updates[MODEL_TIER_CONFIG_KEY]
        if tier not in MODEL_TIER_NAMES:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Unknown model tier {tier!r}; expected one of "
                    f"{', '.join(MODEL_TIER_NAMES)}."
                ),
            )
    if REASONING_EFFORT_CONFIG_KEY in body.updates:
        effort = body.updates[REASONING_EFFORT_CONFIG_KEY]
        if effort not in REASONING_EFFORT_LEVELS:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Unknown reasoning effort {effort!r}; expected one of "
                    f"{', '.join(REASONING_EFFORT_LEVELS)}."
                ),
            )
    _validate_spend_settings(body.updates)
    for key, value in body.updates.items():
        await config_repo.set(key, value)
    return ConfigResponse(config=await config_repo.list_all())


def _validate_spend_settings(updates: dict[str, str]) -> None:
    """Reject anything that would silently fall back to a default.

    The loaders behind these keys are deliberately forgiving — a corrupt row
    must not take the deployment down — which is exactly why the write has to be
    strict. A rate saved as "$3.00" would be read as the default and misprice
    every student's limit with nothing on screen to say so.
    """
    price_keys = set(PRICE_CONFIG_KEYS.values())
    for key in price_keys & updates.keys():
        _require_non_negative_number(key, updates[key], "price")

    if SPEND_LIMIT_CONFIG_KEY in updates:
        _require_non_negative_number(
            SPEND_LIMIT_CONFIG_KEY, updates[SPEND_LIMIT_CONFIG_KEY], "spend limit"
        )

    if SPEND_LIMIT_PERIOD_CONFIG_KEY in updates:
        period = updates[SPEND_LIMIT_PERIOD_CONFIG_KEY]
        if period not in SPEND_LIMIT_PERIODS:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Unknown spend-limit period {period!r}; expected one of "
                    f"{', '.join(SPEND_LIMIT_PERIODS)}."
                ),
            )

    if USAGE_TIMEZONE_CONFIG_KEY in updates:
        name = updates[USAGE_TIMEZONE_CONFIG_KEY].strip()
        if name:  # blank = fall back to the course run's timezone
            try:
                ZoneInfo(name)
            except (ZoneInfoNotFoundError, ValueError):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Unknown timezone {name!r}; expected an IANA name such "
                        "as 'America/New_York'."
                    ),
                ) from None


def _require_non_negative_number(key: str, raw: str, what: str) -> None:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=400,
            detail=f"{key} must be a number (got {raw!r}).",
        ) from None
    if value < 0:
        raise HTTPException(
            status_code=400, detail=f"A {what} cannot be negative ({key} = {raw!r})."
        )


async def _active_provider_name(config_repo, registry, env_provider: str | None) -> str:
    """Resolve the active provider the same way LLMService does.

    config `llm_provider` → env `MIRA_LLM_PROVIDER` → "anthropic", then fall
    back to the first configured provider if that selection isn't usable.
    """
    name = await config_repo.get(PROVIDER_CONFIG_KEY)
    if not name:
        name = env_provider
    if not name:
        name = DEFAULT_PROVIDER_NAME
    if registry.is_registered(name) and registry.is_configured(name):
        return name
    return registry.first_configured() or name


@llm_router.get("/providers", response_model=ProvidersResponse)
async def list_providers(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> ProvidersResponse:
    config_repo = request.app.state.config_repo
    registry = request.app.state.provider_registry
    env_provider = request.app.state.settings.llm_provider
    active = await _active_provider_name(config_repo, registry, env_provider)
    tier = await config_repo.get(MODEL_TIER_CONFIG_KEY)
    if tier not in MODEL_TIER_NAMES:
        tier = DEFAULT_MODEL_TIER
    effort = await config_repo.get(REASONING_EFFORT_CONFIG_KEY)
    if effort not in REASONING_EFFORT_LEVELS:
        effort = DEFAULT_REASONING_EFFORT
    return ProvidersResponse(
        providers=[
            ProviderInfoResponse(
                name=info.name,
                display_name=info.display_name,
                configured=info.configured,
                active=(info.name == active),
                tiers=info.tiers,
                supports_reasoning_effort=info.supports_reasoning_effort,
                supports_batch=info.supports_batch,
            )
            for info in registry.available()
        ],
        model_tier_names=list(MODEL_TIER_NAMES),
        model_tier=tier,
        reasoning_effort_levels=list(REASONING_EFFORT_LEVELS),
        reasoning_effort=effort,
    )
