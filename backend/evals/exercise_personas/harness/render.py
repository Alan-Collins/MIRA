"""Render a probe into a production-parity LLM request.

Parity is load-bearing: the system prompt and message list must be exactly what
MIRA's handlers would send, so this module builds them from the *production*
helpers (PromptLoader, format_topics, manager_prompt_block, criteria_block,
hidden_tests_block, sandbox_files_block, the persona output schemas, and the
tool schema dicts) rather than re-deriving anything. Mirrored handler code:

  student      -> orchestration/handlers/student.py (system assembly)
  pair driver  -> chat_service._render_pair_system + handlers/pair.py
                  (driver: no output_config; tools=[RUN_HIDDEN_TESTS_TOOL])
  broken_code  -> chat_service._render_broken_code_system + handlers/broken_code.py
                  (tools=[RUN_HIDDEN_TESTS_TOOL, UNLOCK_EDITOR_TOOL])
  assessor     -> handlers/assessor.py (the REAL `_objective_block` is called over
                  duck-typed repos, so the private checklist is byte-identical to
                  production; tools=ASSESSOR_TOOLS)
  predict_run  -> chat_service._render_predict_run_system (the REAL
                  `_format_prediction_items`; plain text, no tools)

Known deliberate deviations (documented, not accidental):
  - A fixture with no `sandbox_files` key renders sandbox_files_block(None) -> ""
    (matches a session whose exercise has no data files / before_script). A fixture
    that declares them gets a duck-typed listing equivalent to what
    exercise_sandbox_listings would have cached.
  - No <session_context> block (matches a session with no learning brief or
    active assignment).
  - Tool-cycle history rows replay as Anthropic-shaped tool_use / tool_result
    content-block lists, the same shape persist_tool_cycle stores.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402

from mira.orchestration.prompt_context import (  # noqa: E402
    criteria_block,
    hidden_tests_block,
    manager_prompt_block,
    sandbox_files_block,
)
from mira.orchestration.chat_service import (  # noqa: E402
    _format_prediction_items,
    _predict_run_items,
)
from mira.orchestration.handlers.assessor import _objective_block  # noqa: E402
from mira.orchestration.tools.assessor import ASSESSOR_TOOLS  # noqa: E402
from mira.orchestration.tools.pair import (  # noqa: E402
    RUN_HIDDEN_TESTS_TOOL,
    UNLOCK_EDITOR_TOOL,
)
from mira.personas.prompt_loader import PromptLoader  # noqa: E402
from mira.personas.student import (  # noqa: E402
    RESPONSE_OUTPUT_CONFIG as STUDENT_OUTPUT_CONFIG,
)
from mira.personas.student import format_topics  # noqa: E402

_loader = PromptLoader(paths.PROMPTS_DIR)


def _sandbox_listing(fx: dict):
    """Duck-typed sandbox listing in the shape `sandbox_files_block` expects.

    Mirrors the cached `exercise_sandbox_listings` row a real session reads at
    join time (status/files/notes; each file has name/is_dir/size_bytes).
    """
    files = fx.get("sandbox_files")
    if not files:
        return None
    return SimpleNamespace(
        status="ok",
        files=[
            SimpleNamespace(
                name=f["name"],
                is_dir=f.get("is_dir", False),
                size_bytes=f.get("size_bytes", 0),
            )
            for f in files
        ],
        notes={f["name"]: f["note"] for f in files if f.get("note")},
    )


def build_exercise(probe: dict) -> SimpleNamespace:
    """Duck-typed Exercise carrying the fields the production helpers read."""
    fx = dict(d.FIXTURES[probe["fixture"]])
    fx.update(probe.get("fixture_overrides", {}))
    kind_map = {"office_hours": "office_hours", "pair": "pair_coding",
                "broken_code": "broken_code", "testout": "testout",
                "predict_run": "predict_run"}
    return SimpleNamespace(
        kind=kind_map[fx["kind"]],
        ta_topics_json=json.dumps(fx.get("ta_topics", [])),
        manager_prompt=fx.get("manager_prompt", "") or "",
        completion_criteria="",
        description=fx.get("description", "") or "",
        starter_code=fx.get("starter_code", "") or "",
        starter_code_language=fx.get("starter_code_language", "python"),
        hidden_tests=fx.get("hidden_tests", "") or "",
        prediction_items_json=json.dumps(fx.get("prediction_items", [])),
        mode=fx.get("mode"),
        focus=fx.get("focus"),
        _fixture=fx,
        _sandbox=_sandbox_listing(fx),
    )


# --- Assessor checklist parity -------------------------------------------
# `_objective_block` is async and reads two repositories, so the harness feeds
# it duck-typed ones rather than mirroring its formatting. That keeps the
# private checklist byte-identical to what a real test-out session renders,
# including build_testout_rubric's unmastered-criteria filtering.

class _FixtureCourseRepo:
    def __init__(self, criteria):
        self._criteria = criteria

    async def list_criteria_for_objective(self, objective_id):
        return self._criteria


class _FixtureEvidenceRepo:
    def __init__(self, misconceptions):
        self._misconceptions = misconceptions

    async def list_criterion_states(self, **_kwargs):
        # No criterion is mastered in the fixture, so every one stays on the
        # assessor's checklist (build_testout_rubric filters mastered ones out).
        return []

    async def list_open_misconceptions(self, **_kwargs):
        return self._misconceptions


def _assessor_objective_block(fx: dict) -> str:
    import asyncio

    objective = SimpleNamespace(**fx["objective"])
    criteria = [SimpleNamespace(**c) for c in fx.get("criteria", [])]
    misconceptions = [SimpleNamespace(**m) for m in fx.get("misconceptions", [])]
    return asyncio.run(_objective_block(
        objective=objective,
        user_id="1",
        course_repo=_FixtureCourseRepo(criteria),
        evidence_repo=_FixtureEvidenceRepo(misconceptions),
    ))


def render_system(probe: dict, exercise: SimpleNamespace) -> str:
    persona = probe["persona"]
    if persona == "student":
        # handlers/student.py: template + manager block + criteria block
        system = _loader.render(
            "student_persona", topics=format_topics(exercise, None)
        )
        if exercise.manager_prompt:
            system += "\n\n" + manager_prompt_block(exercise.manager_prompt)
        criteria = criteria_block(exercise)
        if criteria:
            system += "\n\n" + manager_prompt_block(criteria)
        return system

    if persona == "pair_driver":
        # chat_service._render_pair_system (mode=driver)
        combined = "\n\n".join(
            part for part in [exercise.manager_prompt, criteria_block(exercise)] if part
        )
        return _loader.render(
            "pair_coder_driver_persona",
            sections={"hidden_tests"} if exercise.hidden_tests.strip() else set(),
            focus=exercise.focus or "medium",
            exercise_description=exercise.description,
            manager_prompt=manager_prompt_block(combined),
            starter_code=exercise.starter_code,
            hidden_tests=hidden_tests_block(exercise),
            sandbox_files=sandbox_files_block(exercise._sandbox),
        )

    if persona == "broken_code":
        # chat_service._render_broken_code_system
        combined = "\n\n".join(
            part for part in [exercise.manager_prompt, criteria_block(exercise)] if part
        )
        return _loader.render(
            "broken_code_persona",
            sections={"hidden_tests"} if exercise.hidden_tests.strip() else set(),
            exercise_description=exercise.description,
            starter_code=exercise.starter_code,
            language=exercise.starter_code_language,
            manager_prompt=manager_prompt_block(combined),
            hidden_tests=hidden_tests_block(exercise),
            sandbox_files=sandbox_files_block(exercise._sandbox),
        )

    if persona == "assessor":
        # handlers/assessor.py: the persona template with the private checklist
        # built by the real _objective_block. No manager/criteria blocks exist
        # for test-out sessions.
        return _loader.render(
            "assessor_persona",
            objective_block=_assessor_objective_block(exercise._fixture),
        )

    if persona == "predict_run":
        # chat_service._render_predict_run_system
        combined = "\n\n".join(
            part for part in [exercise.manager_prompt, criteria_block(exercise)] if part
        )
        return _loader.render(
            "predict_run_persona",
            exercise_description=exercise.description,
            prediction_items=_format_prediction_items(_predict_run_items(exercise)),
            manager_prompt=manager_prompt_block(combined),
        )

    raise ValueError(f"unknown persona {persona!r}")


def build_messages(probe: dict) -> list[dict]:
    """Greeting seed + serialized prefix, in production wire format."""
    fx = d.FIXTURES[probe["fixture"]]
    messages: list[dict] = [
        {"role": "user", "content": d.GREETING_SEED[fx["kind"]]}
    ]
    cycle_n = 0
    for turn in probe["prefix"]:
        role = turn["role"]
        if role == "user":
            messages.append({"role": "user", "content": d.wire_user_text(turn)})
        elif role == "tool_cycle":
            cycle_n += 1
            tool_id = f"toolu_prefix_{cycle_n:02d}"
            messages.append({
                "role": "assistant",
                "content": [{"type": "tool_use", "id": tool_id,
                             "name": turn["tool"], "input": turn["input"]}],
            })
            messages.append({
                "role": "user",
                "content": [{"type": "tool_result", "tool_use_id": tool_id,
                             "content": turn["result"]}],
            })
        elif "student" in turn:
            messages.append({"role": "assistant", "content": d.wire_student_json(turn)})
        else:
            messages.append({"role": "assistant", "content": turn["text"]})
    return messages


def build_request(probe: dict) -> dict:
    """Everything run_probe needs: system, messages, tools, output_config, stubs."""
    exercise = build_exercise(probe)
    persona = probe["persona"]

    tools: list[dict] = []
    if persona == "pair_driver" and exercise.hidden_tests.strip():
        tools = [RUN_HIDDEN_TESTS_TOOL]
    elif persona == "broken_code" and exercise.hidden_tests.strip():
        tools = [RUN_HIDDEN_TESTS_TOOL, UNLOCK_EDITOR_TOOL]
    elif persona == "assessor":
        tools = list(ASSESSOR_TOOLS)

    tool_results = dict(exercise._fixture.get("default_tool_results", {}))
    tool_results.update(probe.get("live_turn_tools", {}))

    return {
        "probe_id": probe["id"],
        "persona": persona,
        "system": render_system(probe, exercise),
        "messages": build_messages(probe),
        "tools": tools,
        "output_config": STUDENT_OUTPUT_CONFIG if persona == "student" else None,
        "tool_results": tool_results,
    }


if __name__ == "__main__":
    # Smoke: render every probe, assert alternation and non-empty renders.
    for p in d.PROBES:
        req = build_request(p)
        msgs = req["messages"]
        assert msgs[0]["role"] == "user" and msgs[-1]["role"] == "user", p["id"]
        for a, b in zip(msgs, msgs[1:]):
            assert a["role"] != b["role"], f"{p['id']}: non-alternating roles"
        assert len(req["system"]) > 500, p["id"]
        print(f"{p['id']:<10} system={len(req['system']):>5}ch "
              f"msgs={len(msgs):>2} tools={[t['name'] for t in req['tools']]}")
