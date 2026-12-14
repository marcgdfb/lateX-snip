# Usage Guide

## Starting lateX-snip

Run directly from a terminal:

```powershell
uv run latex-snip
```

Or launch silently in the background with no terminal window on Windows:

```powershell
wscript.exe scripts\launch_windows.vbs
```

Once running, look for the blue **Σ** icon in your Windows system tray.

## Snipping an Equation

1. Press **`Ctrl+Alt+M`** (or click the tray icon / right-click → **Snip Equation**).
2. All connected monitors freeze immediately at native DPI so hover menus, tooltips, and videos stay still.
3. Click and drag a rectangle around the math equation.
   - Press **`Esc`** or **right-click** anywhere to cancel.
4. Release the mouse button:
   - The preview/editor popup opens right away with your snipped thumbnail.
   - On your **very first snip**, the ~120 MB ONNX model (`breezedeus/pix2text-mfr-1.5`) downloads automatically into `%LOCALAPPDATA%\lateX-snip\models\`.
   - Once recognition completes (~0.5–2 seconds on CPU), the LaTeX renders live via offline KaTeX and is **automatically copied** to your clipboard in your default format (`raw` by default).

## Editing & Copying Formats

- Edit the LaTeX directly in the text box — the KaTeX preview updates live as you type.
- Click any format button to copy immediately:
  - **Copy Raw** — `E = mc^{2}`
  - **Copy `$…$`** — `$E = mc^{2}$`
  - **Copy `$$…$$`** — `$$E = mc^{2}$$` (multi-line equations wrap across lines)
  - **Copy `\begin{equation}`** — `\begin{equation} ... \end{equation}`
- Keyboard shortcuts inside the popup:
  - **`Ctrl+Enter`** — Copy in your default format and dismiss the popup.
  - **`Esc`** — Dismiss the popup back to the tray.

## Session History

Click **History (N)** in the popup header to expand the in-memory list of equations captured during the current session (up to 50 items). Click any item to reload its thumbnail and LaTeX for editing or re-copying. History is kept strictly in memory and cleared when you quit `lateX-snip`.

## Memory Management & Settings

Right-click the tray icon → **Settings…** to customize:

- **Global hotkey** (default `Ctrl+Alt+M`)
- **Default copy format** (`raw`, `inline`, `display`, or `equation`)
- **Auto-copy on recognition** toggle
- **Idle model unload timeout** (default `10 min`; set to `0` to keep the model loaded)
- **Start with Windows** (creates/removes an HKCU `Run` entry pointing to `scripts/launch_windows.vbs`)

You can also unload the OCR model manually at any time via tray menu → **Unload Model Now**. Settings are stored in `%LOCALAPPDATA%\lateX-snip\config.json`.

## Adding Another OCR Backend

All OCR engines implement `OCRBackend` in `src/latex_snip/ocr/base.py`:

```python
class OCRBackend(ABC):
    name: str
    is_loaded: bool
    def is_downloaded(self) -> bool: ...
    def load(self, progress_callback=None) -> None: ...
    def predict(self, image: Image.Image) -> str: ...
    def unload(self) -> None: ...
```

To plug in a faster local ONNX model or a cloud VLM API (e.g., Gemini), implement `OCRBackend` and pass it into `OCRManager` in `src/latex_snip/app.py`.

## Troubleshooting

- **Hotkey already in use**: Open **Settings…** from the tray icon and choose another combination (e.g. `Ctrl+Shift+M` or `Alt+Shift+S`).
- **Dark-mode equations**: `lateX-snip` automatically detects dark backgrounds around the snip border and inverts them for the OCR model before inference.
- **Model cache location**: Delete `%LOCALAPPDATA%\lateX-snip\models\` if you ever want to re-download a fresh copy of the ONNX weights.
