from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from config.settings import settings

_CONFIGURED = False


def setup_logging() -> None:
    """Configure console + rotating file logging once per process."""
    global _CONFIGURED
    if _CONFIGURED:
        return
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(getattr(logging, settings.log_level, logging.INFO))
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    file_handler = RotatingFileHandler(
        settings.log_dir / "app.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    root.addHandler(console)
    root.addHandler(file_handler)
    _CONFIGURED = True
