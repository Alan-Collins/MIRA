import logging
import logging.handlers

from mira.logging_setup import configure_logging


def test_log_file_creates_file(tmp_path):
    log_path = tmp_path / "mira.log"
    root = logging.getLogger()
    root.handlers.clear()

    configure_logging("INFO", str(log_path))
    logging.getLogger("test").info("hello from test")

    assert log_path.exists()
    assert "hello from test" in log_path.read_text()


def test_no_log_file_when_not_set():
    root = logging.getLogger()
    root.handlers.clear()

    configure_logging("INFO", log_file=None)

    file_handlers = [h for h in root.handlers if isinstance(h, logging.FileHandler)]
    assert file_handlers == []
