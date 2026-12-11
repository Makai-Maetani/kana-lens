# Kana Lens

**A tiny, fully offline translator for Japanese games. Linux: full screen-capture app. Windows: a minimal paste-and-translate edition.**

Press a hotkey, drag a box over a Japanese menu, and read it in English a moment later. No cloud, no account, no screenshots leaving your machine.

[![CI](https://github.com/Makai-Maetani/kana-lens/actions/workflows/ci.yml/badge.svg)](https://github.com/Makai-Maetani/kana-lens/actions)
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
- **Multi-monitor aware**: the capture overlay covers every monitor at 1:1 scale, and the window returns to where you left it
- **Result bubble** next to your selection, plus a results window you can copy from
- **History and Pinned tabs**: review what you translated, pin lines to keep, and **edit any translation**. Corrections are remembered and used next time that exact text appears (fix *Lobiu* → *Lobby* once)
- **Settings**: hotkey, bubble time, keep-minimized, history size, and an opt-in updater
- **Gaming glossary**: 190+ menu/graphics/audio/controls terms (e.g. アンビエントオクルージョン → *Ambient Occlusion*, フレーム生成 → *Frame Generation*) are matched exactly, because general MT is weak on one-word labels. Add your own in `glossary.user.json`.
- **Dialogue mode**: joins wrapped lines into one sentence before translating
- **Clipboard / paste** translation for text you can already copy
- Linux (X11 and Wayland), single-instance, remote-triggerable (`kana-lens --capture`)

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

## Offline by design

Kana Lens never touches the network on its own: no telemetry, no automatic update checks. The Settings window shows **Offline** at all times, and switches to **Online** only while you are pressing *Connect and check for updates* or installing one. Everything else (OCR, translation, history, pins) is local.

Updates are small (a few MB, not the full download): our code lives in the launcher executable, so the updater replaces only that. If a release changes the bundled libraries, it has no small update file and the app points you to the full download instead.

## Two editions

| | Linux (full) | Windows (Lite) |
|---|---|---|
| Paste / clipboard translation | yes | yes |
| Screen-region capture + OCR + hotkey | yes | no |
| History, pinned translations, corrections | yes | no |
| In-app updates (opt-in) | yes | no |
| Network code | only the opt-in update check | none at all |
| Tokenizer | native SentencePiece | pure Python, no compiled DLLs |

Lite is intentionally minimal. It has no screen capture, OCR, hotkeys or updater, so there is very little that can fail on a PC I can't test on. It is a small Tkinter window, the glossary, and the same offline translation model. Both editions share the same translation code.

## Install

### Download (recommended)

Grab the build for your OS from the [Releases](../../releases) page:

- **Windows — Kana Lens Lite:** `KanaLensLite-windows-x64.zip` → unzip → run `KanaLensLite.exe`
- **Linux — full app:** `KanaLens-linux-x86_64.tar.gz` → `tar xzf …` → run `./KanaLens/KanaLens`

Everything is bundled, including the translation model: no Python, no installs, works offline from the first launch.

### Build a standalone folder yourself

```bash
./scripts/build_local.sh                                                   # Linux (full)
powershell -ExecutionPolicy Bypass -File scripts\build_windows_dev.ps1      # Windows (Lite)
```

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
4. Click the bubble (or wait) to dismiss it.

The capture overlay can never trap you: **Esc**, right-click, a plain click, the on-screen **Cancel** button, or pressing the hotkey again all close it, and it closes by itself after 60 seconds (adjustable in Settings).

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
| App download (`.tar.gz`, before the model is added) | ≈ 165 MB |
| App unpacked | ≈ 410 MB |
| Translation model (included in the download) | ≈ 80 MB |
| RAM while running | a few hundred MB (not benchmarked yet) |

Most of the weight is OpenCV, ONNX Runtime and CTranslate2's native libraries — not Python code. Running from source in a venv is smaller on disk than the bundled app.

## Troubleshooting

- **Windows Lite shows "Setup failed":** the full error is saved to `error.log` (`%LOCALAPPDATA%\kana-lens`). Lite ships the Visual C++ runtime it needs and has no compiled tokenizer, so this should not happen; if it does, run `KanaLensLite.exe --selftest` and read `selftest.log`.
- **Anything else:** the full error is saved to `error.log` in the data folder (Settings → *Open data folder*). Run `KanaLens --selftest` to check that every component works on your machine.

- **Windows SmartScreen says "unknown publisher":** the app isn't code-signed yet, so Windows warns on first launch. Choose *More info → Run anyway*. On start the app also clears the "downloaded from the internet" mark from its own folder, so you never have to unblock files by hand.

## Configuration

`~/.config/kana-lens/settings.json` (Linux) or `%APPDATA%\kana-lens\settings.json` (Windows):

```json
{ "hotkey": "<ctrl>+<alt>+j", "dialogue_mode": false, "show_popup": true,
  "popup_seconds": 12, "min_score": 0.4 }
```

Custom glossary: `glossary.user.json` in the same folder, e.g. `{"mine": {"魔導書": "Grimoire"}}`.

## Privacy

- Screenshots stay in memory and are never written to disk or sent anywhere.
- The only network traffic is what you start yourself in Settings: checking for, then downloading, an update from this repo's GitHub releases.
- History, pins and corrections are plain JSON files in your user data folder (Settings → *Open data folder*). Turn history off in Settings, or *Clear all* in the History tab.
- The control socket binds to `127.0.0.1` only and accepts four fixed commands.

## Development

```bash
pip install -e ".[dev]"
pytest                      # on Linux: xvfb-run -a pytest  (runs the GUI tests too)
python scripts/check_tokenizer_parity.py   # pure-Python tokenizer vs real SentencePiece, on your model
```

```
src/kanalens/
  app.py        Tkinter UI: tabs, settings, event loop (worker threads → queue → UI thread)
  library.py    history + pinned translations (JSON, atomic writes)
  updater.py    opt-in self-update from GitHub releases
  capture.py    screenshot backends (mss / Wayland tools)
  selector.py   freeze-frame drag-to-select overlay
  ocr.py        RapidOCR wrapper, reading-order sort, dialogue joining
  translate.py  glossary → CTranslate2 pipeline (native SentencePiece, or spm_lite if it will not load)
  spm_lite.py   pure-Python SentencePiece tokenizer (unigram + BPE), parity-tested
  lite.py       the Windows Lite edition: one small window, paste-and-translate
  models.py     model download, checksum, safe unzip
  ipc.py        single-instance + remote trigger
  glossary.py   normalisation and label+number matching
tools/convert_model.py   build the int8 model (build-time only)
```

### Releasing (maintainers)

1. The release workflow creates the `models-v1` release automatically if it is missing. To make it yourself instead: Actions → **Publish translation model** → Run, or upload `opus-mt-ja-en-int8.zip` (+ its `.sha256`) from `python tools/convert_model.py` to a release tagged `models-v1`. Mark it **pre-release** so it is never shown as the latest app version.
2. Bump `__version__` in `src/kanalens/__init__.py`, then `git tag vX.Y.Z && git push --tags` → **Build & release** builds, verifies and publishes the Linux full app (plus the small `*-update.zip` its updater uses) and Windows Lite. It refuses to publish if any self-test or the tokenizer parity check fails.

## Limitations & roadmap

- Horizontal text only; vertical Japanese is read as garbled fragments for now.
- Corrections match the exact text; they don't rewrite a word inside a longer sentence.
- Neural MT on short fragments can be wrong; the glossary covers common labels and you can extend it.
- Primary monitor only.
- Planned: vertical text, per-game glossaries, optional overlay mode, smaller OCR-only build.

## Credits

[RapidOCR](https://github.com/RapidAI/RapidOCR) / PaddleOCR models, [OPUS-MT](https://github.com/Helsinki-NLP/Opus-MT) (Helsinki-NLP), [CTranslate2](https://github.com/OpenNMT/CTranslate2), [mss](https://github.com/BoboTiG/python-mss), [pynput](https://github.com/moses-palmer/pynput).

## License

Built by [Makai Maetani](https://github.com/Makai-Maetani). MIT — see [LICENSE](LICENSE). Model licences are those of their respective authors.
