#!/usr/bin/env python3
"""Create the small in-app update package from a PyInstaller build.

Our code is compiled into the launcher executable, so an update only needs that
file plus ``_internal/kanalens`` (data). Usage:

    python scripts/make_update_zip.py dist/KanaLens windows-x64
"""
import hashlib
import sys
import zipfile
from pathlib import Path


def main(build_dir: str, tag: str) -> None:
    root = Path(build_dir)
    exe = next(p for p in (root / "KanaLens.exe", root / "KanaLens") if p.is_file())
    out = Path(f"KanaLens-{tag}-update.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zf.write(exe, exe.name)
        for f in sorted((root / "_internal" / "kanalens").rglob("*")):
            if f.is_file():
                zf.write(f, f.relative_to(root).as_posix())
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    Path(f"{out}.sha256").write_text(f"{digest}  {out.name}\n")
    print(f"{out}: {out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
