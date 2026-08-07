"""Predict-then-run exercise type: registry, deterministic gate, state, flow.

The student commits a written prediction per snippet ([PREDICTION item-N] chat
message) before the server unlocks Run for that item and the runner reveals the
real output. Ordering is a structural guarantee enforced server-side, not by the
persona.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock

from mira.auth.models import UserRef
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry, kind_for_conv_id
from mira.storage.exercise_repository import Exercise
from mira.ws.connection_manager import ConnectionManager

from .test_broken_code_exercise import FakeRepo, FakeRunner, FakeWS, FakeExerciseRepo

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"

ITEMS = [
    {"item_uid": "i1", "language": "python", "code": "print(2 + 2)", "question": "What prints?"},
    {"item_uid": "i2", "language": "python", "code": "print([1, 2][3])", "question": ""},
]


def _predict_run_exercise(**overrides) -> Exercise:
    defaults = dict(
        id=21,
        kind="predict_run",
        title="Trace These",
        description="Predict the output of each snippet before running it.",
        manager_prompt=None,
        topics=None,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        prediction_items_json=json.dumps(ITEMS),
    )
    defaults.update(overrides)
    return Exercise(**defaults)


def _make_service(exercise: Exercise, llm=None):
    repo = FakeRepo()
    if llm is None:
        llm = AsyncMock()
        llm.complete = AsyncMock(return_value="Got your prediction — go ahead and run it.")
    conns = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conns,
        exercise_repo=FakeExerciseRepo(exercise),
        evidence_repo=AsyncMock(),
    )
    return service, repo, conns, llm


async def _drain():
    for _ in range(50):
        await asyncio.sleep(0)


async def _join(service, repo, conns, conv_id, exercise, *, seed=True):
    ws = FakeWS()
    conns.register(conv_id, ws)
    await repo.ensure_session(conv_id, "predict_run", user_id=1)
    if seed:
        await repo.append_message(conv_id, "user", "seed", hidden=True)
    await service.on_join(
        conv_id=conv_id, is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=exercise.id,
    )
    return ws


async def _work_through(service, conv_id, uids, *, user=None):
    """Predict → run → Next for each item, i.e. one full pass of the exercise.

    Next is skipped after the final item: there is nothing to advance to, and
    the student stays on the last reveal to finish the discussion.
    """
    user = user or UserRef(id=1, username="alice")
    for i, uid in enumerate(uids):
        await service.on_chat_message(
            conv_id=conv_id, content=f"[PREDICTION item-{uid}] guess", user=user,
        )
        await service.on_run_code(
            conv_id=conv_id, language="python", content="x", user=user,
        )
        if i < len(uids) - 1:
            await service.on_predict_run_next(conv_id=conv_id, user=user)


# ---------------------------------------------------------------------------
# Registry / routing / prompt
# ---------------------------------------------------------------------------


def test_kind_for_conv_id_routes_predict_run():
    assert kind_for_conv_id("predict-run-abc123") == "predict_run"


def test_registry_resolves_predict_run_persona():
    registry = build_default_registry()
    assert registry.resolve("predict-run-x").prompt_template == "predict_run_persona"
    assert registry.resolve_handler("predict-run-x").__class__.__name__ == "PredictRunHandler"


def test_prompt_template_has_placeholders_and_inviolable_rule():
    text = next(PROMPTS_DIR.glob("**/predict_run_persona.md")).read_text(encoding="utf-8")
    for placeholder in ("{exercise_description}", "{prediction_items}", "{manager_prompt}"):
        assert placeholder in text, f"missing placeholder {placeholder}"
    assert "inviolable" in text.lower()


# ---------------------------------------------------------------------------
# on_join: sends items + progress state, fires greeting
# ---------------------------------------------------------------------------


async def test_on_join_sends_predict_run_state_with_first_item_current():
    exercise = _predict_run_exercise()
    service, repo, conns, llm = _make_service(exercise)
    ws = await _join(service, repo, conns, "predict-run-j", exercise)

    states = [m for m in ws.sent if m.get("type") == "predict_run_state"]
    assert states, f"expected predict_run_state, got {ws.sent}"
    state = states[-1]
    assert [it["item_uid"] for it in state["items"]] == ["i1", "i2"]
    assert state["items"][0]["code"] == "print(2 + 2)"
    assert state["current_uid"] == "i1"
    assert state["predicted_uids"] == []
    assert state["ran_uids"] == []
    assert state["complete"] is False


async def test_greeting_fires_for_fresh_predict_run_session():
    exercise = _predict_run_exercise()
    service, repo, conns, llm = _make_service(exercise)
    ws = FakeWS()
    conns.register("predict-run-g", ws)
    await service.on_join(
        conv_id="predict-run-g", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=exercise.id,
    )
    await _drain()
    assert llm.complete.await_count == 1
    chat = [m for m in ws.sent if m.get("type") == "chat_message"]
    assert chat and chat[-1]["sender"] == "Prediction Coach"


# ---------------------------------------------------------------------------
# Deterministic run gate
# ---------------------------------------------------------------------------


async def test_run_rejected_without_prediction():
    exercise = _predict_run_exercise()
    service, repo, conns, llm = _make_service(exercise)
    ws = await _join(service, repo, conns, "predict-run-r", exercise)

    await service.on_run_code(
        conv_id="predict-run-r", language="python", content="anything",
        user=UserRef(id=1, username="alice"),
    )
    assert service._runner.calls == [], "runner must not run before a prediction"
    systems = [m for m in ws.sent if m.get("type") == "system"]
    assert any("prediction" in m["content"].lower() for m in systems)


async def test_prediction_for_wrong_item_rejected():
    exercise = _predict_run_exercise()
    service, repo, conns, llm = _make_service(exercise)
    await _join(service, repo, conns, "predict-run-w", exercise)

    await service.on_chat_message(
        conv_id="predict-run-w", content="[PREDICTION item-i2] jumping ahead",
        user=UserRef(id=1, username="alice"),
    )
    # The out-of-order prediction is neither persisted nor sent to the LLM.
    assert llm.complete.await_count == 0
    stored = await repo.list_messages("predict-run-w")
    assert not any("[PREDICTION item-i2]" in m.content for m in stored)


async def test_prediction_then_run_reveals_without_advancing():
    """The reveal opens the reconciliation beat; it does not end the item.

    Auto-advancing on the run put the next snippet's prediction form on screen
    while the coach was still asking about the one just revealed, so the student
    was invited to move on and to answer a follow-up at the same time. The item
    stays current until the student presses Next.
    """
    exercise = _predict_run_exercise()
    service, repo, conns, llm = _make_service(exercise)
    ws = await _join(service, repo, conns, "predict-run-f", exercise)

    # Predict item 1 → accepted, state shows it predicted, coach acknowledges.
    await service.on_chat_message(
        conv_id="predict-run-f", content="[PREDICTION item-i1] it prints 4",
        user=UserRef(id=1, username="alice"),
    )
    assert llm.complete.await_count == 1
    state = [m for m in ws.sent if m.get("type") == "predict_run_state"][-1]
    assert state["predicted_uids"] == ["i1"]
    assert state["current_uid"] == "i1"

    # Run item 1 → runner runs the STORED snippet (not client code), reveal is
    # persisted, coach dispatched to reconcile — but item 1 is still current.
    await service.on_run_code(
        conv_id="predict-run-f", language="python", content="ignored client code",
        user=UserRef(id=1, username="alice"),
    )
    assert service._runner.calls == [("print(2 + 2)", "python")]
    stored = await repo.list_messages("predict-run-f")
    assert any(m.content.startswith("[RUN OUTPUT item-i1]") for m in stored)
    assert llm.complete.await_count == 2  # ack + reconciliation
    state = [m for m in ws.sent if m.get("type") == "predict_run_state"][-1]
    assert state["ran_uids"] == ["i1"]
    assert state["current_uid"] == "i1"
    assert state["complete"] is False


async def test_next_advances_to_the_following_item():
    exercise = _predict_run_exercise()
    service, repo, conns, llm = _make_service(exercise)
    ws = await _join(service, repo, conns, "predict-run-n", exercise)

    await service.on_chat_message(
        conv_id="predict-run-n", content="[PREDICTION item-i1] it prints 4",
        user=UserRef(id=1, username="alice"),
    )
    await service.on_run_code(
        conv_id="predict-run-n", language="python", content="x",
        user=UserRef(id=1, username="alice"),
    )
    calls_before = llm.complete.await_count

    await service.on_predict_run_next(
        conv_id="predict-run-n", user=UserRef(id=1, username="alice")
    )

    state = [m for m in ws.sent if m.get("type") == "predict_run_state"][-1]
    assert state["current_uid"] == "i2"
    assert state["ran_uids"] == ["i1"]
    # The advance is a transcript marker, so it survives a refresh like the
    # prediction and reveal markers do, and the coach gets a turn to introduce
    # the next snippet.
    stored = await repo.list_messages("predict-run-n")
    assert any(m.content.startswith("[NEXT item-i1]") for m in stored)
    assert llm.complete.await_count == calls_before + 1


async def test_next_rejected_before_the_current_item_is_run():
    exercise = _predict_run_exercise()
    service, repo, conns, llm = _make_service(exercise)
    ws = await _join(service, repo, conns, "predict-run-nb", exercise)

    await service.on_chat_message(
        conv_id="predict-run-nb", content="[PREDICTION item-i1] it prints 4",
        user=UserRef(id=1, username="alice"),
    )
    calls_before = llm.complete.await_count

    await service.on_predict_run_next(
        conv_id="predict-run-nb", user=UserRef(id=1, username="alice")
    )

    state = [m for m in ws.sent if m.get("type") == "predict_run_state"][-1]
    assert state["current_uid"] == "i1"
    stored = await repo.list_messages("predict-run-nb")
    assert not any(m.content.startswith("[NEXT item-") for m in stored)
    assert llm.complete.await_count == calls_before
    systems = [m for m in ws.sent if m.get("type") == "system"]
    assert any("run" in m["content"].lower() for m in systems)


async def test_next_on_the_last_item_does_not_advance_past_the_end():
    exercise = _predict_run_exercise()
    service, repo, conns, llm = _make_service(exercise)
    ws = await _join(service, repo, conns, "predict-run-nl", exercise)

    await _work_through(service, "predict-run-nl", ["i1", "i2"])
    calls_before = llm.complete.await_count

    await service.on_predict_run_next(
        conv_id="predict-run-nl", user=UserRef(id=1, username="alice")
    )

    state = [m for m in ws.sent if m.get("type") == "predict_run_state"][-1]
    assert state["current_uid"] == "i2"
    assert state["complete"] is True
    assert llm.complete.await_count == calls_before


async def test_rerunning_a_revealed_item_is_rejected():
    exercise = _predict_run_exercise()
    service, repo, conns, llm = _make_service(exercise)
    ws = await _join(service, repo, conns, "predict-run-rr", exercise)

    await service.on_chat_message(
        conv_id="predict-run-rr", content="[PREDICTION item-i1] it prints 4",
        user=UserRef(id=1, username="alice"),
    )
    await service.on_run_code(
        conv_id="predict-run-rr", language="python", content="x",
        user=UserRef(id=1, username="alice"),
    )
    calls_before = len(service._runner.calls)

    await service.on_run_code(
        conv_id="predict-run-rr", language="python", content="x",
        user=UserRef(id=1, username="alice"),
    )
    assert len(service._runner.calls) == calls_before


async def test_run_forwards_per_item_before_script():
    items = [
        {"item_uid": "i1", "language": "python", "code": "print(open('in.txt').read())",
         "question": "", "before_script": "echo seed > in.txt"},
        {"item_uid": "i2", "language": "python", "code": "print(1)", "question": ""},
    ]
    exercise = _predict_run_exercise(prediction_items_json=json.dumps(items))
    service, repo, conns, llm = _make_service(exercise)
    await _join(service, repo, conns, "predict-run-bs", exercise)

    # Item 1 carries a setup script → forwarded to the runner as before_script.
    await service.on_chat_message(
        conv_id="predict-run-bs", content="[PREDICTION item-i1] seed",
        user=UserRef(id=1, username="alice"),
    )
    await service.on_run_code(
        conv_id="predict-run-bs", language="python", content="x",
        user=UserRef(id=1, username="alice"),
    )
    assert service._runner.kwargs[-1].get("before_script") == "echo seed > in.txt"

    # Item 2 has no setup script → no before_script passed for its run.
    await service.on_predict_run_next(
        conv_id="predict-run-bs", user=UserRef(id=1, username="alice"),
    )
    await service.on_chat_message(
        conv_id="predict-run-bs", content="[PREDICTION item-i2] one",
        user=UserRef(id=1, username="alice"),
    )
    await service.on_run_code(
        conv_id="predict-run-bs", language="python", content="x",
        user=UserRef(id=1, username="alice"),
    )
    assert "before_script" not in service._runner.kwargs[-1]


async def test_completion_after_all_items_run():
    exercise = _predict_run_exercise()
    service, repo, conns, llm = _make_service(exercise)
    ws = await _join(service, repo, conns, "predict-run-c", exercise)

    await _work_through(service, "predict-run-c", ["i1", "i2"])

    state = [m for m in ws.sent if m.get("type") == "predict_run_state"][-1]
    assert state["ran_uids"] == ["i1", "i2"]
    # The last item stays current after its reveal so the closing discussion has
    # somewhere to happen; completion is "every item run", not "nothing left".
    assert state["current_uid"] == "i2"
    assert state["complete"] is True

    # Running again after completion is rejected.
    calls_before = len(service._runner.calls)
    await service.on_run_code(
        conv_id="predict-run-c", language="python", content="x",
        user=UserRef(id=1, username="alice"),
    )
    assert len(service._runner.calls) == calls_before
