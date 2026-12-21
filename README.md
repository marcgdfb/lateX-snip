# lateX-snip

An offline, Windows-first desktop LaTeX equation snipper powered by local ONNX math OCR (**Pix2Text MFR 1.5**) and **PySide6 (Qt6)**.

Trigger a global hotkey from anywhere on your desktop, freeze all monitors, drag-select a math equation, and get the LaTeX copied straight to your clipboard with a live offline KaTeX preview and editable output. (Note KaTeX visualiser struggles with _{text} but the lateX is correct.)

## Features

- **Global Hotkey + Frozen-Screen Multi-Monitor Snip**: Press `Ctrl+Alt+M` (customizable) to instantly freeze every monitor at native DPI and drag-select any equation without tooltips, videos, or hover states shifting underneath.
- **100% Local Offline ONNX OCR**: Runs `breezedeus/pix2text-mfr-1.5` directly via `onnxruntime` + `tokenizers` (no PyTorch install, no API keys, no cloud calls after initial model download).
- **Compact Preview & Editor Popup**:
  - Auto-copies raw LaTeX to your clipboard the moment recognition finishes.
  - Live offline **KaTeX** rendering as you edit the LaTeX text.
  - One-click copy buttons for **raw**, **`$...$`**, **`$$...$$`**, and **`\begin{equation}`**.
  - Keyboard shortcuts: `Ctrl+Enter` to copy & close, `Esc` to dismiss.
  - Collapsible **session-only history** drawer (stored only in memory — clears on exit).
- **Respectful Background Footprint**: Lives in the system tray, lazy-loads the ONNX model on your first snip, and automatically unloads it after 10 minutes of inactivity (configurable) to free RAM.
- **Pluggable OCR Architecture**: Built around an abstract `OCRBackend` interface so lighter local models or optional cloud VLM providers can be plugged in cleanly.

## Quick Start

Requires [uv](https://docs.astral.sh/uv/) (Python 3.11–3.13 is managed automatically by `uv`).

```powershell
# Install dependencies and create .venv
uv sync

# Run the system tray app
uv run latex-snip

# Run unit tests
uv run pytest

# Lint / check formatting
uv run ruff check src tests
```

On Windows, you can also launch silently (no console window) via:

```powershell
wscript.exe scripts\launch_windows.vbs
```

Or toggle **Start with Windows** directly from the system tray icon menu.

For detailed usage, shortcuts, and troubleshooting, see [USAGE.md](./USAGE.md).

## Architecture

```text
lateX-snip/
├── assets/
│   ├── icon.ico / icon.png     # Tray and window icons
│   └── katex/                  # Bundled offline KaTeX JS, CSS, and fonts
├── scripts/
│   └── launch_windows.vbs      # Silent Windows launcher (no console window)
├── src/latex_snip/
│   ├── app.py                  # QApplication, tray icon, lifecycle orchestration
│   ├── config.py               # JSON config, formatters, Windows autostart
│   ├── hotkey.py               # Win32 RegisterHotKey + Qt native event filter
│   ├── capture/overlay.py      # Multi-monitor frozen-screen DPI-aware snip overlay
│   ├── ocr/
│   │   ├── base.py             # Pluggable OCRBackend interface
│   │   ├── pix2text_onnx.py    # Pure ONNX Runtime runner + HF model downloader
│   │   └── manager.py          # Background QThread worker & idle auto-unload timer
│   └── ui/
│       ├── popup.py            # Preview/editor popup, offline KaTeX view, history
│       └── settings.py         # Hotkey, format, and idle timeout settings dialog
└── tests/                      # Unit tests
```

## Third-Party Licenses & Acknowledgements

- [**KaTeX**](https://katex.org/) (bundled offline in [assets/katex/](./assets/katex/)) — MIT License, see [assets/katex/LICENSE](./assets/katex/LICENSE).
- [**Pix2Text MFR 1.5**](https://huggingface.co/breezedeus/pix2text-mfr-1.5) (ONNX math formula recognition model downloaded at runtime from Hugging Face).
- [**PySide6 / Qt6**](https://doc.qt.io/qtforpython-6/) — LGPL v3 (installed via `uv`, not vendored).
- [**ONNX Runtime**](https://onnxruntime.ai/) & [**Hugging Face Tokenizers**](https://github.com/huggingface/tokenizers) — MIT / Apache-2.0.

## License

MIT — see [LICENSE](./LICENSE).
