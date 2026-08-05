"""Image selection in the code playground.

The playground has no exercise, so the image comes from the client. That makes
it the one path where a client-supplied image reaches the runner — it must be
validated against the image table and never passed through as a raw string.
"""

from __future__ import annotations

import pytest

from mira.orchestration.chat_service import ChatService


class RecordingRunner:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def run(self, script, language, args="", **kwargs):
        from mira.execution.types import RunResult
        self.calls.append({"language": language, **kwargs})
        return RunResult(stdout="ok\n", stderr="", exit_code=0)


@pytest.fixture
async def store(tmp_path):
    from mira.storage.sqlite import SqliteRepository
    store = SqliteRepository(tmp_path / "t.db")
    await store.connect()
    yield store
    await store.close()


@pytest.fixture
async def image_repo(store):
    from mira.storage.runner_image_repository import RunnerImageRepository
    return RunnerImageRepository(store._conn)


async def _ready(image_repo, slug="pandas-lab"):
    img = await image_repo.create(slug=slug, title=slug, dockerfile="FROM x\n")
    await image_repo.mark_ready(img.id, digest="sha256:a", size_bytes=1, build_log="")
    return await image_repo.get(img.id)


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------

async def test_a_ready_slug_resolves_to_its_tag(image_repo):
    await _ready(image_repo)
    opts = await ChatService.resolve_playground_image(image_repo, "pandas-lab")
    assert opts["image"] == "mira-runner-pandas-lab:1"


async def test_no_slug_resolves_to_the_default(image_repo):
    assert await ChatService.resolve_playground_image(image_repo, None) == {}


async def test_an_unknown_slug_falls_back_to_the_default(image_repo):
    """A stale picker selection must run somewhere, not fail the request."""
    assert await ChatService.resolve_playground_image(image_repo, "nope") == {}


async def test_an_unbuilt_slug_falls_back_to_the_default(image_repo):
    await image_repo.create(slug="draft", title="D", dockerfile="FROM x\n")
    assert await ChatService.resolve_playground_image(image_repo, "draft") == {}


async def test_a_raw_image_reference_is_never_passed_through(image_repo):
    """The slug is looked up, never used as a tag — no arbitrary image can run."""
    for hostile in ("alpine:latest", "evil/backdoor:1", "mira-runner:1"):
        assert await ChatService.resolve_playground_image(image_repo, hostile) == {}


async def test_the_images_memory_floor_is_applied(image_repo):
    img = await image_repo.create(slug="big", title="Big", dockerfile="FROM x\n")
    await image_repo.update(img.id, default_mem_limit_mb=512)
    await image_repo.mark_ready(img.id, digest="sha256:a", size_bytes=1, build_log="")
    opts = await ChatService.resolve_playground_image(image_repo, "big")
    assert opts["mem_limit_mb"] == 512


async def test_resolution_is_a_no_op_without_a_repo():
    assert await ChatService.resolve_playground_image(None, "pandas-lab") == {}


# ---------------------------------------------------------------------------
# Protocol
# ---------------------------------------------------------------------------

def test_run_code_accepts_an_image_slug():
    from mira.ws.protocol import CLIENT_MESSAGE

    msg = CLIENT_MESSAGE.validate_python(
        {
            "type": "run_code",
            "conv_id": "playground-1",
            "code": {
                "language": "python",
                "content": "print(1)",
                "args": "",
                "image_slug": "pandas-lab",
            },
        }
    )
    assert msg.code.image_slug == "pandas-lab"


def test_run_code_without_an_image_slug_still_parses():
    from mira.ws.protocol import CLIENT_MESSAGE

    msg = CLIENT_MESSAGE.validate_python(
        {
            "type": "run_code",
            "conv_id": "pair-1",
            "code": {"language": "python", "content": "print(1)", "args": ""},
        }
    )
    assert msg.code.image_slug is None


def test_an_overlong_image_slug_is_rejected():
    import pydantic
    from mira.ws.protocol import CLIENT_MESSAGE

    with pytest.raises(pydantic.ValidationError):
        CLIENT_MESSAGE.validate_python(
            {
                "type": "run_code",
                "conv_id": "playground-1",
                "code": {
                    "language": "python",
                    "content": "print(1)",
                    "args": "",
                    "image_slug": "x" * 500,
                },
            }
        )
