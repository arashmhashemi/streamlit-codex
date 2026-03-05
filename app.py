"""Streamlit chatbot that uses Codex CLI to answer user questions."""

from __future__ import annotations

import streamlit as st
from dotenv import load_dotenv

from codex import CodexClient, CodexClientError

load_dotenv()

st.set_page_config(page_title="Codex Chatbot", layout="wide")

# Initialize chat history
if "messages" not in st.session_state:
    st.session_state.messages = []

# Generate a stable session ID for logging (persists across reruns)
if "streamlit_session_id" not in st.session_state:
    import uuid
    st.session_state.streamlit_session_id = str(uuid.uuid4())[:8]

session_id = st.session_state.streamlit_session_id

# Display chat history
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.write(msg["content"])

# Chat input
prompt = st.chat_input("Ask a question...")
if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})

    with st.chat_message("assistant"):
        placeholder = st.empty()
        placeholder.markdown("Thinking...")

        accumulated = [""]

        def stream_callback(text: str) -> None:
            accumulated[0] += text
            placeholder.markdown(accumulated[0])

        try:
            client = CodexClient()
            response = client.generate(
                prompt=prompt,
                stream_callback=stream_callback,
                session_id=session_id,
            )
            placeholder.empty()
            st.write(response)
            st.session_state.messages.append({"role": "assistant", "content": response})
        except CodexClientError as e:
            placeholder.empty()
            st.error(str(e))
            st.session_state.messages.append({
                "role": "assistant",
                "content": f"Error: {e}",
            })
