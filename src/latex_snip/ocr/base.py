"""Abstract interface for pluggable LaTeX OCR backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable

from PIL import Image

ProgressCallback = Callable[[str], None]


class OCRBackend(ABC):
    """Base interface implemented by local ONNX or future cloud OCR engines."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable backend/model name."""

    @property
    @abstractmethod
    def is_loaded(self) -> bool:
        """Whether model weights/sessions are currently resident in memory."""

    @abstractmethod
    def is_downloaded(self) -> bool:
        """Whether required local model files are already cached on disk."""

    @abstractmethod
    def load(self, progress_callback: ProgressCallback | None = None) -> None:
        """Download (if needed) and load the model into memory."""

    @abstractmethod
    def predict(self, image: Image.Image) -> str:
        """Recognize a cropped equation image and return raw LaTeX."""

    @abstractmethod
    def unload(self) -> None:
        """Release model weights/sessions from memory."""
