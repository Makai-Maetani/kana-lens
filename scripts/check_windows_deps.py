#!/usr/bin/env python3
"""Fail the build if the Windows app depends on DLLs it does not ship.

    python scripts/check_windows_deps.py dist/KanaLens
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from kanalens.dllcheck import scan  # noqa: E402


def main(root: str) -> int:
    problems, count = scan(Path(root))
    if problems:
        print("DLLs the app needs but does not ship:")
        for dll, users in sorted(problems.items()):
            print(f"  {dll}   (needed by {', '.join(sorted(users)[:3])})")
        return 1
    print(f"OK: every DLL import of {count} files is bundled or a Windows system DLL.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
