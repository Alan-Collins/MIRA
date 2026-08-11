"""Provider-agnostic LLM contract.

Everything an ``LLMProvider`` implementation needs — the request/response
dataclasses (MIRA's internal, Anthropic-shaped wire format), the provider ABC,
and the errors that cross the provider boundary — lives here so no call site
depends on a vendor SDK. ``SpendLimitExceededError`` and ``MaxTokensExceededError``
are MIRA-level policy signals raised by ``LLMService`` rather than a provider,
but this module is their natural shared home (they are imported widely).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import ClassVar


@dataclass
class LLMRequest:
    """One turn's worth of input, in MIRA's internal (Anthropic-shaped) format.

    ``messages`` are Anthropic-shaped message dicts and ``tools`` use the
    Anthropic ``input_schema`` tool schema. ``cache`` is a hint: providers with
    explicit prompt-cache control (Anthropic) act on it; others may ignore it.
    """

    model: str
    max_tokens: int
    messages: list[dict]
    system: str | list[dict] | None = None
    tools: list[dict] | None = None
    output_config: dict | None = None
    cache: bool = False
    # Deployment-wide reasoning effort for this call, or ``None`` to use the
    # model's own default. One of ``REASONING_EFFORT_LEVELS`` minus the
    # ``"default"`` sentinel (which ``LLMService`` resolves to ``None``).
    # Providers whose API has no reasoning control ignore it.
    reasoning_effort: str | None = None
    # Optional call *identity*, for providers that can use it as a routing or
    # attribution hint. Neither affects the model's output, so a provider that
    # ignores them behaves identically.
    #
    # ``conv_id`` groups calls that share a prompt prefix — one conversation.
    # OpenAI maps it to ``prompt_cache_key`` to steer requests with the same
    # prefix onto the same cache, which raises the hit rate once several
    # sessions run concurrently.
    conv_id: str | None = None
    # ``user_id`` is MIRA's internal integer id. Providers must send a derived,
    # non-reversible handle (never a username or email) where their API wants an
    # end-user identifier for abuse attribution.
    user_id: int | None = None


@dataclass
class LLMUsage:
    """Token accounting for one turn (feeds the spend limit and spend reporting).

    The four token fields are **disjoint** — this is Anthropic's convention, and
    MIRA's internal contract. ``input_tokens`` counts only *uncached* input;
    cached input is reported separately so each per-MTok rate (cache write,
    cache read) can apply to the tokens it actually prices. APIs that report an
    *inclusive* input total (both OpenAI surfaces do)
    must subtract the cached half before filling this in, or every cached token
    is charged twice.

    ``reasoning_tokens`` is a **subset** of ``output_tokens``, not an addition to
    it — providers bill reasoning as output. It is reported for visibility only
    (spend attribution, and confirming a reasoning pin is holding) and is never
    added into a total.
    """

    input_tokens: int
    output_tokens: int
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0
    reasoning_tokens: int = 0


@dataclass
class LLMResponse:
    """One turn's output. ``content`` is a list of plain Anthropic-shaped block
    dicts — ``{"type": "text", "text": ...}`` and
    ``{"type": "tool_use", "id": ..., "name": ..., "input": {...}}`` — never SDK
    objects, so it persists and replays without further serialization.
    """

    content: list[dict]
    stop_reason: str
    usage: LLMUsage
    model: str


@dataclass
class BatchRequestItem:
    """One request in a batch submission.

    ``custom_id`` is the caller's handle for this item; it is echoed back on the
    matching ``BatchResult`` and is how a call site reattaches a result to the
    work that produced it (a conv_id, an exercise id, …). It must be unique
    within a submission.
    """

    custom_id: str
    request: LLMRequest


@dataclass
class BatchResult:
    """One completed item from a batch. Exactly one of the two payloads is set."""

    custom_id: str
    response: LLMResponse | None = None
    # Provider-supplied failure text for this *item*; the batch as a whole can
    # succeed while individual items fail.
    error: str | None = None

    @property
    def succeeded(self) -> bool:
        return self.response is not None


@dataclass
class BatchPoll:
    """The state of a submitted batch.

    ``results`` is populated only once the batch reaches a terminal state, and
    may still contain per-item failures.
    """

    status: str
    results: list[BatchResult]
    # The provider's own epoch-second timestamps for the batch, when it reports
    # them. These are what turnaround should be measured from — a poller's view
    # of "when it finished" is really "when we next looked", which inflates the
    # figure by up to one poll interval.
    provider_submitted_at: int | None = None
    provider_completed_at: int | None = None

    # Provider statuses are normalized to this vocabulary by the provider.
    TERMINAL: ClassVar[frozenset[str]] = frozenset({"completed", "failed", "expired", "cancelled"})

    @property
    def is_terminal(self) -> bool:
        return self.status in self.TERMINAL


class BatchNotSupportedError(Exception):
    """Raised when batch work is asked of a provider that has no batch API.

    Explicit rather than a silent no-op: a caller that believes it queued work
    which was in fact dropped would leave that work undone indefinitely.
    """


class LLMProviderError(Exception):
    """Raised by a provider when the underlying API call fails.

    Wraps the vendor SDK error so callers can guard on transport failures
    without importing that SDK. Carries the fields MIRA logs and reacts to.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_type: str | None = None,
        request_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_type = error_type
        self.request_id = request_id


class SpendLimitExceededError(Exception):
    """Raised when a user has exhausted their spend limit for the current period.

    The period is the manager-set day or week (see ``mira/usage/spend_limit.py``);
    this used to be a pair of daily token caps, which could not express the one
    thing a course actually needs to bound — dollars.
    """


class MaxTokensExceededError(Exception):
    """Raised when the API response was cut short by the max_tokens limit."""

    def __init__(self, partial_text: str) -> None:
        super().__init__("Response truncated: stop_reason was max_tokens")
        self.partial_text = partial_text


# Coarse, provider-independent quality tiers a deployment picks from. MIRA uses
# one tier deployment-wide (system-config key ``llm_model_tier``); each provider
# maps these names to concrete model ids via ``LLMProvider.MODEL_TIERS``.
MODEL_TIER_NAMES: tuple[str, ...] = ("fast", "balanced", "best")
DEFAULT_MODEL_TIER = "balanced"

# Deployment-wide reasoning-effort levels (system-config key
# ``llm_reasoning_effort``). ``"default"`` is a sentinel meaning "send no
# reasoning param, let the model use its own default effort" — note this is *not*
# the same as off: a gpt-5.6 model with the param omitted still reasons. The
# other levels map onto the provider's reasoning control (e.g. OpenAI Responses
# ``reasoning.effort``). Providers without reasoning control ignore the value.
#
# The list mirrors what gpt-5.6 actually accepts. ``"minimal"`` used to appear
# here and is a 400 on that family ("Supported values are: 'none', 'low',
# 'medium', 'high', 'xhigh', and 'max'"), so selecting it broke every call.
REASONING_EFFORT_LEVELS: tuple[str, ...] = (
    "default", "none", "low", "medium", "high", "xhigh", "max",
)
DEFAULT_REASONING_EFFORT = "default"

# --- Deployment-wide reasoning pin ------------------------------------------
#
# Measured on MIRA's own personas, reasoning did not improve answer quality:
# within-turn work is light, and the across-turn gains came from the personas'
# scratchpad, not from model thinking. So the control is withdrawn from the
# manager UI and every call forces effort off, which is cheaper and faster.
#
# The whole config-driven path below stays intact and tested — flip this flag to
# True and re-render the selector in SystemConfigView to bring the control back.
# While it is False the ``llm_reasoning_effort`` config row is ignored entirely,
# so a stale value saved before the withdrawal cannot leave reasoning on.
REASONING_EFFORT_ENABLED = False
# Sent verbatim as the effort while the control is pinned. "none" is a real
# level on gpt-5.6 and works alongside function tools on the Responses API
# (unlike Chat Completions, where it conflicts with tools).
PINNED_REASONING_EFFORT = "none"


def pinned_reasoning_effort() -> str | None:
    """The forced effort while the reasoning control is off, else ``None``.

    Read through a function (not imported as a constant) so the flag is looked
    up per call and tests can toggle it.
    """
    return None if REASONING_EFFORT_ENABLED else PINNED_REASONING_EFFORT


class LLMProvider(ABC):
    """A single-turn LLM transport.

    Implementations translate an ``LLMRequest`` (MIRA internal format) to their
    API, make exactly one model call, and return an ``LLMResponse``. The MIRA
    policy layer (daily caps, usage recording, the tool-use loop, callbacks)
    lives in ``LLMService`` and is provider-independent.
    """

    name: ClassVar[str]
    display_name: ClassVar[str]
    # Last-resort model when neither the call site nor a tier supplies one; by
    # convention equal to the "balanced" tier.
    default_model: ClassVar[str]
    # Quality tier -> concrete model id. Empty means every tier resolves to
    # ``default_model`` — a minimal plugin need not define tiers.
    MODEL_TIERS: ClassVar[dict[str, str]] = {}
    # Whether ``generate`` actually applies ``LLMRequest.reasoning_effort``.
    # Opt-in: a provider that silently ignores the field leaves this False, and
    # the manager UI then locks its reasoning-effort selector instead of
    # offering a control that does nothing.
    SUPPORTS_REASONING_EFFORT: ClassVar[bool] = False
    # Whether this provider implements the deferred batch API below. Opt-in:
    # call sites check it before queueing, and fall back to a live call when a
    # provider cannot batch.
    SUPPORTS_BATCH: ClassVar[bool] = False

    def model_for_tier(self, tier: str) -> str:
        """Concrete model id for a quality tier on this provider.

        An instance-level exact-model pin (e.g. an env override such as
        ``MIRA_OPENAI_MODEL``) wins over the tier map; otherwise the tier is
        looked up, falling back to ``default_model`` for any tier this provider
        (or a minimal plugin) does not define.
        """
        pin = getattr(self, "_model_pin", None)
        if pin:
            return pin
        return self.MODEL_TIERS.get(tier) or self.default_model

    @classmethod
    def tier_models(cls) -> dict[str, str]:
        """The ``{tier: model}`` map for the manager UI to display.

        Every tier name is present; tiers a provider does not define show
        ``default_model``. Instance-level pins are not reflected here (this is a
        class-level, display-oriented view).
        """
        return {tier: cls.MODEL_TIERS.get(tier, cls.default_model) for tier in MODEL_TIER_NAMES}

    @classmethod
    @abstractmethod
    def is_configured(cls) -> bool:
        """Whether this provider's required env is present (e.g. an API key).

        Checked without instantiating the provider; the manager UI surfaces it
        and ``LLMService`` guards on it before selecting a provider. Reads env
        only — the registry never handles secrets.
        """
        ...

    @classmethod
    @abstractmethod
    def create(cls) -> "LLMProvider":
        """Construct an instance from the environment.

        Only called when ``is_configured()`` is true, so implementations may
        assume their env vars are present.
        """
        ...

    @abstractmethod
    async def generate(
        self,
        request: LLMRequest,
        *,
        on_delta: Callable[[str], Awaitable[None]] | None = None,
    ) -> LLMResponse:
        """Run one turn. When ``on_delta`` is given, stream text deltas through
        it; once a tool call starts in the stream, stop forwarding (the preamble
        already forwarded is left intact for the service to finalize)."""
        ...

    # ---- Optional: deferred batch execution --------------------------------
    #
    # Batch trades latency for cost — providers discount heavily in exchange for
    # a completion window measured in hours. MIRA uses it for background
    # pipelines only; nothing a student waits on may go through here.
    #
    # The two methods are deliberately *not* abstract: a provider without a
    # batch API is a normal, complete provider. Overriding them without setting
    # ``SUPPORTS_BATCH`` leaves them unreachable, since call sites gate on the
    # flag.

    async def submit_batch(self, items: list[BatchRequestItem]) -> str:
        """Queue ``items`` for deferred execution; return a provider batch id.

        The id is persisted by the caller and later handed to ``poll_batch``. It
        must survive a server restart, so it has to be the provider's own id —
        never an in-process handle.
        """
        raise BatchNotSupportedError(
            f"provider {self.name!r} does not implement a batch API"
        )

    async def poll_batch(self, batch_id: str) -> BatchPoll:
        """Report a submitted batch's state, with results once terminal."""
        raise BatchNotSupportedError(
            f"provider {self.name!r} does not implement a batch API"
        )
