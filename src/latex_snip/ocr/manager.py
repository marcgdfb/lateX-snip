"""Background Qt worker for lazy-loaded OCR inference and idle auto-unload."""

from __future__ import annotations

import threading
import traceback
from dataclasses import dataclass

from PIL import Image
from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot

from latex_snip.ocr.base import OCRBackend


@dataclass
class RecognitionRequest:
    request_id: int
    image: Image.Image


class _OCRWorker(QObject):
    """Runs blocking model downloads, loads, inference, and unloads off the UI thread."""

    status_changed = Signal(int, str)
    finished = Signal(int, str)
    failed = Signal(int, str)
    model_state_changed = Signal(bool)

    def __init__(self, backend: OCRBackend) -> None:
        super().__init__()
        self._backend = backend
        self._lock = threading.Lock()
        self._busy = False

    @property
    def is_busy(self) -> bool:
        with self._lock:
            return self._busy

    @Slot(object)
    def process_request(self, req: RecognitionRequest) -> None:
        with self._lock:
            self._busy = True
        try:
            if not self._backend.is_loaded:
                initial_msg = (
                    "Loading OCR model…"
                    if self._backend.is_downloaded()
                    else "Downloading OCR model (first run)…"
                )
                self.status_changed.emit(req.request_id, initial_msg)
                self._backend.load(
                    progress_callback=lambda msg: self.status_changed.emit(req.request_id, msg)
                )
                self.model_state_changed.emit(True)

            self.status_changed.emit(req.request_id, "Recognizing equation…")
            latex = self._backend.predict(req.image)
            self.finished.emit(req.request_id, latex)
        except Exception as exc:
            detail = f"{exc}\n{traceback.format_exc(limit=2)}"
            self.failed.emit(req.request_id, detail.strip())
        finally:
            with self._lock:
                self._busy = False

    @Slot()
    def unload_model(self) -> None:
        with self._lock:
            if self._busy:
                return
            was_loaded = self._backend.is_loaded
            if was_loaded:
                self._backend.unload()
        if was_loaded:
            self.model_state_changed.emit(False)


class OCRManager(QObject):
    """Coordinates lazy loading, queued inference, and idle auto-unloading."""

    status_changed = Signal(int, str)
    recognition_finished = Signal(int, str)
    recognition_failed = Signal(int, str)
    model_state_changed = Signal(bool)

    _request_signal = Signal(object)
    _unload_signal = Signal()

    def __init__(
        self,
        backend: OCRBackend,
        idle_unload_minutes: int = 10,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._backend = backend
        self._idle_minutes = max(0, idle_unload_minutes)
        self._next_request_id = 0

        self._thread = QThread(self)
        self._worker = _OCRWorker(backend)
        self._worker.moveToThread(self._thread)

        self._request_signal.connect(self._worker.process_request)
        self._unload_signal.connect(self._worker.unload_model)
        self._worker.status_changed.connect(self.status_changed)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.model_state_changed.connect(self.model_state_changed)

        self._idle_timer = QTimer(self)
        self._idle_timer.setSingleShot(True)
        self._idle_timer.timeout.connect(self._on_idle_timeout)

        self._thread.start()

    @property
    def backend(self) -> OCRBackend:
        return self._backend

    @property
    def is_loaded(self) -> bool:
        return self._backend.is_loaded

    def set_idle_unload_minutes(self, minutes: int) -> None:
        self._idle_minutes = max(0, int(minutes))
        if self._idle_minutes == 0:
            self._idle_timer.stop()
        elif self._backend.is_loaded and not self._worker.is_busy:
            self._arm_idle_timer()

    def recognize(self, image: Image.Image) -> int:
        """Queue an equation image for OCR and return a request ID."""
        self._idle_timer.stop()
        self._next_request_id += 1
        req_id = self._next_request_id
        self._request_signal.emit(RecognitionRequest(request_id=req_id, image=image.copy()))
        return req_id

    def unload_now(self) -> None:
        self._idle_timer.stop()
        self._unload_signal.emit()

    def shutdown(self) -> None:
        self._idle_timer.stop()
        if self._thread.isRunning():
            self._unload_signal.emit()
            self._thread.quit()
            self._thread.wait(5000)

    def _arm_idle_timer(self) -> None:
        if self._idle_minutes > 0:
            self._idle_timer.start(self._idle_minutes * 60 * 1000)

    @Slot(int, str)
    def _on_finished(self, request_id: int, latex: str) -> None:
        self._arm_idle_timer()
        self.recognition_finished.emit(request_id, latex)

    @Slot(int, str)
    def _on_failed(self, request_id: int, error: str) -> None:
        if self._backend.is_loaded:
            self._arm_idle_timer()
        self.recognition_failed.emit(request_id, error)

    @Slot()
    def _on_idle_timeout(self) -> None:
        if not self._worker.is_busy:
            self._unload_signal.emit()
