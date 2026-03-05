"""Logger for Codex CLI outputs (stdout, stderr) for debugging and audit."""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Optional


def _get_log_path() -> Path:
    """Resolve absolute path for log file (relative to cwd when app runs)."""
    return Path.cwd() / "logs" / "codex_output.log"


def _setup_logger() -> logging.Logger:
    """Create and configure the codex_output logger."""
    logger = logging.getLogger("codex_output")
    if logger.handlers:
        return logger

    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logger.setLevel(level)
    logger.propagate = False

    log_path = _get_log_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(message)s"
    )

    file_handler = RotatingFileHandler(
        str(log_path),
        maxBytes=10 * 1024 * 1024,  # 10MB
        backupCount=5,
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    return logger


class OutputLogger:
    """Logs Codex CLI request/response and outputs for debugging and audit."""

    def __init__(self, logger: Optional[logging.Logger] = None):
        """Initialize with optional logger for dependency injection."""
        self._logger = logger or _setup_logger()

    def log_request(
        self,
        session_id: Optional[str],
        thread_id: Optional[str],
        prompt: str,
        is_resume: bool,
        model: Optional[str] = None,
    ) -> None:
        """Log the start of a Codex request."""
        mode = "resume" if is_resume else "new"
        self._logger.info(
            "Codex request | session=%s | thread=%s | mode=%s | model=%s | prompt_len=%d",
            session_id or "n/a",
            thread_id or "n/a",
            mode,
            model or "default",
            len(prompt),
        )
        if prompt.strip():
            self._logger.debug("Prompt preview: %s...", prompt[:200].replace("\n", " "))

    def log_response(
        self,
        session_id: Optional[str],
        thread_id: Optional[str],
        stdout: str,
        stderr: str,
        return_code: int,
        duration_ms: Optional[float] = None,
        model: Optional[str] = None,
    ) -> None:
        """Log the completion of a Codex request with full stdout/stderr."""
        duration_str = f"{duration_ms:.0f}ms" if duration_ms is not None else "n/a"
        self._logger.info(
            "Codex response | session=%s | thread=%s | model=%s | return_code=%d | duration=%s | stdout_len=%d | stderr_len=%d",
            session_id or "n/a",
            thread_id or "n/a",
            model or "default",
            return_code,
            duration_str,
            len(stdout),
            len(stderr),
        )
        if stdout.strip():
            self._logger.info("Codex stdout:\n%s", stdout)
        if stderr.strip():
            self._logger.warning("Codex stderr:\n%s", stderr)

    def log_event(
        self,
        session_id: Optional[str],
        event_type: str,
        event_data: Any,
    ) -> None:
        """Log a Codex JSON event."""
        self._logger.info(
            "Codex event | session=%s | type=%s | data=%s",
            session_id or "n/a",
            event_type,
            event_data,
        )
