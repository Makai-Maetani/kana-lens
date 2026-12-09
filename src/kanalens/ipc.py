"""Tiny localhost command channel.

Gives us two things without any extra dependency:
  * single-instance behaviour (a second launch just pings the first), and
  * a hotkey path that works on Wayland: bind your desktop's own keyboard
    shortcut to ``kana-lens --capture`` and it triggers the running app.
"""
from __future__ import annotations

import socket
import threading
from typing import Callable

COMMANDS = {"capture", "clipboard", "show", "quit"}


class CommandServer(threading.Thread):
    def __init__(self, port: int, handler: Callable[[str], None]):
        super().__init__(daemon=True)
        self.handler = handler
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # Raises OSError if another instance already owns the port.
        self.sock.bind(("127.0.0.1", port))
        self.sock.listen(4)
        self._halt = threading.Event()

    def run(self) -> None:
        while not self._halt.is_set():
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                conn.settimeout(1.0)
                try:
                    cmd = conn.recv(32).decode("ascii", "ignore").strip().lower()
                except OSError:
                    continue
                if cmd in COMMANDS:
                    self.handler(cmd)
                    conn.sendall(b"ok")

    def close(self) -> None:
        self._halt.set()
        try:
            self.sock.close()
        except OSError:
            pass


def send_command(port: int, command: str) -> bool:
    """Deliver ``command`` to a running instance. False if none is listening."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.0) as conn:
            conn.sendall(command.encode("ascii"))
            return conn.recv(8) == b"ok"
    except OSError:
        return False
