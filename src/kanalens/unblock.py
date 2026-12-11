"""Clear Windows' "downloaded from the internet" mark on the app's own files.

Files extracted from a downloaded zip carry a hidden ``Zone.Identifier`` stream.
Security software and Windows' reputation features can treat marked DLLs
differently, which is the usual cause of "the specified module could not be found"
for an app that works fine when built locally. By the time this runs the user has
already chosen to run the app, so we remove the mark from the app's *own* folder
(what ``Unblock-File`` does) so nobody has to do it by hand. Nothing outside the
app folder is touched.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

STREAM = ":Zone.Identifier"


def clear_download_marks(root: Path) -> int:
    """Remove the mark from every file under ``root``. Returns how many had one."""
    if sys.platform != "win32":
        return 0
    cleared = 0
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            try:
                os.remove(os.path.join(dirpath, name) + STREAM)
                cleared += 1
            except OSError:
                pass          # no mark on this file (the normal case), or not allowed
    return cleared
