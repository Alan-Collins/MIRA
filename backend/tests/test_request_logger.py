"""Issue 5: optional full LLM request/response trace logging."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import mira.config as config
from mira.llm import request_logger
from mira.llm.base import LLMResponse, LLMUsage


class FakeResp:
    def model_dump(self, mode=None):
        return {
            "model": "claude-sonnet-4-6",
            "stop_reason": "end_turn",
            "content": [{"type": "text", "text": "hello"}],
            "usage": {"input_tokens": 10, "output_tokens": 3},
        }


@pytest.fixture(autouse=True)
def _reset_caches():
    config.get_settings.cache_clear()
    request_logger.reset_writer_cache()
    yield
    config.get_settings.cache_clear()
    request_logger.reset_writer_cache()


def _enable(monkeypatch, tmp_path: Path, **extra):
    monkeypatch.setenv("MIRA_LLM_TRACE_ENABLED", "true")
    monkeypatch.setenv("MIRA_LLM_TRACE_DIR", str(tmp_path / "traces"))
    for k, v in extra.items():
        monkeypatch.setenv(k, str(v))
    config.get_settings.cache_clear()
    request_logger.reset_writer_cache()


def test_trace_writes_request_and_response(monkeypatch, tmp_path: Path):
    _enable(monkeypatch, tmp_path)
    params = {
        "model": "claude-sonnet-4-6", "max_tokens": 100,
        "system": "you are a tutor", "messages": [{"role": "user", "content": "hi"}],
        "tools": [{"name": "t"}], "output_config": {"format": {}},
    }
    request_logger.trace_llm_call(
        label="student", user_id=7, model="claude-sonnet-4-6",
        params=params, response=FakeResp(),
    )
    trace_file = tmp_path / "traces" / "llm_trace.jsonl"
    assert trace_file.exists()
    rec = json.loads(trace_file.read_text().strip())
    assert rec["label"] == "student"
    assert rec["user_id"] == 7
    assert rec["request"]["system"] == "you are a tutor"
    assert rec["request"]["messages"] == [{"role": "user", "content": "hi"}]
    assert rec["response"]["stop_reason"] == "end_turn"


def test_trace_serialises_llm_response_dataclass(monkeypatch, tmp_path: Path):
    """An LLMResponse (dict blocks, no model_dump) serialises via dataclass asdict
    rather than silently degrading."""
    _enable(monkeypatch, tmp_path)
    response = LLMResponse(
        content=[{"type": "text", "text": "hi"}],
        stop_reason="end_turn",
        usage=LLMUsage(input_tokens=10, output_tokens=3),
        model="claude-test",
    )
    request_logger.trace_llm_call(
        label="student", user_id=7, model="claude-test",
        params={"messages": [{"role": "user", "content": "hi"}]}, response=response,
    )
    rec = json.loads((tmp_path / "traces" / "llm_trace.jsonl").read_text().strip())
    assert rec["response"]["stop_reason"] == "end_turn"
    assert rec["response"]["content"] == [{"type": "text", "text": "hi"}]
    assert rec["response"]["usage"] == {
        "input_tokens": 10, "output_tokens": 3,
        "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0,
        "reasoning_tokens": 0,
    }
    assert rec["response"]["model"] == "claude-test"


def test_trace_noop_when_disabled(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("MIRA_LLM_TRACE_ENABLED", "false")
    monkeypatch.setenv("MIRA_LLM_TRACE_DIR", str(tmp_path / "traces"))
    config.get_settings.cache_clear()
    request_logger.reset_writer_cache()

    request_logger.trace_llm_call(
        label="x", user_id=1, model="m", params={"messages": []}, response=FakeResp(),
    )
    assert not (tmp_path / "traces").exists()


def test_trace_rotates_past_max_bytes(monkeypatch, tmp_path: Path):
    _enable(monkeypatch, tmp_path, MIRA_LLM_TRACE_MAX_BYTES=500, MIRA_LLM_TRACE_MAX_FILES=3)
    big = {"messages": [{"role": "user", "content": "Z" * 400}]}
    for _ in range(6):
        request_logger.trace_llm_call(
            label="x", user_id=1, model="m", params=big, response=FakeResp(),
        )
    files = list((tmp_path / "traces").glob("llm_trace.jsonl*"))
    # Rotation produced at least one backup, and stays within the file cap.
    assert any(f.name != "llm_trace.jsonl" for f in files)
    assert len(files) <= 1 + 3  # current + max_files backups
