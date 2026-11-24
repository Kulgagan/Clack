"""Entry point: `sidekick-brain --port 0 --token <random>`.

Prints `READY port=<n>` as the first stdout line once the socket is bound.
Production: the shell launches this with --port 0. Development: run it yourself
with --port 8765 --token dev and point the shell at it with
SIDEKICK_BRAIN_URL / SIDEKICK_BRAIN_TOKEN.

Calls: server.Brain and server.create_app (builds the FastAPI app), uvicorn (serves it).
Needs: command-line flags or the SIDEKICK_BRAIN_PORT / SIDEKICK_BRAIN_TOKEN /
    SIDEKICK_LOG_LEVEL environment variables; the shell's BrainProcess.swift reads
    the READY line and holds stdin open as a lifeline.
Used by: the `sidekick-brain` script in pyproject.toml, launched by shell/Sidekick/Bridge/BrainProcess.swift.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import secrets
import socket
import sys


def main() -> None:
    """Parse flags, bind 127.0.0.1, build the Brain and serve it until exit.

    Calls: server.Brain(token, load_models), server.create_app(brain), uvicorn.Server.serve.
    Needs: a free localhost port (0 = any); with --exit-on-stdin-eof, a stdin pipe
        held by the app so the brain exits when the app dies.
    """
    ap = argparse.ArgumentParser(prog="sidekick-brain")
    ap.add_argument("--port", type=int, default=int(os.environ.get("SIDEKICK_BRAIN_PORT", "8765")))
    ap.add_argument("--token", default=os.environ.get("SIDEKICK_BRAIN_TOKEN"))
    ap.add_argument("--no-models", action="store_true", help="start without loading models (protocol testing)")
    ap.add_argument("--log-level", default=os.environ.get("SIDEKICK_LOG_LEVEL", "info"))
    ap.add_argument("--exit-on-stdin-eof", action="store_true",
                    help="exit when stdin closes (the app holds a pipe open; it closes if the app dies)")
    a = ap.parse_args()
    if a.exit_on_stdin_eof:
        import threading

        def _watch() -> None:
            """Block on stdin until EOF, then hard-exit the process.

            Calls: nothing from other files. Needs: the app's stdin pipe.
            """
            try:
                while sys.stdin.buffer.read(4096):
                    pass
            except Exception:  # noqa: BLE001
                pass
            os._exit(0)

        threading.Thread(target=_watch, name="stdin-watch", daemon=True).start()

    logging.basicConfig(
        level=getattr(logging, a.log_level.upper(), logging.INFO),
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    token = a.token or secrets.token_urlsafe(24)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", a.port))
    port = sock.getsockname()[1]

    import uvicorn

    from .server import Brain, create_app

    brain = Brain(token=token, load_models=not a.no_models)
    brain.port = port
    app = create_app(brain)

    print(f"READY port={port}", flush=True)
    if not a.token:
        print(f"token={token}", file=sys.stderr, flush=True)
    config = uvicorn.Config(app, log_level=a.log_level.lower(), ws_max_size=64 * 1024 * 1024, ws_ping_interval=20)
    server = uvicorn.Server(config)
    asyncio.run(server.serve(sockets=[sock]))


if __name__ == "__main__":
    main()
