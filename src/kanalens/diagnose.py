"""``kana-lens --diagnose`` and Settings > Run diagnostics.

When a packaged Windows app cannot load a library, Windows only says "the specified
module could not be found". This reports which file, and why.
"""
from __future__ import annotations

import os
import platform
import sys
from pathlib import Path


def _load_test(path: Path, extra_dirs: list[Path]) -> str | None:
    """Try to load one DLL/PYD the way Python does. Returns an error text, or None if it loads."""
    import ctypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.LoadLibraryExW.restype = ctypes.c_void_p
    k32.LoadLibraryExW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint32]
    handles = []
    for d in extra_dirs:
        try:
            handles.append(os.add_dll_directory(str(d)))
        except OSError:
            pass
    try:
        # LOAD_LIBRARY_SEARCH_DEFAULT_DIRS | LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR
        h = k32.LoadLibraryExW(str(path), None, 0x1000 | 0x100)
        if h:
            return None
        code = ctypes.get_last_error()
        return f"error {code}: {ctypes.FormatError(code).strip()}"
    finally:
        for hnd in handles:
            hnd.close()


def run(app_dir: Path | None = None) -> str:
    out: list[str] = []
    add = out.append
    add(f"Kana Lens diagnostics - {platform.platform()}")
    if sys.platform != "win32":
        add("The DLL checks only apply to Windows; nothing to report on this system.")
        return "\n".join(out)
    app_dir = Path(app_dir or (Path(sys.executable).parent if getattr(sys, "frozen", False)
                               else Path.cwd()))
    add(f"App folder: {app_dir}")
    low = str(app_dir).lower()
    if "onedrive" in low:
        add("NOTE: the folder is inside OneDrive. Move it to e.g. C:\\KanaLens - synced "
            "'online-only' files can fail to load.")
    if not str(app_dir).isascii():
        add("NOTE: the folder path has non-English characters. Try C:\\KanaLens.")
    try:
        (app_dir / "KanaLens.exe:Zone.Identifier").read_text()
        add("NOTE: files carry the 'downloaded from the internet' mark. Right-click the .zip "
            "> Properties > Unblock BEFORE extracting, or run in PowerShell: "
            "Get-ChildItem -Recurse <folder> | Unblock-File")
    except OSError:
        pass

    try:
        from .dllcheck import scan

        problems, n = scan(app_dir)
        if problems:
            add(f"MISSING DLLs (checked {n} files):")
            for dll, users in sorted(problems.items()):
                add(f"  {dll}  - needed by {', '.join(sorted(users)[:3])}")
        else:
            add(f"All DLL imports of {n} files are bundled or standard Windows DLLs.")
    except Exception as exc:   # pefile missing, unreadable file...
        add(f"(dependency scan unavailable: {exc})")

    internal = app_dir / "_internal"
    base = internal if internal.is_dir() else app_dir
    dirs = [base] + [p for p in base.glob("*.libs") if p.is_dir()]
    failures = 0
    candidates = (sorted(base.glob("*.libs/*.dll")) + sorted(base.glob("sentencepiece/*.pyd"))
                  + sorted(base.glob("ctranslate2/*.dll")) + sorted(base.glob("ctranslate2/*.pyd"))
                  + sorted(base.glob("onnxruntime/capi/*.pyd"))
                  + sorted(base.glob("vcruntime*.dll")) + sorted(base.glob("msvcp*.dll")))
    add(f"Load test of {len(candidates)} key libraries:")
    for p in candidates:
        err = _load_test(p, dirs)
        if err:
            failures += 1
            add(f"  FAIL {p.relative_to(base)}  ->  {err}")
    if not failures:
        add("  all loaded fine")
    if failures:
        add("Send this whole report to the developer.")
    return "\n".join(out)
