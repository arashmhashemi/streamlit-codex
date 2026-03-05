"""Session manager for mapping Streamlit session to Codex session state."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    pass


class SessionManager:
    """Maps Streamlit session to Codex session (thread_id, temp_dir)."""

    THREAD_ID_KEY = "codex_thread_id"
    TEMP_DIR_KEY = "codex_temp_dir"

    def __init__(self, session_state: Optional[Any] = None):
        """Initialize with optional session state for dependency injection.

        Args:
            session_state: Streamlit st.session_state or dict-like object.
                           If None, will use streamlit.session_state when available.
        """
        self._session_state = session_state

    def _get_state(self) -> Optional[Any]:
        """Get the session state object."""
        if self._session_state is not None:
            return self._session_state
        try:
            import streamlit as st
            return st.session_state
        except ImportError:
            return None

    def _get(self, key: str) -> Optional[Any]:
        """Get value from session state (supports dict-like and object-like)."""
        state = self._get_state()
        if state is None:
            return None
        if isinstance(state, dict):
            return state.get(key)
        return getattr(state, key, None)

    def _set(self, key: str, value: Any) -> None:
        """Set value in session state."""
        state = self._get_state()
        if state is not None:
            if isinstance(state, dict):
                state[key] = value
            else:
                setattr(state, key, value)

    def _del(self, key: str) -> None:
        """Remove key from session state."""
        state = self._get_state()
        if state is not None:
            if isinstance(state, dict):
                state.pop(key, None)
            elif hasattr(state, key):
                delattr(state, key)

    def get_session(self) -> tuple[Optional[str], Optional[str]]:
        """Get current Codex session info.

        Returns:
            Tuple of (thread_id, temp_dir). Both None if no active session.
        """
        thread_id = self._get(self.THREAD_ID_KEY)
        temp_dir = self._get(self.TEMP_DIR_KEY)
        return thread_id, temp_dir

    def set_session(self, thread_id: str, temp_dir: str) -> None:
        """Store Codex session info in session state."""
        self._set(self.THREAD_ID_KEY, thread_id)
        self._set(self.TEMP_DIR_KEY, temp_dir)

    def clear_session(self) -> None:
        """Clear Codex session info from session state."""
        self._del(self.THREAD_ID_KEY)
        self._del(self.TEMP_DIR_KEY)

    def has_active_session(self) -> bool:
        """Check if there is an active Codex session."""
        thread_id, temp_dir = self.get_session()
        return (
            thread_id is not None
            and temp_dir is not None
        )
