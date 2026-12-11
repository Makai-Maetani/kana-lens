"""Command-line entry point: ``kana-lens`` or ``python -m kanalens``."""
from __future__ import annotations

import argparse
import sys

from . import __version__
from .config import Settings
from .ipc import CommandServer, send_command


def _enable_windows_dpi_awareness() -> None:
    """Make Tk report real pixels so the selection matches the screenshot."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="kana-lens",
        description="Offline screen translator for Japanese games.")
    p.add_argument("--version", action="version", version=f"kana-lens {__version__}")
    p.add_argument("--capture", action="store_true",
                   help="trigger region capture in the running app (starts it if needed)")
    p.add_argument("--clipboard", action="store_true",
                   help="translate the clipboard in the running app")
    p.add_argument("--no-hotkey", action="store_true", help="do not register the global hotkey")
    p.add_argument("--download-models", action="store_true",
                   help="download the translation model and exit")
    p.add_argument("--diagnose", action="store_true",
                   help="report why a library will not load (writes diagnose.txt), then exit")
    p.add_argument("--selftest", action="store_true",
                   help="check that the app's libraries and models work, then exit")
    p.add_argument("--translate", metavar="TEXT",
                   help="translate TEXT on the command line and exit (no GUI)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = Settings.load()

    if sys.platform == "win32" and getattr(sys, "frozen", False):
        try:   # before any heavy library is loaded
            from pathlib import Path

            from .unblock import clear_download_marks

            clear_download_marks(Path(sys.executable).parent)
        except Exception:
            pass

    if args.diagnose:
        from pathlib import Path

        from .diagnose import run

        text = run()
        Path("diagnose.txt").write_text(text, encoding="utf-8")
        if sys.stdout is not None:
            print(text)
        return 0

    if args.selftest:
        from .selftest import run

        return run()

    if args.download_models or args.translate:
        from .pipeline import Pipeline

        pipe = Pipeline(settings)
        try:
            pipe.prepare(lambda f, msg: print(f"\r{msg}", end="", flush=True, file=sys.stderr))
        except Exception as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(file=sys.stderr)
        if args.translate:
            for pair in pipe.translate_text(args.translate):
                print(f"{pair.original}\n  -> {pair.translation}")
        return 0

    command = "capture" if args.capture else "clipboard" if args.clipboard else None
    try:
        server = CommandServer(settings.ipc_port, lambda _cmd: None)
    except OSError:
        # Another instance owns the port: forward the request to it and exit.
        if send_command(settings.ipc_port, command or "show"):
            return 0
        print("Another program is using the control port "
              f"{settings.ipc_port}; change 'ipc_port' in settings.json.", file=sys.stderr)
        return 1

    _enable_windows_dpi_awareness()
    from . import updater
    from .app import App

    updater.cleanup_old()  # remove files left behind by a previous Windows update

    App(settings, server=server, use_hotkey=not args.no_hotkey,
        initial_command=command).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
