"""Unit tests for OCRManager lazy loading and unload lifecycle."""

from PIL import Image
from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

from latex_snip.ocr.base import OCRBackend, ProgressCallback
from latex_snip.ocr.manager import OCRManager


class FakeBackend(OCRBackend):
    def __init__(self) -> None:
        self._loaded = False
        self.load_calls = 0
        self.unload_calls = 0

    @property
    def name(self) -> str:
        return "FakeBackend"

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def is_downloaded(self) -> bool:
        return True

    def load(self, progress_callback: ProgressCallback | None = None) -> None:
        self.load_calls += 1
        if progress_callback:
            progress_callback("Loading fake…")
        self._loaded = True

    def predict(self, image: Image.Image) -> str:
        return f"w={image.width},h={image.height}"

    def unload(self) -> None:
        self.unload_calls += 1
        self._loaded = False


def test_ocr_manager_lazy_load_and_manual_unload() -> None:
    app = QCoreApplication.instance() or QCoreApplication([])
    backend = FakeBackend()
    manager = OCRManager(backend=backend, idle_unload_minutes=10)

    try:
        assert not backend.is_loaded
        results: list[tuple[int, str]] = []
        states: list[bool] = []
        loop = QEventLoop()

        def on_finished(req_id: int, latex: str) -> None:
            results.append((req_id, latex))
            loop.quit()

        manager.recognition_finished.connect(on_finished)
        manager.model_state_changed.connect(states.append)

        img = Image.new("RGB", (64, 32), "white")
        req_id = manager.recognize(img)
        if not results:
            QTimer.singleShot(3000, loop.quit)
            loop.exec()

        assert results == [(req_id, "w=64,h=32")]
        assert backend.load_calls == 1
        assert backend.is_loaded
        assert states == [True]

        # Test explicit unload releases model on worker thread
        unload_loop = QEventLoop()

        def on_state(loaded: bool) -> None:
            if not loaded:
                unload_loop.quit()

        manager.model_state_changed.connect(on_state)
        manager.unload_now()
        if backend.is_loaded:
            QTimer.singleShot(3000, unload_loop.quit)
            unload_loop.exec()

        assert backend.unload_calls == 1
        assert not backend.is_loaded
        assert states == [True, False]
    finally:
        manager.shutdown()
        app.processEvents()
