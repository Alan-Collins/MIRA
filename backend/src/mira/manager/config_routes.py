"""Manager config endpoints: GET/PATCH /manager/config, GET /manager/llm/providers."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..auth.middleware import require_role
from ..auth.models import User
from ..llm.service import DEFAULT_PROVIDER_NAME, PROVIDER_CONFIG_KEY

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


class ProvidersResponse(BaseModel):
    providers: list[ProviderInfoResponse]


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
    for key, value in body.updates.items():
        await config_repo.set(key, value)
    return ConfigResponse(config=await config_repo.list_all())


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
    return ProvidersResponse(
        providers=[
            ProviderInfoResponse(
                name=info.name,
                display_name=info.display_name,
                configured=info.configured,
                active=(info.name == active),
            )
            for info in registry.available()
        ]
    )
