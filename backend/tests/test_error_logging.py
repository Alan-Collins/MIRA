"""Unhandled request errors reach MIRA's own log, not only uvicorn's stderr.

Uvicorn reports them on ``uvicorn.error``, which does not propagate to the root
logger that carries MIRA's log file, so a 500 left a traceback in the systemd
journal and nothing in mira.log.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient

from mira.server import install_error_logging


def test_unhandled_route_error_is_logged_with_traceback_and_request(caplog) -> None:
    app = FastAPI()
    install_error_logging(app)

    @app.put("/things/{thing_id}")
    async def boom(thing_id: int) -> None:
        raise RuntimeError("NOT NULL constraint failed")

    with caplog.at_level(logging.ERROR, logger="mira"):
        resp = TestClient(app, raise_server_exceptions=False).put("/things/7")

    assert resp.status_code == 500
    [record] = [r for r in caplog.records if r.name.startswith("mira")]
    assert "PUT /things/7" in record.getMessage()
    assert record.exc_info is not None
    assert "NOT NULL constraint failed" in str(record.exc_info[1])
