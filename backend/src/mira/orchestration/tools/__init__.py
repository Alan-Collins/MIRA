"""Per-domain conversation tool schemas and executors.

Each module owns the tool-schema dict constants for one persona domain next to
the executor class that runs them. Executors take the repos/services they use as
constructor args (never ``ChatService``); per-conversation context is passed in
explicitly. ``ChatService`` wires an executor per dispatch and hands its
``execute`` coroutine to ``AnthropicClient.complete_with_tools``.
"""
