"""Unit tests for ONNX image preprocessing and LaTeX token spacing cleanup."""

import numpy as np
from PIL import Image

from latex_snip.ocr.pix2text_onnx import (
    _normalize_image_for_ocr,
    clean_latex_output,
    preprocess_image,
)


def test_preprocess_image_shape_and_range() -> None:
    img = Image.new("RGB", (200, 80), color=(255, 255, 255))
    tensor = preprocess_image(img, height=384, width=384)
    assert tensor.shape == (1, 3, 384, 384)
    assert tensor.dtype == np.float32
    assert np.allclose(tensor, 1.0, atol=1e-5)


def test_dark_mode_auto_inversion() -> None:
    dark = Image.new("RGB", (100, 40), color=(18, 20, 26))
    normalized = _normalize_image_for_ocr(dark)
    arr = np.asarray(normalized)
    assert arr.mean() > 220


def test_rgba_transparent_composited_on_white() -> None:
    rgba = Image.new("RGBA", (60, 40), color=(0, 0, 0, 0))
    normalized = _normalize_image_for_ocr(rgba)
    assert normalized.mode == "RGB"
    assert np.asarray(normalized).mean() == 255.0


def test_clean_latex_output_spacing() -> None:
    assert (
        clean_latex_output(r"\mathrm { E } = \mathrm { m c } ^ { 2 } + \mathrm { 2 x }")
        == r"\mathrm{E} = \mathrm{m c}^{2} + \mathrm{2 x}"
    )
    assert (
        clean_latex_output(r"\frac { - b \pm \sqrt { b ^ { 2 } - 4 a c } } { 2 a }")
        == r"\frac{- b \pm \sqrt{b^{2} - 4 a c}}{2 a}"
    )
    assert (
        clean_latex_output(r"\int _ { 0 } ^ { \infty } e ^ { - x ^ { 2 } } d x")
        == r"\int_{0}^{\infty} e^{- x^{2}} d x"
    )
    assert clean_latex_output(r"\left ( \frac { x } { y } \right )") == r"\left(\frac{x}{y}\right)"
    assert clean_latex_output(r"\alpha x + \beta y") == r"\alpha x + \beta y"
    assert clean_latex_output(r"\text { hello world }") == r"\text{hello world}"
    assert clean_latex_output("$$x^2 + 1$$") == "x^2 + 1"
