import gc
import tkinter

import pytest


@pytest.fixture(autouse=True)
def _free_tk_on_main_thread():
    """Tk objects must be released on the main thread, never inside a GC run that
    happens to fire in a worker thread (that aborts the interpreter)."""
    yield
    root = getattr(tkinter, "_default_root", None)
    if root is not None:
        try:
            root.destroy()
        except tkinter.TclError:
            pass
    gc.collect()
