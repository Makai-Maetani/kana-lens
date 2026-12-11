"""Windows DLL dependency analysis, shared by the CI check and the in-app doctor.

A build machine has the Visual C++ runtime installed, so a bundle that secretly
relies on it can pass its own tests and still fail on a user's PC ("DLL load failed
... the specified module could not be found"). ``scan`` reads every .pyd/.dll/.exe
in the app folder and reports each imported DLL that is neither bundled nor a real
Windows system DLL. The Visual C++ runtime is never accepted from the system.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

VC_RUNTIME = re.compile(r"^(msvcp|vcruntime|vcomp|concrt|vccorlib|mfc)\d+.*\.dll$")


def classify(imports, bundled, system_has) -> set[str]:
    """Imported DLL names that would be missing on a clean PC."""
    missing = set()
    for name in imports:
        n = name.lower()
        if n.startswith(("api-ms-win-", "ext-ms-")) or n in bundled:
            continue
        if VC_RUNTIME.match(n) or not system_has(n):
            missing.add(n)
    return missing


def scan(root: Path, system_dir: Path | None = None) -> tuple[dict[str, set[str]], int]:
    """Return ({missing_dll: {files that need it}}, number_of_files_checked)."""
    import pefile  # Windows-only dependency, imported lazily

    root = Path(root)
    sysdir = system_dir or Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    files = [p for p in root.rglob("*") if p.suffix.lower() in (".dll", ".pyd", ".exe")]
    bundled = {p.name.lower() for p in files}
    problems: dict[str, set[str]] = {}
    for p in files:
        try:
            pe = pefile.PE(str(p), fast_load=True)
            pe.parse_data_directories(
                directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
        except (pefile.PEFormatError, OSError):
            continue
        imports = [e.dll.decode() for e in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])]
        for m in classify(imports, bundled, lambda n: (sysdir / n).exists()):
            problems.setdefault(m, set()).add(p.name)
    return problems, len(files)
