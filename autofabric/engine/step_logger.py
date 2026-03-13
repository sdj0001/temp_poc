"""
StepLoggerAdapter: implements tools.LoggerInterface by appending to store.append_step_log.

The engine injects this as context.logger when running tools, so tool log lines
are persisted to the step's logs/ directory and the UI can read them via the store.
"""
from __future__ import annotations

from typing import Any

from .store_adapter import StoreAdapter


class StepLoggerAdapter:
    """Logger that writes each message to store.append_step_log (step logs/run.log)."""

    def __init__(self, store: StoreAdapter, log_filename: str = "run.log"):
        self._store = store
        self._log_filename = log_filename

    def _log(self, level: str, msg: str, *args: Any, **kwargs: Any) -> None:
        try:
            formatted = msg % args if args else msg
            if kwargs:
                formatted += " " + str(kwargs)
            line = f"[{level}] {formatted}"
            self._store.append_step_log(line, self._log_filename)
        except Exception:
            pass

    def debug(self, msg: str, *args: Any, **kwargs: Any) -> None:
        self._log("DEBUG", msg, *args, **kwargs)

    def info(self, msg: str, *args: Any, **kwargs: Any) -> None:
        self._log("INFO", msg, *args, **kwargs)

    def warning(self, msg: str, *args: Any, **kwargs: Any) -> None:
        self._log("WARNING", msg, *args, **kwargs)

    def error(self, msg: str, *args: Any, **kwargs: Any) -> None:
        self._log("ERROR", msg, *args, **kwargs)
