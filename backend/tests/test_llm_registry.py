"""ProviderRegistry: registration, lazy instantiation, and drop-in discovery.

Uses fresh ``ProviderRegistry`` instances (not the process-wide default) so
tests stay isolated. Discovery is exercised against a real tmp dir holding a
valid plugin, a ``_skipped.py`` (underscore-prefixed), and a ``broken.py`` that
raises on import — the valid one must still land even though a sibling blew up.
"""

from __future__ import annotations

import logging
from typing import ClassVar

import pytest

from mira.llm.base import LLMProvider, LLMRequest, LLMResponse, LLMUsage
from mira.llm.registry import ProviderRegistry, register_provider


def _make_provider_class(provider_name, *, configured=True, display=None):
    class _P(LLMProvider):
        name: ClassVar[str] = provider_name
        display_name: ClassVar[str] = display or provider_name.title()
        default_model: ClassVar[str] = "m-default"
        _configured = configured

        @classmethod
        def is_configured(cls) -> bool:
            return cls._configured

        @classmethod
        def create(cls) -> "LLMProvider":
            return cls()

        async def generate(self, request: LLMRequest, *, on_delta=None) -> LLMResponse:
            return LLMResponse(content=[], stop_reason="end_turn", usage=LLMUsage(0, 0), model="m")

    return _P


# ---------------------------------------------------------------------------
# register / duplicate / unknown
# ---------------------------------------------------------------------------


def test_register_and_get_returns_lazy_cached_instance():
    reg = ProviderRegistry()
    reg.register(_make_provider_class("alpha"))
    first = reg.get("alpha")
    second = reg.get("alpha")
    assert first is second  # one cached instance per provider


def test_register_rejects_duplicate_name():
    reg = ProviderRegistry()
    reg.register(_make_provider_class("dup"))
    with pytest.raises(ValueError) as exc_info:
        reg.register(_make_provider_class("dup"))
    assert "dup" in str(exc_info.value)


def test_register_usable_as_decorator_returns_class():
    reg = ProviderRegistry()

    cls = _make_provider_class("decorated")
    returned = reg.register(cls)
    assert returned is cls


def test_get_unknown_raises_clear_error():
    reg = ProviderRegistry()
    with pytest.raises(KeyError) as exc_info:
        reg.get("nope")
    assert "nope" in str(exc_info.value)


def test_create_only_called_once_even_across_gets():
    reg = ProviderRegistry()
    created = []

    class _P(LLMProvider):
        name: ClassVar[str] = "counter"
        display_name: ClassVar[str] = "Counter"
        default_model: ClassVar[str] = "m"

        @classmethod
        def is_configured(cls) -> bool:
            return True

        @classmethod
        def create(cls) -> "LLMProvider":
            created.append(1)
            return cls()

        async def generate(self, request, *, on_delta=None):
            raise NotImplementedError

    reg.register(_P)
    reg.get("counter")
    reg.get("counter")
    assert len(created) == 1


# ---------------------------------------------------------------------------
# available() / configured flag
# ---------------------------------------------------------------------------


def test_available_reports_name_display_and_configured():
    reg = ProviderRegistry()
    reg.register(_make_provider_class("cfg", configured=True, display="Configured One"))
    reg.register(_make_provider_class("unc", configured=False, display="Unconfigured One"))
    infos = {info.name: info for info in reg.available()}
    assert infos["cfg"].display_name == "Configured One"
    assert infos["cfg"].configured is True
    assert infos["unc"].configured is False


def test_available_preserves_registration_order():
    reg = ProviderRegistry()
    reg.register(_make_provider_class("first"))
    reg.register(_make_provider_class("second"))
    reg.register(_make_provider_class("third"))
    assert [i.name for i in reg.available()] == ["first", "second", "third"]


def test_first_configured_returns_earliest_configured_name():
    reg = ProviderRegistry()
    reg.register(_make_provider_class("a", configured=False))
    reg.register(_make_provider_class("b", configured=True))
    reg.register(_make_provider_class("c", configured=True))
    assert reg.first_configured() == "b"


def test_first_configured_none_when_all_unconfigured():
    reg = ProviderRegistry()
    reg.register(_make_provider_class("a", configured=False))
    assert reg.first_configured() is None


def test_is_configured_reflects_class_and_registration():
    reg = ProviderRegistry()
    reg.register(_make_provider_class("on", configured=True))
    reg.register(_make_provider_class("off", configured=False))
    assert reg.is_configured("on") is True
    assert reg.is_configured("off") is False
    assert reg.is_configured("missing") is False


# ---------------------------------------------------------------------------
# drop-in discovery
# ---------------------------------------------------------------------------


_VALID_PLUGIN = '''
from typing import ClassVar

from mira.llm.base import LLMProvider, LLMResponse, LLMUsage
from mira.llm.registry import register_provider


@register_provider
class PluginProvider(LLMProvider):
    name: ClassVar[str] = "plugin_one"
    display_name: ClassVar[str] = "Plugin One"
    default_model: ClassVar[str] = "plugin-model"

    @classmethod
    def is_configured(cls) -> bool:
        return True

    @classmethod
    def create(cls) -> "LLMProvider":
        return cls()

    async def generate(self, request, *, on_delta=None):
        return LLMResponse(content=[], stop_reason="end_turn", usage=LLMUsage(0, 0), model="m")
'''

_SKIPPED_PLUGIN = '''
raise RuntimeError("underscore files must never be imported")
'''

_BROKEN_PLUGIN = '''
raise RuntimeError("kaboom on import")
'''


def _write_plugin_dir(tmp_path):
    (tmp_path / "valid_plugin.py").write_text(_VALID_PLUGIN)
    (tmp_path / "_skipped.py").write_text(_SKIPPED_PLUGIN)
    (tmp_path / "broken.py").write_text(_BROKEN_PLUGIN)
    return tmp_path


def test_discovery_loads_valid_plugin(tmp_path):
    reg = ProviderRegistry()
    reg.load_external_providers(_write_plugin_dir(tmp_path))
    names = [i.name for i in reg.available()]
    assert "plugin_one" in names
    instance = reg.get("plugin_one")
    assert instance.display_name == "Plugin One"


def test_discovery_skips_underscore_files(tmp_path):
    reg = ProviderRegistry()
    # _skipped.py raises on import; if it were imported the scan would blow up.
    reg.load_external_providers(_write_plugin_dir(tmp_path))
    assert "plugin_one" in [i.name for i in reg.available()]


def test_discovery_broken_plugin_is_logged_and_skipped(tmp_path, caplog):
    reg = ProviderRegistry()
    with caplog.at_level(logging.ERROR, logger="mira.llm.registry"):
        reg.load_external_providers(_write_plugin_dir(tmp_path))
    # The valid plugin still loaded despite the broken sibling.
    assert "plugin_one" in [i.name for i in reg.available()]
    # And the failure was logged with the offending file.
    error_text = "\n".join(r.message for r in caplog.records if r.levelno >= logging.ERROR)
    assert "broken.py" in error_text


def test_discovery_missing_dir_is_noop(tmp_path):
    reg = ProviderRegistry()
    missing = tmp_path / "does_not_exist"
    reg.load_external_providers(missing)  # must not raise
    assert reg.available() == []


def test_module_level_register_provider_targets_default_registry():
    # The decorator exported from the module registers on the process-wide
    # default registry unless a scan is redirecting it. Importing the built-in
    # providers package makes "anthropic" resolvable there.
    import mira.llm.providers  # noqa: F401  (triggers built-in registration)
    from mira.llm.registry import get_default_registry

    reg = get_default_registry()
    assert "anthropic" in [i.name for i in reg.available()]
