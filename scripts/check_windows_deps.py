#!/usr/bin/env python3
"""Fail the build if the Windows app depends on DLLs it does not ship.

A build machine has the Visual C++ runtime installed, so a broken bundle can pass
its own tests and then fail on a user's PC ("DLL load failed ... module could not
be found"). This reads every .pyd/.dll/.exe in the bundle and checks that each DLL
it imports is either bundled or a genuine Windows system DLL. The Visual C++ runtime
(msvcp140, vcruntime140, vcomp140, ...) is NOT accepted from the system: it must be
shipped inside the app folder.

    python scripts/check_windows_deps.py dist/KanaLens
"""
import os
import re
import sys
from pathlib import Path

VC_RUNTIME = re.compile(r"^(msvcp|vcruntime|vcomp|concrt|vccorlib|mfc)\d+.*\.dll$")


def classify(imports, bundled, system_has):
    """Return the imported DLL names that would be missing on a clean PC."""
    missing = set()
    for name in imports:
        n = name.lower()
        if n.startswith(("api-ms-win-", "ext-ms-")) or n in bundled:
            continue
        if VC_RUNTIME.match(n) or not system_has(n):
            missing.add(n)
    return missing


def main(root: str) -> int:
    import pefile

    base = Path(root)
    files = [p for p in base.rglob("*") if p.suffix.lower() in (".dll", ".pyd", ".exe")]
    bundled = {p.name.lower() for p in files}
    sysdir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    problems: dict[str, set[str]] = {}
    for p in files:
        try:
            pe = pefile.PE(str(p), fast_load=True)
            pe.parse_data_directories(
                directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
        except pefile.PEFormatError:
            continue
        imports = [e.dll.decode() for e in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])]
        missing = classify(imports, bundled, lambda n: (sysdir / n).exists())
        for m in missing:
            problems.setdefault(m, set()).add(p.name)
    if problems:
        print("DLLs the app needs but does not ship:")
        for dll, users in sorted(problems.items()):
            print(f"  {dll}   (needed by {', '.join(sorted(users)[:3])})")
        return 1
    print(f"OK: every DLL import of {len(files)} files is bundled or a Windows system DLL.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
