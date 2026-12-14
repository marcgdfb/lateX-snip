"""Main Qt application entry point, system tray icon, and lifecycle orchestration."""

from __future__ import annotations

import sys

from PIL import Image
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from latex_snip.capture.overlay import SnipController
from latex_snip.config import (
    AppConfig,
    get_assets_dir,
    is_autostart_enabled,
    is_autostart_supported,
    load_config,
    save_config,
    set_autostart,
)
from latex_snip.hotkey import GlobalHotkeyManager
from latex_snip.ocr.manager import OCRManager
from latex_snip.ocr.pix2text_onnx import Pix2TextMFRBackend
from latex_snip.ui.popup import SnipPopup
from latex_snip.ui.settings import SettingsDialog


def load_app_icon() -> QIcon:
    """Load assets/icon.png or icon.ico, falling back to a crisp drawn badge icon."""
    assets = get_assets_dir()
    for candidate in ("icon.ico", "icon.png"):
        path = assets / candidate
        if path.is_file():
            return QIcon(str(path))

    # Fallback programmatic icon (64x64 rounded dark-blue badge with Σ)
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#2563EB"))
    painter.drawRoundedRect(4, 4, 56, 56, 14, 14)
    painter.setPen(QColor("#FFFFFF"))
    font = QFont("Cambria Math", 34, QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "Σ")
    painter.end()
    return QIcon(pixmap)


class LatexSnipApp:
    """Orchestrates tray icon, global hotkey, frozen-screen snip, OCR worker, and UI."""

    def __init__(self, qt_app: QApplication) -> None:
        self._app = qt_app
        self._app.setApplicationName("lateX-snip")
        self._app.setQuitOnLastWindowClosed(False)

        self._icon = load_app_icon()
        self._app.setWindowIcon(self._icon)

        self._config: AppConfig = load_config()
        self._backend = Pix2TextMFRBackend(repo_id=self._config.model_repo_id)
        self._ocr = OCRManager(
            backend=self._backend,
            idle_unload_minutes=self._config.idle_unload_minutes,
        )
        self._hotkey = GlobalHotkeyManager()
        self._snipper = SnipController()
        self._popup = SnipPopup(self._config)
        self._popup.setWindowIcon(self._icon)

        self._build_tray()
        self._connect_signals()
        self._register_initial_hotkey()

    def _build_tray(self) -> None:
        self._tray = QSystemTrayIcon(self._icon, self._app)
        self._menu = QMenu()

        self._snip_action = QAction(f"Snip Equation ({self._config.hotkey})", self._menu)
        self._snip_action.triggered.connect(self.trigger_snip)
        self._menu.addAction(self._snip_action)

        self._show_popup_action = QAction("Show Preview Window", self._menu)
        self._show_popup_action.triggered.connect(self._popup.show_and_focus)
        self._menu.addAction(self._show_popup_action)

        self._menu.addSeparator()

        self._model_status_action = QAction("Model: Unloaded (lazy)", self._menu)
        self._model_status_action.setEnabled(False)
        self._menu.addAction(self._model_status_action)

        self._unload_action = QAction("Unload Model Now", self._menu)
        self._unload_action.setEnabled(False)
        self._unload_action.triggered.connect(self._ocr.unload_now)
        self._menu.addAction(self._unload_action)

        self._menu.addSeparator()

        if is_autostart_supported():
            self._autostart_action = QAction("Start with Windows", self._menu)
            self._autostart_action.setCheckable(True)
            self._autostart_action.setChecked(is_autostart_enabled())
            self._autostart_action.toggled.connect(self._on_toggle_autostart)
            self._menu.addAction(self._autostart_action)
        else:
            self._autostart_action = None

        self._settings_action = QAction("Settings…", self._menu)
        self._settings_action.triggered.connect(self.open_settings)
        self._menu.addAction(self._settings_action)

        self._menu.addSeparator()

        quit_action = QAction("Quit lateX-snip", self._menu)
        quit_action.triggered.connect(self.quit)
        self._menu.addAction(quit_action)

        self._tray.setContextMenu(self._menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._update_tray_tooltip()
        self._tray.show()

    def _connect_signals(self) -> None:
        self._hotkey.triggered.connect(self.trigger_snip)
        self._snipper.snipped.connect(self._on_image_snipped)

        self._ocr.status_changed.connect(self._popup.update_status)
        self._ocr.recognition_finished.connect(self._popup.show_result)
        self._ocr.recognition_failed.connect(self._popup.show_error)
        self._ocr.model_state_changed.connect(self._on_model_state_changed)

        self._popup.snip_again_requested.connect(self.trigger_snip)
        self._popup.settings_requested.connect(self.open_settings)

    def _register_initial_hotkey(self) -> None:
        ok, err = self._hotkey.register(self._config.hotkey)
        if not ok and err:
            QTimer.singleShot(
                400,
                lambda: self._tray.showMessage(
                    "lateX-snip",
                    err,
                    QSystemTrayIcon.MessageIcon.Warning,
                    5000,
                ),
            )
        else:
            QTimer.singleShot(
                350,
                lambda: self._tray.showMessage(
                    "lateX-snip ready",
                    f"Press {self._config.hotkey} to snip a LaTeX equation.",
                    QSystemTrayIcon.MessageIcon.Information,
                    3000,
                ),
            )

    def _update_tray_tooltip(self) -> None:
        state = "model loaded" if self._ocr.is_loaded else "model idle/unloaded"
        self._tray.setToolTip(f"lateX-snip ({self._config.hotkey}) — {state}")
        self._snip_action.setText(f"Snip Equation ({self._config.hotkey})")

    def trigger_snip(self) -> None:
        """Hide the popup if visible, then freeze all monitors for region snipping."""
        if self._popup.isVisible():
            self._popup.hide()
            QTimer.singleShot(70, self._snipper.start_snip)
        else:
            self._snipper.start_snip()

    def _on_image_snipped(self, image: Image.Image) -> None:
        req_id = self._ocr.recognize(image)
        self._popup.show_loading(req_id, image)

    def _on_model_state_changed(self, loaded: bool) -> None:
        self._model_status_action.setText(
            "Model: Loaded in RAM" if loaded else "Model: Unloaded (lazy)"
        )
        self._unload_action.setEnabled(loaded)
        self._update_tray_tooltip()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.trigger_snip()

    def _on_toggle_autostart(self, enabled: bool) -> None:
        try:
            set_autostart(enabled)
        except OSError as exc:
            self._tray.showMessage(
                "lateX-snip",
                f"Could not update Start with Windows setting: {exc}",
                QSystemTrayIcon.MessageIcon.Warning,
                4000,
            )
            if self._autostart_action is not None:
                self._autostart_action.blockSignals(True)
                self._autostart_action.setChecked(is_autostart_enabled())
                self._autostart_action.blockSignals(False)

    def open_settings(self) -> None:
        parent = self._popup if self._popup.isVisible() else None
        dialog = SettingsDialog(self._config, parent=parent)
        if dialog.exec() != SettingsDialog.DialogCode.Accepted:
            return

        new_cfg = dialog.result_config
        if new_cfg.hotkey != self._config.hotkey:
            ok, err = self._hotkey.register(new_cfg.hotkey)
            if not ok:
                self._tray.showMessage(
                    "lateX-snip",
                    err,
                    QSystemTrayIcon.MessageIcon.Warning,
                    5000,
                )
                new_cfg = AppConfig(
                    hotkey=self._config.hotkey,
                    default_format=new_cfg.default_format,
                    idle_unload_minutes=new_cfg.idle_unload_minutes,
                    model_repo_id=new_cfg.model_repo_id,
                    auto_copy=new_cfg.auto_copy,
                ).normalized()

        self._config = new_cfg
        save_config(self._config)
        self._popup.update_config(self._config)
        self._ocr.set_idle_unload_minutes(self._config.idle_unload_minutes)
        self._update_tray_tooltip()

        if is_autostart_supported():
            try:
                set_autostart(dialog.autostart_enabled)
                if self._autostart_action is not None:
                    self._autostart_action.blockSignals(True)
                    self._autostart_action.setChecked(dialog.autostart_enabled)
                    self._autostart_action.blockSignals(False)
            except OSError:
                pass

    def quit(self) -> None:
        self._hotkey.unregister()
        self._snipper.cancel()
        self._ocr.shutdown()
        self._tray.hide()
        self._app.quit()


def main() -> int:
    # Enable sharp per-monitor DPI scaling on Windows
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    qt_app = QApplication(sys.argv)
    controller = LatexSnipApp(qt_app)
    qt_app.aboutToQuit.connect(controller._hotkey.unregister)
    return qt_app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
