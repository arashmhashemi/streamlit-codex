"""Codex CLI client for running Codex and parsing JSON events."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Callable, Optional

from .output_logger import OutputLogger
from .session import SessionManager

TIMEOUT_SECONDS = 300
GENERIC_SYSTEM_PROMPT = """You are a helpful AI assistant. Answer the user's questions clearly and concisely.
You can use the terminal and run commands if needed to help answer questions.
Be thorough but focused."""


class CodexClientError(RuntimeError):
    """Raised when Codex CLI execution fails."""


class CodexClient:
    """Runs Codex CLI, parses JSON events, streams to UI, coordinates session and logging."""

    def __init__(
        self,
        session_manager: Optional[SessionManager] = None,
        output_logger: Optional[OutputLogger] = None,
    ):
        """Initialize with optional dependencies for injection."""
        self._session = session_manager or SessionManager()
        self._output_logger = output_logger or OutputLogger()

    def _verify_codex_available(self) -> None:
        """Verify Codex CLI is installed and in PATH."""
        try:
            result = subprocess.run(
                ["codex", "--version"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode != 0:
                raise CodexClientError(
                    "Codex CLI may not be properly installed. "
                    "Visit https://github.com/openai/codex for installation."
                )
        except FileNotFoundError:
            raise CodexClientError(
                "Codex CLI not found in PATH. "
                "Please install it first: https://github.com/openai/codex"
            )
        except subprocess.TimeoutExpired:
            raise CodexClientError("Codex CLI is not responding. Check your installation.")

    def _format_prompt(self, prompt: str) -> str:
        """Format prompt for new Codex session (system instructions + user message)."""
        return f"{GENERIC_SYSTEM_PROMPT}\n\n[USER]\n{prompt.strip()}"

    def _extract_thread_id(self, json_line: str) -> Optional[str]:
        """Extract thread_id from thread.started event."""
        try:
            event = json.loads(json_line)
            if event.get("type") == "thread.started":
                return event.get("thread_id")
        except json.JSONDecodeError:
            pass
        return None

    def _cleanup_old_session(self) -> None:
        """Remove previous session temp dir if it exists."""
        thread_id, temp_dir = self._session.get_session()
        if temp_dir and os.path.exists(temp_dir):
            try:
                shutil.rmtree(temp_dir)
            except OSError:
                pass
        self._session.clear_session()

    def generate(
        self,
        prompt: str,
        stream_callback: Optional[Callable[[str], None]] = None,
        session_id: Optional[str] = None,
    ) -> str:
        """Generate a response using Codex CLI.

        Codex maintains conversation state via thread_id, so only the current
        prompt is sent (no chat history needed).

        Args:
            prompt: The user's current message.
            stream_callback: Optional callback(text) for streaming output.
            session_id: Optional Streamlit session ID for logging.

        Returns:
            Accumulated agent message text.

        Raises:
            CodexClientError: If Codex CLI fails or is not available.
        """
        self._verify_codex_available()

        has_session = self._session.has_active_session()
        thread_id, existing_temp_dir = self._session.get_session()
        temp_dir: Optional[str] = None
        is_new_session = False
        extracted_thread_id: Optional[str] = None
        output_content = ""
        stderr_lines: list[str] = []
        start_time = time.monotonic()
        process: Optional[subprocess.Popen] = None
        model: Optional[str] = None

        try:
            if has_session and existing_temp_dir and os.path.exists(existing_temp_dir) and thread_id:
                # Resume existing session - Codex has full history, send only new prompt
                temp_dir = existing_temp_dir
                codex_prompt = prompt.strip()
                cmd = [
                    "codex",
                    "-c", 'model_reasoning_effort="low"',
                    "-c", 'sandbox_mode="danger-full-access"',
                    "-c", "features.streamable_shell=true",
                    "exec",
                    "--json",
                    "resume",
                    thread_id,
                ]
                model = os.getenv("CODEX_MODEL")
                if model:
                    cmd.extend(["--model", model])
                cmd.append(codex_prompt)

                self._output_logger.log_request(
                    session_id, thread_id, codex_prompt, is_resume=True, model=model
                )
            else:
                # New session
                is_new_session = True
                if has_session:
                    self._cleanup_old_session()

                temp_dir = tempfile.mkdtemp(prefix="codex_")
                try:
                    subprocess.run(
                        ["git", "init"],
                        cwd=temp_dir,
                        check=True,
                        capture_output=True,
                    )
                except (subprocess.CalledProcessError, FileNotFoundError):
                    pass

                codex_prompt = self._format_prompt(prompt)
                cmd = ["codex", "exec", "--json", "--yolo", "--skip-git-repo-check"]
                model = os.getenv("CODEX_MODEL")
                if model:
                    cmd.extend(["--model", model])
                cmd.append(codex_prompt)

                self._output_logger.log_request(
                    session_id, None, codex_prompt, is_resume=False, model=model
                )

            env = os.environ.copy()
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                cwd=temp_dir,
                env=env,
            )

            def read_stderr():
                try:
                    for line in process.stderr:
                        stderr_lines.append(line)
                except Exception:
                    pass

            stderr_thread = threading.Thread(target=read_stderr, daemon=True)
            stderr_thread.start()

            for line in process.stdout:
                if not line.strip():
                    continue
                try:
                    event = json.loads(line)
                    event_type = event.get("type", "")
                    self._output_logger.log_event(session_id, event_type, event)

                    if is_new_session and extracted_thread_id is None:
                        tid = self._extract_thread_id(line)
                        if tid:
                            extracted_thread_id = tid
                            self._session.set_session(tid, temp_dir)

                    if event_type == "item.completed":
                        item = event.get("item", {})
                        item_type = item.get("type", "")
                        if item_type == "agent_message":
                            text = item.get("text", "")
                            if text:
                                output_content += text + "\n"
                                if stream_callback:
                                    try:
                                        stream_callback(text + "\n")
                                    except Exception:
                                        pass
                        elif item_type == "reasoning" and stream_callback:
                            text = item.get("text", "")
                            if text:
                                try:
                                    stream_callback(text + "\n")
                                except Exception:
                                    pass
                        elif item_type == "command_execution" and stream_callback:
                            cmd_str = item.get("command", "")
                            try:
                                stream_callback(f"[Executing: {cmd_str}]\n")
                            except Exception:
                                pass
                    elif event_type == "item.started":
                        item = event.get("item", {})
                        if item.get("type") == "reasoning" and stream_callback:
                            try:
                                stream_callback("[Thinking...]\n")
                            except Exception:
                                pass
                except json.JSONDecodeError:
                    if stream_callback:
                        try:
                            stream_callback(line)
                        except Exception:
                            pass

            process.wait(timeout=TIMEOUT_SECONDS)
            stderr_thread.join(timeout=2)
            stderr = "".join(stderr_lines)
            duration_ms = (time.monotonic() - start_time) * 1000

            if is_new_session and extracted_thread_id is None:
                extracted_thread_id, _ = self._session.get_session()
            final_thread_id = extracted_thread_id or thread_id

            self._output_logger.log_response(
                session_id,
                final_thread_id,
                output_content,
                stderr,
                process.returncode,
                duration_ms,
                model=model,
            )

            if process.returncode != 0:
                self._session.clear_session()
                raise CodexClientError(f"Codex CLI failed: {stderr or 'Unknown error'}")

            return output_content.strip() or "No response from Codex"

        except subprocess.TimeoutExpired:
            if process is not None:
                try:
                    process.kill()
                except Exception:
                    pass
            if is_new_session:
                self._session.clear_session()
            raise CodexClientError("Codex CLI timed out after 300 seconds")
        except Exception:
            if is_new_session:
                self._session.clear_session()
            raise
        finally:
            if temp_dir and os.path.exists(temp_dir):
                _, session_temp = self._session.get_session()
                if session_temp != temp_dir:
                    try:
                        shutil.rmtree(temp_dir)
                    except OSError:
                        pass
