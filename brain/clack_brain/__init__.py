"""Sidekick brain: local speech-to-text, LLM, text-to-speech and turn orchestration.

Entry point: __main__.py. Server and shared state: server.py. Talk turns: turn.py.
Calls/Needs: nothing at import time; exposes __version__ (used by server.py in hello.ack).
"""

__version__ = "0.1.0"
