"""Student-facing UI-state routes: small per-user flags that outlive a browser.

First consumer is the per-exercise-kind intro modal, which must appear on a
student's *first* session of a kind and never again — including on the lab
machine they use next week. localStorage cannot answer that, and nothing else
here is per-user-per-UI-concern, so this is a deliberately generic key/value
surface rather than a column per flag.

The table is client-writable, hence the key and value constraints below.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Request
from pydantic import BaseModel, Field

from ..auth.middleware import require_auth
from ..auth.models import User

router = APIRouter(prefix="/me")

# Lowercase words separated by ':', '_' or '-' — enough for "kind-intro:pair_coding"
# and its successors, narrow enough that the table cannot be used as free storage.
KEY_PATTERN = r"^[a-z0-9][a-z0-9:_-]{0,79}$"
MAX_VALUE_LEN = 200


class UiStateResponse(BaseModel):
    state: dict[str, str]


class UiStateValue(BaseModel):
    value: str = Field(min_length=1, max_length=MAX_VALUE_LEN)


class UiStateEntry(BaseModel):
    key: str
    value: str


@router.get("/ui-state", response_model=UiStateResponse)
async def my_ui_state(
    request: Request,
    current_user: User = Depends(require_auth),
) -> UiStateResponse:
    state = await request.app.state.ui_state_repo.get_all(current_user.id)
    return UiStateResponse(state=state)


@router.put("/ui-state/{key}", response_model=UiStateEntry)
async def set_my_ui_state(
    request: Request,
    body: UiStateValue,
    key: str = Path(pattern=KEY_PATTERN),
    current_user: User = Depends(require_auth),
) -> UiStateEntry:
    await request.app.state.ui_state_repo.set(current_user.id, key, body.value)
    return UiStateEntry(key=key, value=body.value)
