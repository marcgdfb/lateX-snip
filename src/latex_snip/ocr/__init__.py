"""Pluggable OCR backend interfaces, ONNX engine, and worker management."""

from latex_snip.ocr.base import OCRBackend
from latex_snip.ocr.manager import OCRManager
from latex_snip.ocr.pix2text_onnx import Pix2TextMFRBackend

__all__ = ["OCRBackend", "OCRManager", "Pix2TextMFRBackend"]
