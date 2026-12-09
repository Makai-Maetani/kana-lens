# Kana Lens

**A tiny, fully offline screen translator for Japanese games — Windows & Linux.**

Press a hotkey, drag a box over a Japanese menu, and read it in English a moment later. No cloud, no account, no screenshots leaving your machine.

[![CI](https://github.com/Makai-Maetani/kana-lens/actions/workflows/ci.yml/badge.svg)](https://github.com/YOUR-USERNAME/kana-lens/actions)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

<!-- Add a GIF here: docs/demo.gif -->

## Why

Cloud translators want your screen. Existing game translators are often heavy (Electron, PyTorch, GPU requirements). I wanted something that:

- runs **100% locally** — nothing is uploaded, ever
- stays **small**: no PyTorch, no Electron, no GPU needed
- is built for **game UI**: short menu labels, settings pages, dialogue boxes

## Features

- **Hotkey + drag-to-select** (`Ctrl+Alt+J`) with a freeze-frame overlay, so it works on any game window
- **Result bubble** next to your selection, plus a results window you can copy from
- **Gaming glossary**: 190+ menu/graphics/audio/controls terms (e.g. アンビエントオクルージョン → *Ambient Occlusion*, フレーム生成 → *Frame Generation*) are matched exactly, because general MT is weak on one-word labels. Add your own in `glossary.user.json`.
- **Dialogue mode**: joins wrapped lines into one sentence before translating
- **Clipboard / paste** translation for text you can already copy
- Windows and Linux (X11 and Wayland), single-instance, remote-triggerable (`kana-lens --capture`)

## How it works

```mermaid
flowchart LR
    A[Hotkey] --> B[Screenshot]
    B --> C[Drag to select region]
    C --> D["OCR<br/>RapidOCR · PP-OCRv6 · ONNX Runtime"]
    D --> E{In glossary?}
    E -- yes --> G[English label]
    E -- no --> F["OPUS-MT ja→en<br/>CTranslate2 int8 · SentencePiece"]
    F --> G
    G --> H[Bubble + results window]
```

| Stage | Tech | Why |
|---|---|---|
| Capture | `mss`, or `gnome-screenshot`/`grim`/`spectacle` on Wayland | Fast on X11/Windows; Wayland blocks direct capture |
| OCR | RapidOCR on ONNX Runtime | Strong Japanese recognition, CPU-only, models bundled |
| Translation | OPUS-MT via CTranslate2 (int8) | ~CPU-friendly, no PyTorch at runtime |
| UI | Tkinter | Standard library: no GUI framework to ship |

## Install

### Download (recommended)

Grab the build for your OS from the [Releases](../../releases) page:

- **Windows:** `KanaLens-windows-x64.zip` → unzip → run `KanaLens.exe`
- **Linux:** `KanaLens-linux-x86_64.tar.gz` → `tar xzf …` → run `./KanaLens/KanaLens`

On first launch the app downloads the translation model once (~80 MB) and then works offline.

### From source

```bash
git clone https://github.com/Makai-Maetani/kana-lens && cd kana-lens
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e .
# Linux only, if tkinter is missing:  sudo apt install python3-tk
kana-lens
```

## Usage

1. Start Kana Lens and wait for **Ready**.
2. Press **Ctrl+Alt+J** (or click *Capture region*).
3. Drag over the text. Release. The translation appears beside your selection.
4. Click the bubble (or wait) to dismiss it. **Esc** / right-click cancels a selection.

Tips: use **borderless/windowed** mode in the game (exclusive fullscreen can capture black). Select one menu or dialogue box at a time for best accuracy.

### Wayland (Ubuntu default session)

Wayland does not allow apps to register global hotkeys. Do this once:

1. `sudo apt install gnome-screenshot` (needed for capture on Wayland)
2. Settings → Keyboard → Custom Shortcuts → add a shortcut with the command `kana-lens --capture` (or the full path to the `KanaLens` binary followed by `--capture`).

The shortcut talks to the running app over a localhost-only socket. Prefer a hotkey inside the app? Log in with an **X11** session instead.

## Size

Honest numbers from a clean Linux build (PyInstaller, one-folder):

| Piece | Size |
|---|---|
| App download (`.tar.gz`) | ≈ 165 MB |
| App unpacked | ≈ 410 MB |
| Translation model (one-time download) | ≈ 80 MB |
| RAM while running | a few hundred MB (not benchmarked yet) |

Most of the weight is OpenCV, ONNX Runtime and CTranslate2's native libraries — not Python code. Running from source in a venv is smaller on disk than the bundled app.

## Configuration

`~/.config/kana-lens/settings.json` (Linux) or `%APPDATA%\kana-lens\settings.json` (Windows):

```json
{ "hotkey": "<ctrl>+<alt>+j", "dialogue_mode": false, "show_popup": true,
  "popup_seconds": 12, "min_score": 0.4 }
```

Custom glossary: `glossary.user.json` in the same folder, e.g. `{"mine": {"魔導書": "Grimoire"}}`.

## Privacy

- Screenshots stay in memory and are never written to disk or sent anywhere.
- The only network traffic is the one-time model download from this repo's GitHub release.
- The control socket binds to `127.0.0.1` only and accepts four fixed commands.

## Development

```bash
pip install -e ".[dev]"
pytest                      # on Linux: xvfb-run -a pytest  (runs the GUI tests too)
```

```
src/kanalens/
  app.py        Tkinter UI and event loop (worker threads → queue → UI thread)
  capture.py    screenshot backends (mss / Wayland tools)
  selector.py   freeze-frame drag-to-select overlay
  ocr.py        RapidOCR wrapper, reading-order sort, dialogue joining
  translate.py  glossary → CTranslate2 pipeline
  models.py     model download, checksum, safe unzip
  ipc.py        single-instance + remote trigger
  glossary.py   normalisation and label+number matching
tools/convert_model.py   build the int8 model (build-time only)
```

### Releasing (maintainers)

1. Actions → **Publish translation model** → Run (once). Creates the `models-v1` release.
2. `git tag v0.1.0 && git push --tags` → **Build & release** attaches the Windows and Linux builds.

## Limitations & roadmap

- Horizontal text only; vertical Japanese is not handled yet.
- Neural MT on short fragments can be wrong; the glossary covers common labels and you can extend it.
- Primary monitor only.
- Planned: vertical text, per-game glossaries, optional overlay mode, smaller OCR-only build.

## Credits

[RapidOCR](https://github.com/RapidAI/RapidOCR) / PaddleOCR models, [OPUS-MT](https://github.com/Helsinki-NLP/Opus-MT) (Helsinki-NLP), [CTranslate2](https://github.com/OpenNMT/CTranslate2), [mss](https://github.com/BoboTiG/python-mss), [pynput](https://github.com/moses-palmer/pynput).

## License

MIT — see [LICENSE](LICENSE). Model licences are those of their respective authors.
