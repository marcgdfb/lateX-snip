"""Compact preview/editor popup with live offline KaTeX rendering and session history."""

from __future__ import annotations

import ctypes
import json
import sys
from dataclasses import dataclass
from datetime import datetime

from PIL import Image
from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QKeySequence,
    QPixmap,
    QShortcut,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from latex_snip.config import AppConfig, format_latex, get_assets_dir

MAX_SESSION_HISTORY = 50


@dataclass
class HistoryEntry:
    timestamp: str
    latex: str
    thumbnail: QPixmap


def pil_to_qpixmap(image: Image.Image) -> QPixmap:
    """Convert a PIL Image to QPixmap cleanly."""
    rgb = image.convert("RGB")
    data = rgb.tobytes("raw", "RGB")
    qimg = QImage(data, rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimg.copy())


def _build_katex_html(katex_dir_exists: bool) -> str:
    if katex_dir_exists:
        head_assets = (
            '<link rel="stylesheet" href="katex.min.css">\n'
            '<script src="katex.min.js"></script>'
        )
    else:
        head_assets = ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
{head_assets}
<style>
  html, body {{
    margin: 0;
    padding: 0;
    width: 100%;
    height: 100%;
    background: #141923;
    color: #F3F4F6;
    font-family: "Segoe UI", system-ui, sans-serif;
    overflow: hidden;
  }}
  #container {{
    width: 100%;
    height: 100%;
    box-sizing: border-box;
    padding: 14px 18px;
    display: flex;
    align-items: center;
    justify-content: center;
    overflow: auto;
  }}
  #container.overflow-x {{
    justify-content: flex-start;
  }}
  #container.overflow-y {{
    align-items: flex-start;
  }}
  #scaler {{
    position: relative;
    flex-shrink: 0;
  }}
  #math {{
    display: inline-block;
    padding: 4px 6px;
    box-sizing: border-box;
    font-size: 1.4em;
    line-height: 1.25;
    white-space: nowrap;
    transform-origin: top left;
  }}
  #math .katex-display {{
    margin: 0 !important;
  }}
  .placeholder {{
    color: #7C8798;
    font-size: 13px !important;
    font-style: italic;
    white-space: normal !important;
  }}
  .katex-error {{
    color: #F87171 !important;
    font-family: Consolas, monospace;
    font-size: 12px;
  }}
  #container::-webkit-scrollbar {{
    width: 7px;
    height: 7px;
  }}
  #container::-webkit-scrollbar-track {{
    background: #141923;
  }}
  #container::-webkit-scrollbar-thumb {{
    background: #2C364A;
    border-radius: 4px;
  }}
  #container::-webkit-scrollbar-thumb:hover {{
    background: #3F4E6B;
  }}
  #container::-webkit-scrollbar-corner {{
    background: #141923;
  }}
</style>
</head>
<body>
  <div id="container">
    <div id="scaler">
      <div id="math" class="placeholder">Snip an equation to preview…</div>
    </div>
  </div>
  <script>
    const MIN_SCALE = 0.55;

    function fitMath() {{
      const container = document.getElementById("container");
      const scaler = document.getElementById("scaler");
      const el = document.getElementById("math");
      if (!container || !scaler || !el) {{
        return;
      }}

      container.style.overflow = "hidden";
      el.style.position = "static";
      el.style.transform = "none";
      scaler.style.width = "auto";
      scaler.style.height = "auto";
      scaler.style.overflow = "visible";
      container.classList.remove("overflow-x", "overflow-y");

      if (el.classList.contains("placeholder")) {{
        container.style.overflow = "auto";
        return;
      }}

      const cs = getComputedStyle(container);
      const padX = parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight);
      const padY = parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom);
      const availW = Math.max(40, container.clientWidth - padX);
      const availH = Math.max(40, container.clientHeight - padY);

      const rect = el.getBoundingClientRect();
      const contentW = Math.max(1, Math.ceil(Math.max(rect.width, el.scrollWidth)));
      const contentH = Math.max(1, Math.ceil(Math.max(rect.height, el.scrollHeight)));

      let scale = Math.min(1, availW / contentW, availH / contentH);
      if (scale < MIN_SCALE) {{
        scale = MIN_SCALE;
      }}

      const scaledW = Math.ceil(contentW * scale);
      const scaledH = Math.ceil(contentH * scale);

      if (scale < 0.999) {{
        el.style.position = "absolute";
        el.style.top = "0";
        el.style.left = "0";
        el.style.transform = "scale(" + scale.toFixed(4) + ")";
        scaler.style.width = scaledW + "px";
        scaler.style.height = scaledH + "px";
        scaler.style.overflow = "hidden";
      }}

      if (scaledW > availW) {{
        container.classList.add("overflow-x");
      }}
      if (scaledH > availH) {{
        container.classList.add("overflow-y");
      }}
      container.style.overflow = "auto";
    }}

    window.renderLatex = function(tex, placeholder) {{
      const el = document.getElementById("math");
      if (!tex || !tex.trim()) {{
        el.className = "placeholder";
        el.textContent = placeholder || "Snip an equation to preview…";
        fitMath();
        return;
      }}
      el.className = "";
      if (typeof window.katex !== "undefined") {{
        try {{
          window.katex.render(tex, el, {{
            displayMode: true,
            throwOnError: false,
            strict: false,
            trust: false
          }});
        }} catch (err) {{
          el.className = "katex-error";
          el.textContent = String(err);
        }}
      }} else {{
        el.textContent = tex;
      }}
      requestAnimationFrame(fitMath);
      if (document.fonts && document.fonts.ready) {{
        document.fonts.ready.then(fitMath);
      }}
    }};

    const containerEl = document.getElementById("container");
    if (typeof ResizeObserver !== "undefined" && containerEl) {{
      new ResizeObserver(fitMath).observe(containerEl);
    }}
    window.addEventListener("resize", fitMath);
  </script>
</body>
</html>
"""


_POPUP_STYLESHEET = """
QWidget#SnipPopup {
    background-color: #0F131B;
    color: #E5E7EB;
    font-family: "Segoe UI", system-ui, sans-serif;
}
QLabel#TitleLabel {
    font-size: 13px;
    font-weight: 600;
    color: #F9FAFB;
}
QLabel#StatusPill {
    font-size: 11px;
    padding: 3px 10px;
    border-radius: 10px;
    background-color: #1F2937;
    color: #93C5FD;
}
QLabel#StatusPill[state="ok"] {
    background-color: #123226;
    color: #6EE7B7;
}
QLabel#StatusPill[state="error"] {
    background-color: #3A1820;
    color: #FCA5A5;
}
QFrame#Card {
    background-color: #141923;
    border: 1px solid #242C3D;
    border-radius: 8px;
}
QLabel#SectionLabel {
    color: #8B95A5;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.4px;
}
QPlainTextEdit#LatexEditor {
    background-color: #141923;
    color: #F3F4F6;
    border: 1px solid #273043;
    border-radius: 8px;
    padding: 8px 10px;
    selection-background-color: #3B82F6;
}
QPlainTextEdit#LatexEditor:focus {
    border-color: #4F8CFF;
}
QPushButton {
    background-color: #1B2230;
    color: #E5E7EB;
    border: 1px solid #2A3346;
    border-radius: 6px;
    padding: 6px 11px;
    font-size: 12px;
}
QPushButton:hover {
    background-color: #242E40;
    border-color: #3B4963;
}
QPushButton:pressed {
    background-color: #171D29;
}
QPushButton#PrimaryCopyBtn {
    background-color: #2563EB;
    border-color: #3B82F6;
    color: #FFFFFF;
    font-weight: 600;
}
QPushButton#PrimaryCopyBtn:hover {
    background-color: #1D4ED8;
}
QPushButton#HeaderBtn {
    padding: 4px 9px;
    font-size: 11px;
}
QListWidget#HistoryList {
    background-color: #141923;
    border: 1px solid #242C3D;
    border-radius: 8px;
    padding: 4px;
    color: #E5E7EB;
    font-family: Consolas, "Cascadia Code", monospace;
    font-size: 11px;
}
QListWidget#HistoryList::item {
    padding: 6px 8px;
    border-radius: 5px;
}
QListWidget#HistoryList::item:selected {
    background-color: #24324A;
    color: #FFFFFF;
}
QListWidget#HistoryList::item:hover {
    background-color: #1D2534;
}
"""


class SnipPopup(QWidget):
    """Compact floating preview/editor popup with KaTeX rendering and in-memory history."""

    snip_again_requested = Signal()
    settings_requested = Signal()

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._active_request_id: int | None = None
        self._current_pixmap: QPixmap | None = None
        self._history: list[HistoryEntry] = []
        self._katex_ready = False
        self._pending_preview: tuple[str, str] | None = None

        self.setObjectName("SnipPopup")
        self.setWindowTitle("lateX-snip")
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setMinimumSize(600, 500)
        self.resize(740, 580)
        self.setStyleSheet(_POPUP_STYLESHEET)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(80)
        self._preview_timer.timeout.connect(self._flush_katex_preview)

        self._build_ui()
        self._setup_shortcuts()
        self._apply_default_format_highlight()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # --- Header row ---
        header = QHBoxLayout()
        header.setSpacing(8)
        title = QLabel("lateX-snip", self)
        title.setObjectName("TitleLabel")
        self._status_pill = QLabel("Ready", self)
        self._status_pill.setObjectName("StatusPill")

        self._snip_btn = QPushButton("Snip Again", self)
        self._snip_btn.setObjectName("HeaderBtn")
        self._snip_btn.clicked.connect(self._on_snip_again)

        self._history_btn = QPushButton("History (0)", self)
        self._history_btn.setObjectName("HeaderBtn")
        self._history_btn.setCheckable(True)
        self._history_btn.toggled.connect(self._on_toggle_history)

        settings_btn = QPushButton("Settings", self)
        settings_btn.setObjectName("HeaderBtn")
        settings_btn.clicked.connect(self.settings_requested.emit)

        header.addWidget(title)
        header.addWidget(self._status_pill)
        header.addStretch(1)
        header.addWidget(self._snip_btn)
        header.addWidget(self._history_btn)
        header.addWidget(settings_btn)
        root.addLayout(header)

        # --- Snipped image preview card ---
        img_card = QFrame(self)
        img_card.setObjectName("Card")
        img_layout = QVBoxLayout(img_card)
        img_layout.setContentsMargins(10, 8, 10, 8)
        img_layout.setSpacing(4)

        img_lbl_hdr = QLabel("SNIPPED IMAGE", img_card)
        img_lbl_hdr.setObjectName("SectionLabel")
        self._thumb_label = QLabel("No snip yet", img_card)
        self._thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._thumb_label.setMinimumHeight(52)
        self._thumb_label.setMaximumHeight(110)
        self._thumb_label.setStyleSheet("color: #6B7280; font-size: 12px;")
        img_layout.addWidget(img_lbl_hdr)
        img_layout.addWidget(self._thumb_label)
        root.addWidget(img_card)

        # --- Rendered KaTeX preview card ---
        preview_card = QFrame(self)
        preview_card.setObjectName("Card")
        preview_card.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        preview_layout = QVBoxLayout(preview_card)
        preview_layout.setContentsMargins(10, 8, 10, 8)
        preview_layout.setSpacing(4)

        preview_hdr = QLabel("RENDERED PREVIEW (OFFLINE KATEX)", preview_card)
        preview_hdr.setObjectName("SectionLabel")
        self._katex_view = QWebEngineView(preview_card)
        self._katex_view.setMinimumHeight(190)
        self._katex_view.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self._katex_view.page().setBackgroundColor(QColor("#141923"))
        self._katex_view.loadFinished.connect(self._on_katex_loaded)
        self._load_katex_page()

        preview_layout.addWidget(preview_hdr)
        preview_layout.addWidget(self._katex_view, 1)
        root.addWidget(preview_card, 1)

        # --- Editable LaTeX text box ---
        editor_hdr = QLabel(
            "LATEX  (edit live • Ctrl+Enter to copy & close • Esc to dismiss)",
            self,
        )
        editor_hdr.setObjectName("SectionLabel")
        root.addWidget(editor_hdr)

        self._editor = QPlainTextEdit(self)
        self._editor.setObjectName("LatexEditor")
        editor_font = QFont("Cascadia Code", 11)
        editor_font.setStyleHint(QFont.StyleHint.Monospace)
        self._editor.setFont(editor_font)
        self._editor.setMinimumHeight(84)
        self._editor.setMaximumHeight(130)
        self._editor.setPlaceholderText("Recognized LaTeX will appear here…")
        self._editor.textChanged.connect(self._preview_timer.start)
        root.addWidget(self._editor)

        # --- Copy format action buttons ---
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self._copy_buttons: dict[str, QPushButton] = {}
        button_specs = [
            ("raw", "Copy Raw"),
            ("inline", "Copy $…$"),
            ("display", "Copy $$…$$"),
            ("equation", "Copy \\begin{equation}"),
        ]
        for fmt_key, label in button_specs:
            btn = QPushButton(label, self)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.clicked.connect(lambda _checked=False, k=fmt_key: self.copy_format(k))
            self._copy_buttons[fmt_key] = btn
            btn_row.addWidget(btn)
        root.addLayout(btn_row)

        # --- Collapsible session history panel (in-memory only) ---
        self._history_panel = QWidget(self)
        hist_layout = QVBoxLayout(self._history_panel)
        hist_layout.setContentsMargins(0, 4, 0, 0)
        hist_layout.setSpacing(6)

        hist_hdr_row = QHBoxLayout()
        hist_lbl = QLabel("SESSION HISTORY (IN-MEMORY ONLY)", self._history_panel)
        hist_lbl.setObjectName("SectionLabel")
        clear_btn = QPushButton("Clear", self._history_panel)
        clear_btn.setObjectName("HeaderBtn")
        clear_btn.clicked.connect(self.clear_history)
        hist_hdr_row.addWidget(hist_lbl)
        hist_hdr_row.addStretch(1)
        hist_hdr_row.addWidget(clear_btn)
        hist_layout.addLayout(hist_hdr_row)

        self._history_list = QListWidget(self._history_panel)
        self._history_list.setObjectName("HistoryList")
        self._history_list.setMaximumHeight(130)
        self._history_list.itemClicked.connect(self._on_history_item_clicked)
        hist_layout.addWidget(self._history_list)

        self._history_panel.setVisible(False)
        root.addWidget(self._history_panel)

    def _load_katex_page(self) -> None:
        katex_dir = get_assets_dir() / "katex"
        has_assets = (katex_dir / "katex.min.js").is_file() and (
            katex_dir / "katex.min.css"
        ).is_file()
        base_url = QUrl.fromLocalFile(str(katex_dir.resolve()) + "/")
        self._katex_view.setHtml(_build_katex_html(has_assets), base_url)

    def _setup_shortcuts(self) -> None:
        esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        esc.activated.connect(self.hide)

        copy_close = QShortcut(QKeySequence("Ctrl+Return"), self)
        copy_close.activated.connect(self._copy_default_and_close)

        copy_close_enter = QShortcut(QKeySequence("Ctrl+Enter"), self)
        copy_close_enter.activated.connect(self._copy_default_and_close)

    def update_config(self, config: AppConfig) -> None:
        self._config = config
        self._apply_default_format_highlight()

    def _apply_default_format_highlight(self) -> None:
        for fmt_key, btn in self._copy_buttons.items():
            is_default = fmt_key == self._config.default_format
            btn.setObjectName("PrimaryCopyBtn" if is_default else "")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def show_loading(self, request_id: int, image: Image.Image) -> None:
        """Display the snipped image immediately while OCR runs in the background."""
        self._active_request_id = request_id
        self._current_pixmap = pil_to_qpixmap(image)
        self._set_thumbnail(self._current_pixmap)
        self._editor.blockSignals(True)
        self._editor.setPlainText("")
        self._editor.blockSignals(False)
        self._render_katex("", "Recognizing equation…")
        self._set_status("Recognizing…", state="busy")
        self.show_and_focus()

    def update_status(self, request_id: int, message: str) -> None:
        if request_id != self._active_request_id:
            return
        self._set_status(message, state="busy")
        self._render_katex("", message)

    def show_result(self, request_id: int, latex: str) -> None:
        if request_id != self._active_request_id:
            return

        self._editor.blockSignals(True)
        self._editor.setPlainText(latex)
        self._editor.blockSignals(False)
        self._render_katex(latex)

        if self._current_pixmap is not None and latex.strip():
            self._append_history(
                HistoryEntry(
                    timestamp=datetime.now().strftime("%H:%M:%S"),
                    latex=latex,
                    thumbnail=self._current_pixmap,
                )
            )

        if self._config.auto_copy and latex.strip():
            self.copy_format(self._config.default_format)
        else:
            self._set_status("Recognized", state="ok")

        self._editor.setFocus()

    def show_error(self, request_id: int, error_message: str) -> None:
        if request_id != self._active_request_id:
            return
        first_line = error_message.splitlines()[0] if error_message else "Recognition failed"
        self._set_status("OCR error", state="error")
        self._render_katex("", f"Error: {first_line}")

    def show_and_focus(self) -> None:
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        if sys.platform == "win32":
            # Briefly pulse TOPMOST -> NOTOPMOST so the window surfaces reliably after a snip
            # while remaining a normal non-persistent window that drops behind when clicked off.
            hwnd = ctypes.c_void_p(int(self.winId()))
            swp_flags = 0x0001 | 0x0002 | 0x0040  # SWP_NOSIZE | SWP_NOMOVE | SWP_SHOWWINDOW
            user32 = ctypes.windll.user32
            user32.SetWindowPos(hwnd, ctypes.c_void_p(-1), 0, 0, 0, 0, swp_flags)  # HWND_TOPMOST
            user32.SetWindowPos(hwnd, ctypes.c_void_p(-2), 0, 0, 0, 0, swp_flags)  # HWND_NOTOPMOST
        self.raise_()
        self.activateWindow()

    def copy_format(self, fmt: str) -> str:
        raw = self._editor.toPlainText().strip()
        if not raw:
            self._set_status("Nothing to copy", state="error")
            return ""
        formatted = format_latex(raw, fmt)
        QGuiApplication.clipboard().setText(formatted)
        label_map = {
            "raw": "raw LaTeX",
            "inline": "$…$",
            "display": "$$…$$",
            "equation": "\\begin{equation}",
        }
        self._set_status(f"Copied {label_map.get(fmt, fmt)} ✓", state="ok")
        return formatted

    def _copy_default_and_close(self) -> None:
        if self.copy_format(self._config.default_format):
            self.hide()

    def _on_snip_again(self) -> None:
        self.hide()
        QTimer.singleShot(80, self.snip_again_requested.emit)

    def _set_thumbnail(self, pixmap: QPixmap) -> None:
        max_w = max(480, self.width() - 56)
        scaled = pixmap.scaled(
            QSize(max_w, 100),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._thumb_label.setPixmap(scaled)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if self._current_pixmap is not None:
            self._set_thumbnail(self._current_pixmap)

    def _set_status(self, text: str, state: str = "busy") -> None:
        self._status_pill.setText(text)
        self._status_pill.setProperty("state", state)
        self._status_pill.style().unpolish(self._status_pill)
        self._status_pill.style().polish(self._status_pill)

    def _on_katex_loaded(self, ok: bool) -> None:
        self._katex_ready = ok
        if ok and self._pending_preview is not None:
            tex, placeholder = self._pending_preview
            self._pending_preview = None
            self._render_katex(tex, placeholder)

    def _flush_katex_preview(self) -> None:
        self._render_katex(self._editor.toPlainText())

    def _render_katex(self, tex: str, placeholder: str = "Snip an equation to preview…") -> None:
        if not self._katex_ready:
            self._pending_preview = (tex, placeholder)
            return
        js = f"window.renderLatex({json.dumps(tex)}, {json.dumps(placeholder)});"
        self._katex_view.page().runJavaScript(js)

    def _append_history(self, entry: HistoryEntry) -> None:
        self._history.insert(0, entry)
        if len(self._history) > MAX_SESSION_HISTORY:
            self._history.pop()
        self._refresh_history_list()

    def _refresh_history_list(self) -> None:
        self._history_list.clear()
        for idx, entry in enumerate(self._history):
            one_line = " ".join(entry.latex.splitlines())
            preview = one_line if len(one_line) <= 68 else one_line[:65] + "…"
            item = QListWidgetItem(f"[{entry.timestamp}]  {preview}")
            item.setData(Qt.ItemDataRole.UserRole, idx)
            self._history_list.addItem(item)
        self._history_btn.setText(f"History ({len(self._history)})")

    def _on_toggle_history(self, checked: bool) -> None:
        self._history_panel.setVisible(checked)
        delta = 150 if checked else -150
        self.resize(self.width(), max(self.minimumHeight(), self.height() + delta))

    def _on_history_item_clicked(self, item: QListWidgetItem) -> None:
        idx = int(item.data(Qt.ItemDataRole.UserRole))
        if 0 <= idx < len(self._history):
            entry = self._history[idx]
            self._current_pixmap = entry.thumbnail
            self._set_thumbnail(entry.thumbnail)
            self._editor.blockSignals(True)
            self._editor.setPlainText(entry.latex)
            self._editor.blockSignals(False)
            self._render_katex(entry.latex)
            self._set_status(f"Loaded from {entry.timestamp}", state="ok")

    def clear_history(self) -> None:
        self._history.clear()
        self._refresh_history_list()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        """Hide to tray instead of quitting the application."""
        event.ignore()
        self.hide()
