"""Lightweight Settings dialog for hotkey, format, idle timeout, and Windows autostart."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from latex_snip.config import (
    AppConfig,
    is_autostart_enabled,
    is_autostart_supported,
)
from latex_snip.hotkey import canonicalize_hotkey, parse_hotkey

_FORMAT_CHOICES = [
    ("raw", "Raw LaTeX  (e.g. \\frac{a}{b})"),
    ("inline", "Inline math  ($...$)"),
    ("display", "Display math  ($$...$$)"),
    ("equation", "LaTeX environment  (\\begin{equation})"),
]

_QT_KEY_NAMES: dict[int, str] = {
    Qt.Key.Key_Space: "Space",
    Qt.Key.Key_Tab: "Tab",
    Qt.Key.Key_Return: "Enter",
    Qt.Key.Key_Enter: "Enter",
    Qt.Key.Key_Backspace: "Backspace",
    Qt.Key.Key_Delete: "Delete",
    Qt.Key.Key_Insert: "Insert",
    Qt.Key.Key_Home: "Home",
    Qt.Key.Key_End: "End",
    Qt.Key.Key_PageUp: "PageUp",
    Qt.Key.Key_PageDown: "PageDown",
    Qt.Key.Key_Up: "Up",
    Qt.Key.Key_Down: "Down",
    Qt.Key.Key_Left: "Left",
    Qt.Key.Key_Right: "Right",
    Qt.Key.Key_Print: "PrintScreen",
}

_MODIFIER_ONLY_KEYS = {
    Qt.Key.Key_Control,
    Qt.Key.Key_Shift,
    Qt.Key.Key_Alt,
    Qt.Key.Key_AltGr,
    Qt.Key.Key_Meta,
    Qt.Key.Key_Super_L,
    Qt.Key.Key_Super_R,
}


class HotkeyRecorderEdit(QLineEdit):
    """Line edit that captures key combinations when focused."""

    def __init__(self, initial: str = "", parent: QWidget | None = None) -> None:
        super().__init__(initial, parent)
        self.setReadOnly(True)
        self.setPlaceholderText("Click and press a shortcut (e.g. Ctrl+Alt+M)")

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        key = Qt.Key(event.key())
        if key in _MODIFIER_ONLY_KEYS or key == Qt.Key.Key_unknown:
            return
        if key == Qt.Key.Key_Escape:
            self.clearFocus()
            return

        mods = event.modifiers()
        parts: list[str] = []
        if mods & Qt.KeyboardModifier.ControlModifier:
            parts.append("Ctrl")
        if mods & Qt.KeyboardModifier.AltModifier:
            parts.append("Alt")
        if mods & Qt.KeyboardModifier.ShiftModifier:
            parts.append("Shift")
        if mods & Qt.KeyboardModifier.MetaModifier:
            parts.append("Win")

        key_name: str | None = None
        if Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
            key_name = chr(key.value)
        elif Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
            key_name = chr(key.value)
        elif Qt.Key.Key_F1 <= key <= Qt.Key.Key_F24:
            key_name = f"F{key.value - Qt.Key.Key_F1.value + 1}"
        elif key in _QT_KEY_NAMES:
            key_name = _QT_KEY_NAMES[key]

        if not parts or not key_name:
            return

        candidate = "+".join([*parts, key_name])
        try:
            self.setText(canonicalize_hotkey(candidate))
        except ValueError:
            pass


class SettingsDialog(QDialog):
    """Modal dialog to configure hotkey, auto-copy format, idle timeout, and autostart."""

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._initial_config = config
        self._result_config = config
        self._autostart_value = is_autostart_enabled()

        self.setWindowTitle("lateX-snip Settings")
        self.setMinimumWidth(420)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(18, 18, 18, 16)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        # Global hotkey row
        hk_row = QHBoxLayout()
        self._hotkey_edit = HotkeyRecorderEdit(config.hotkey, self)
        reset_hk_btn = QPushButton("Default", self)
        reset_hk_btn.setFixedWidth(68)
        reset_hk_btn.clicked.connect(lambda: self._hotkey_edit.setText("Ctrl+Alt+M"))
        hk_row.addWidget(self._hotkey_edit, 1)
        hk_row.addWidget(reset_hk_btn)
        form.addRow("Global hotkey:", hk_row)

        # Default copy format
        self._format_combo = QComboBox(self)
        for fmt_key, label in _FORMAT_CHOICES:
            self._format_combo.addItem(label, fmt_key)
        idx = self._format_combo.findData(config.default_format)
        if idx >= 0:
            self._format_combo.setCurrentIndex(idx)
        form.addRow("Default copy format:", self._format_combo)

        # Auto-copy checkbox
        self._auto_copy_cb = QCheckBox("Automatically copy recognized LaTeX to clipboard", self)
        self._auto_copy_cb.setChecked(config.auto_copy)
        form.addRow("", self._auto_copy_cb)

        # Idle model unload spinbox
        self._idle_spin = QSpinBox(self)
        self._idle_spin.setRange(0, 120)
        self._idle_spin.setValue(config.idle_unload_minutes)
        self._idle_spin.setSuffix(" min")
        self._idle_spin.setSpecialValueText("Never (keep loaded)")
        form.addRow("Unload model after idle:", self._idle_spin)

        # Windows autostart
        self._autostart_cb: QCheckBox | None = None
        if is_autostart_supported():
            self._autostart_cb = QCheckBox("Start lateX-snip when Windows starts", self)
            self._autostart_cb.setChecked(self._autostart_value)
            form.addRow("Startup:", self._autostart_cb)

        layout.addLayout(form)

        note = QLabel(
            "Model weights are cached locally in %LOCALAPPDATA%\\lateX-snip\\models "
            "and unloaded automatically after the idle timeout.",
            self,
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #8B95A5; font-size: 11px;")
        layout.addWidget(note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @property
    def result_config(self) -> AppConfig:
        return self._result_config

    @property
    def autostart_enabled(self) -> bool:
        return self._autostart_value

    def _on_save(self) -> None:
        hk_raw = self._hotkey_edit.text().strip()
        try:
            parse_hotkey(hk_raw)
            hotkey = canonicalize_hotkey(hk_raw)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid Hotkey", str(exc))
            return

        self._result_config = AppConfig(
            hotkey=hotkey,
            default_format=str(self._format_combo.currentData()),
            idle_unload_minutes=self._idle_spin.value(),
            model_repo_id=self._initial_config.model_repo_id,
            auto_copy=self._auto_copy_cb.isChecked(),
        ).normalized()

        if self._autostart_cb is not None:
            self._autostart_value = self._autostart_cb.isChecked()

        self.accept()
