# PyInstaller spec for the Windows Lite edition (paste-only translator).
# Build with:  pyinstaller packaging/kanalens-lite.spec --noconfirm
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs

ROOT = Path(SPECPATH).parent

datas = [(str(ROOT / "src" / "kanalens" / "data"), "kanalens/data")]
binaries = collect_dynamic_libs("ctranslate2")

# Lite has no OCR, capture, hotkeys or compiled tokenizer. Excluding them keeps the
# download small and means none of their DLLs can fail to load.
excludes = ["PIL", "cv2", "onnxruntime", "rapidocr", "mss", "pynput", "sentencepiece",
            "matplotlib", "scipy", "pandas", "torch", "tensorflow", "IPython", "notebook",
            "pytest", "sympy", "numba", "onnx"]

a = Analysis([str(ROOT / "packaging" / "run_lite.py")], pathex=[str(ROOT / "src")],
             binaries=binaries, datas=datas, hiddenimports=[], excludes=excludes,
             noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="KanaLensLite",
          console=False, strip=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="KanaLensLite", strip=False, upx=False)
