"""Provider registry + drop-in plugin discovery.

Holds ``LLMProvider`` *classes* by ``name`` and instantiates them lazily (one
cached instance per provider, built from env via ``cls.create()``). Built-in
providers register on import of :mod:`mira.llm.providers`; deployment operators
drop extra ``*.py`` files into ``MIRA_LLM_PROVIDER_DIR`` and each registers
itself at startup.

The module exposes a process-wide default registry plus a ``register_provider``
decorator that targets it. During a discovery scan the target is redirected to
the scanning registry (via a stack), so tests can discover into a fresh,
isolated ``ProviderRegistry`` while plugin files still write the ordinary
``@register_provider`` decorator.
"""

from __future__ import annotations

import importlib.util
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .base import LLMProvider

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProviderInfo:
    """What the manager UI needs to list a provider without touching secrets."""

    name: str
    display_name: str
    configured: bool
    # {tier: concrete model id} for the manager's model-quality selector.
    tiers: dict[str, str] = field(default_factory=dict)
    # Whether this provider applies the deployment-wide reasoning effort; the
    # manager UI locks its selector when False.
    supports_reasoning_effort: bool = False
    # Whether this provider has a batch API. The deferred-summaries toggle is
    # inert without one, so the manager UI disables it rather than offering a
    # switch that silently changes nothing.
    supports_batch: bool = False


class ProviderRegistry:
    """Registration order is preserved; ``get`` builds and caches one instance."""

    def __init__(self) -> None:
        self._classes: dict[str, type["LLMProvider"]] = {}
        self._instances: dict[str, "LLMProvider"] = {}

    def register(self, cls: type["LLMProvider"]) -> type["LLMProvider"]:
        """Register a provider class; usable as a decorator. Rejects duplicates."""
        name = cls.name
        if name in self._classes:
            raise ValueError(
                f"LLM provider name {name!r} is already registered "
                f"(by {self._classes[name].__name__}); names must be unique."
            )
        self._classes[name] = cls
        return cls

    def get(self, name: str) -> "LLMProvider":
        """Return the lazily-built, cached instance for ``name``.

        Raises ``KeyError`` for an unknown name. ``create()`` is only invoked
        once per provider; callers should check ``is_configured`` first, since a
        provider's ``create()`` may assume its env is present.
        """
        if name not in self._classes:
            raise KeyError(
                f"unknown LLM provider {name!r}; registered: "
                f"{sorted(self._classes)}"
            )
        if name not in self._instances:
            self._instances[name] = self._classes[name].create()
        return self._instances[name]

    def available(self) -> list[ProviderInfo]:
        """List every registered provider with its configured flag, in order."""
        return [
            ProviderInfo(
                cls.name,
                cls.display_name,
                cls.is_configured(),
                cls.tier_models(),
                cls.SUPPORTS_REASONING_EFFORT,
                cls.SUPPORTS_BATCH,
            )
            for cls in self._classes.values()
        ]

    def is_registered(self, name: str) -> bool:
        return name in self._classes

    def is_configured(self, name: str) -> bool:
        cls = self._classes.get(name)
        return cls is not None and cls.is_configured()

    def first_configured(self) -> str | None:
        """Name of the earliest-registered configured provider, or ``None``."""
        for cls in self._classes.values():
            if cls.is_configured():
                return cls.name
        return None

    def load_external_providers(self, directory: Path) -> None:
        """Import every non-underscore ``*.py`` under ``directory``.

        Each module is expected to call ``register_provider`` at import time.
        A missing directory is a no-op. A module that raises on import is logged
        (with traceback) and skipped — one broken plugin must never prevent the
        rest, or the server, from starting.
        """
        directory = Path(directory)
        if not directory.is_dir():
            logger.info("LLM provider dir %s absent — no external providers", directory)
            return
        _REGISTRY_STACK.append(self)
        try:
            for path in sorted(directory.glob("*.py")):
                if path.name.startswith("_"):
                    continue
                before = set(self._classes)
                try:
                    self._import_plugin_file(path)
                except Exception:  # noqa: BLE001 — one bad plugin must not kill startup
                    logger.error(
                        "failed to load LLM provider plugin %s — skipping", path,
                        exc_info=True,
                    )
                    continue
                for new_name in [n for n in self._classes if n not in before]:
                    logger.info("loaded LLM provider %r from %s", new_name, path.name)
        finally:
            _REGISTRY_STACK.pop()

    @staticmethod
    def _import_plugin_file(path: Path) -> None:
        module_name = f"mira_llm_plugin_{path.stem}"
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise ImportError(f"could not build import spec for {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)


# --- Process-wide default registry + redirectable decorator -----------------

_DEFAULT_REGISTRY = ProviderRegistry()

# When a scan is running, register_provider targets the scanning registry so a
# plugin's plain ``@register_provider`` lands in the right place (and tests can
# discover into an isolated registry). Empty ⇒ target the default.
_REGISTRY_STACK: list[ProviderRegistry] = []


def register_provider(cls: type["LLMProvider"]) -> type["LLMProvider"]:
    """Decorator: register a provider on the active (or default) registry."""
    target = _REGISTRY_STACK[-1] if _REGISTRY_STACK else _DEFAULT_REGISTRY
    return target.register(cls)


def get_default_registry() -> ProviderRegistry:
    """Return the process-wide registry, ensuring built-ins are registered.

    The import is deferred to here (not module scope) to avoid a cycle:
    ``mira.llm.providers`` imports this module for ``register_provider``.
    """
    import mira.llm.providers  # noqa: F401  (side effect: registers built-ins)

    return _DEFAULT_REGISTRY
