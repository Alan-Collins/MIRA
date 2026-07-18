"""Built-in LLM providers. The only place a vendor SDK may be imported.

Importing this package registers every built-in provider on the process-wide
default registry (each class carries an ``@register_provider`` decorator). Keep
registration explicit — list each provider module here; no directory magic.
"""

from .anthropic import AnthropicProvider
from .openai import OpenAIProvider
from .openai_responses import OpenAIResponsesProvider

__all__ = ["AnthropicProvider", "OpenAIProvider", "OpenAIResponsesProvider"]
