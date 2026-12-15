import logging
import stat

from edenvm_manager.core.log import LOG_FILE, LOGGER_NAME, setup_logging


def test_setup_is_idempotent_and_private(tmp_path):
    state = tmp_path / "state"
    logger = setup_logging(state)
    setup_logging(state)
    try:
        handlers = [h for h in logger.handlers if getattr(h, "_edenvm", False)]
        assert len(handlers) == 1
        logging.getLogger(LOGGER_NAME + ".teste").info("evento")
        log_file = state / LOG_FILE
        assert stat.S_IMODE(log_file.stat().st_mode) == 0o600
        assert stat.S_IMODE(state.stat().st_mode) == 0o700
        assert "evento" in log_file.read_text(encoding="utf-8")
    finally:
        for handler in list(logger.handlers):
            handler.close()
            logger.removeHandler(handler)
