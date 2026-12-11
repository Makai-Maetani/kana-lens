# PyInstaller spec. Build with:  pyinstaller packaging/kanalens.spec --noconfirm
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs

ROOT = Path(SPECPATH).parent

# RapidOCR carries its config + the bundled ONNX models as package data.
datas, binaries, hiddenimports = collect_all("rapidocr")
for pkg in ("sentencepiece", "ctranslate2"):   # their native DLLs, incl. delvewheel *.libs
    binaries += collect_dynamic_libs(pkg)
datas += [(str(ROOT / "src" / "kanalens" / "data"), "kanalens/data")]
hiddenimports += ["pynput.keyboard._xorg", "pynput.keyboard._win32",
                  "pynput.mouse._xorg", "pynput.mouse._win32", "PIL.ImageTk",
                  "PIL._tkinter_finder"]

# Everything below is pulled in transitively by something but never used here.
excludes = ["matplotlib", "scipy", "pandas", "torch", "tensorflow", "IPython",
            "notebook", "pytest", "sympy", "numba", "onnx"]

a = Analysis([str(ROOT / "packaging" / "run.py")],
             pathex=[str(ROOT / "src")],
             binaries=binaries, datas=datas, hiddenimports=hiddenimports,
             excludes=excludes, noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="KanaLens",
          console=False, strip=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="KanaLens", strip=False, upx=False)
