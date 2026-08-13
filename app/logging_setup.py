"""Single-file logging for the whole app.

All logs go to one file ``{settings.logs_dir}/bot.log`` (append mode, never
deleted) plus the console. Call ``setup_logging()`` once at startup; it is
idempotent and re-adds the handlers if something (e.g. Alembic's ``fileConfig``)
clobbered them.
"""

import logging
from pathlib import Path

from app.config import settings

LOG_FILE = "bot.log"


def setup_logging(level: int = logging.INFO) -> None:
    """Ensure the root logger has the file + console handlers (idempotent)."""
    root = logging.getLogger()
    root.setLevel(level)

    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")

    if not any(isinstance(h, logging.FileHandler) for h in root.handlers):
        log_dir = Path(settings.logs_dir)
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_dir / LOG_FILE, encoding="utf-8", mode="a")
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)

    if not any(isinstance(h, logging.StreamHandler) for h in root.handlers):
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        root.addHandler(console)

    # Re-enable every logger - something (e.g. Alembic's fileConfig) may have
    # disabled them.
    for name in logging.root.manager.loggerDict:
        logging.getLogger(name).disabled = False

    # Silence noisy third-party loggers.
    for name in ("alembic", "httpx"):
        logging.getLogger(name).setLevel(logging.WARNING)
