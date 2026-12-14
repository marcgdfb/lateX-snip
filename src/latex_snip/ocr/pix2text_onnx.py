"""Pure ONNX Runtime math OCR backend for breezedeus/pix2text-mfr-1.5 (zero PyTorch)."""

from __future__ import annotations

import gc
import json
import os
import re
from pathlib import Path

import numpy as np
import onnxruntime as ort
from huggingface_hub import hf_hub_download
from PIL import Image, ImageOps
from tokenizers import Tokenizer

from latex_snip.config import DEFAULT_MODEL_REPO, get_models_dir
from latex_snip.ocr.base import OCRBackend, ProgressCallback

REQUIRED_FILES = (
    "encoder_model.onnx",
    "decoder_model.onnx",
    "tokenizer.json",
    "preprocessor_config.json",
    "generation_config.json",
)


def _normalize_image_for_ocr(image: Image.Image) -> Image.Image:
    """Convert to white-backed RGB and auto-invert dark-mode equation snips."""
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        rgb = Image.alpha_composite(bg, rgba).convert("RGB")
    else:
        rgb = image.convert("RGB")

    # Detect dark-mode background by sampling the outer border pixels.
    gray = np.asarray(rgb.convert("L"), dtype=np.float32)
    h, w = gray.shape
    if h >= 4 and w >= 4:
        border = np.concatenate([gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]])
        if float(border.mean()) < 100.0 and float(gray.mean()) < 128.0:
            rgb = ImageOps.invert(rgb)

    return rgb


def preprocess_image(
    image: Image.Image,
    height: int = 384,
    width: int = 384,
    resample: int = 3,
    rescale_factor: float = 1.0 / 255.0,
    image_mean: tuple[float, float, float] = (0.5, 0.5, 0.5),
    image_std: tuple[float, float, float] = (0.5, 0.5, 0.5),
) -> np.ndarray:
    """Match Hugging Face DeiTImageProcessor / TrOCRProcessor preprocessing in pure NumPy."""
    rgb = _normalize_image_for_ocr(image)

    pil_resample = {
        0: Image.Resampling.NEAREST,
        1: Image.Resampling.LANCZOS,
        2: Image.Resampling.BILINEAR,
        3: Image.Resampling.BICUBIC,
        4: Image.Resampling.BOX,
        5: Image.Resampling.HAMMING,
    }.get(resample, Image.Resampling.BICUBIC)

    resized = rgb.resize((width, height), resample=pil_resample)
    arr = np.asarray(resized, dtype=np.float32) * float(rescale_factor)

    mean = np.array(image_mean, dtype=np.float32).reshape(1, 1, 3)
    std = np.array(image_std, dtype=np.float32).reshape(1, 1, 3)
    arr = (arr - mean) / std

    # HWC -> NCHW
    arr = np.transpose(arr, (2, 0, 1))
    return np.expand_dims(arr, axis=0).astype(np.float32, copy=False)


def clean_latex_output(text: str) -> str:
    """Normalize token-level spacing artifacts from TrOCR/Pix2Text LaTeX output."""
    cleaned = text.strip()
    # Strip stray outer $$ or $ if emitted by a model
    if cleaned.startswith("$$") and cleaned.endswith("$$") and len(cleaned) > 4:
        cleaned = cleaned[2:-2].strip()
    elif cleaned.startswith("$") and cleaned.endswith("$") and len(cleaned) > 2:
        cleaned = cleaned[1:-1].strip()

    # Collapse repeated whitespace
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    # Remove spaces between a LaTeX command and its opening brace/bracket: \frac {a} -> \frac{a}
    cleaned = re.sub(r"(\\[A-Za-z]+)\s+(\{)", r"\1\2", cleaned)
    # Remove spaces between \left / \right and their delimiter
    cleaned = re.sub(r"(\\(?:left|right))\s+([()\[\]|.]|\\[\{\}\|])", r"\1\2", cleaned)
    # Remove spaces directly inside braces/parens/brackets
    cleaned = re.sub(r"([\{\(\[])\s+", r"\1", cleaned)
    cleaned = re.sub(r"\s+([\}\)\]])", r"\1", cleaned)
    cleaned = re.sub(r"\s+(\\right)", r"\1", cleaned)
    # Remove spaces between consecutive argument blocks: } { -> }{
    cleaned = re.sub(r"\}\s+\{", "}{", cleaned)
    # Remove spaces around ^ and _
    cleaned = re.sub(r"\s*([\^_])\s*", r"\1", cleaned)
    # Remove spaces before commas/semicolons
    cleaned = re.sub(r"\s+([,;])", r"\1", cleaned)
    return cleaned.strip()


class Pix2TextMFRBackend(OCRBackend):
    """Local offline ONNX backend running Pix2Text MFR 1.5 (TrOCR VisionEncoderDecoder)."""

    def __init__(
        self,
        repo_id: str = DEFAULT_MODEL_REPO,
        models_dir: Path | None = None,
        max_new_tokens: int = 512,
    ) -> None:
        self._repo_id = repo_id
        safe_name = repo_id.replace("/", "__")
        self._model_dir = (models_dir or get_models_dir()) / safe_name
        self._max_new_tokens_cap = max_new_tokens

        self._encoder: ort.InferenceSession | None = None
        self._decoder: ort.InferenceSession | None = None
        self._tokenizer: Tokenizer | None = None

        # Populated from preprocessor_config.json / generation_config.json on load
        self._height = 384
        self._width = 384
        self._resample = 3
        self._rescale_factor = 1.0 / 255.0
        self._image_mean = (0.5, 0.5, 0.5)
        self._image_std = (0.5, 0.5, 0.5)
        self._decoder_start_token_id = 1
        self._eos_token_id = 2
        self._max_new_tokens = 512

    @property
    def name(self) -> str:
        return f"Pix2Text MFR 1.5 ONNX ({self._repo_id})"

    @property
    def model_dir(self) -> Path:
        return self._model_dir

    @property
    def is_loaded(self) -> bool:
        return (
            self._encoder is not None
            and self._decoder is not None
            and self._tokenizer is not None
        )

    def is_downloaded(self) -> bool:
        return all((self._model_dir / fn).is_file() for fn in REQUIRED_FILES)

    def ensure_downloaded(self, progress_callback: ProgressCallback | None = None) -> None:
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        self._model_dir.mkdir(parents=True, exist_ok=True)
        missing = [fn for fn in REQUIRED_FILES if not (self._model_dir / fn).is_file()]
        for idx, filename in enumerate(missing, start=1):
            if progress_callback:
                progress_callback(f"Downloading {filename} ({idx}/{len(missing)})…")
            hf_hub_download(
                repo_id=self._repo_id,
                filename=filename,
                local_dir=str(self._model_dir),
            )

    def load(self, progress_callback: ProgressCallback | None = None) -> None:
        if self.is_loaded:
            return

        self.ensure_downloaded(progress_callback=progress_callback)
        self._load_configs()

        if progress_callback:
            progress_callback("Initializing ONNX Runtime sessions…")

        sess_options = ort.SessionOptions()
        sess_options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        cpu_count = os.cpu_count() or 4
        sess_options.intra_op_num_threads = max(1, min(cpu_count - 1, 6))
        sess_options.inter_op_num_threads = 1

        providers = ["CPUExecutionProvider"]
        self._encoder = ort.InferenceSession(
            str(self._model_dir / "encoder_model.onnx"),
            sess_options=sess_options,
            providers=providers,
        )
        self._decoder = ort.InferenceSession(
            str(self._model_dir / "decoder_model.onnx"),
            sess_options=sess_options,
            providers=providers,
        )
        self._tokenizer = Tokenizer.from_file(str(self._model_dir / "tokenizer.json"))

    def _load_configs(self) -> None:
        prep_path = self._model_dir / "preprocessor_config.json"
        if prep_path.is_file():
            prep = json.loads(prep_path.read_text(encoding="utf-8"))
            size = prep.get("size", {})
            if isinstance(size, dict):
                self._height = int(size.get("height", 384))
                self._width = int(size.get("width", 384))
            elif isinstance(size, int):
                self._height = self._width = size
            self._resample = int(prep.get("resample", 3))
            self._rescale_factor = float(prep.get("rescale_factor", 1.0 / 255.0))
            mean = prep.get("image_mean", [0.5, 0.5, 0.5])
            std = prep.get("image_std", [0.5, 0.5, 0.5])
            self._image_mean = (float(mean[0]), float(mean[1]), float(mean[2]))
            self._image_std = (float(std[0]), float(std[1]), float(std[2]))

        gen_path = self._model_dir / "generation_config.json"
        if gen_path.is_file():
            gen = json.loads(gen_path.read_text(encoding="utf-8"))
            self._decoder_start_token_id = int(
                gen.get("decoder_start_token_id", gen.get("bos_token_id", 1))
            )
            self._eos_token_id = int(gen.get("eos_token_id", 2))
            self._max_new_tokens = min(
                int(gen.get("max_new_tokens", self._max_new_tokens_cap)),
                self._max_new_tokens_cap,
            )

    def predict(self, image: Image.Image) -> str:
        if not self.is_loaded:
            self.load()
        assert self._encoder is not None
        assert self._decoder is not None
        assert self._tokenizer is not None

        pixel_values = preprocess_image(
            image,
            height=self._height,
            width=self._width,
            resample=self._resample,
            rescale_factor=self._rescale_factor,
            image_mean=self._image_mean,
            image_std=self._image_std,
        )

        # 1. Encode image
        enc_input_name = self._encoder.get_inputs()[0].name
        encoder_outputs = self._encoder.run(None, {enc_input_name: pixel_values})
        encoder_hidden_states = encoder_outputs[0]

        # 2. Autoregressive greedy decoding
        dec_input_names = [inp.name for inp in self._decoder.get_inputs()]
        generated: list[int] = [self._decoder_start_token_id]

        encoder_attention_mask: np.ndarray | None = None
        if "encoder_attention_mask" in dec_input_names:
            encoder_attention_mask = np.ones(
                (encoder_hidden_states.shape[0], encoder_hidden_states.shape[1]),
                dtype=np.int64,
            )

        for _ in range(self._max_new_tokens):
            input_ids = np.array([generated], dtype=np.int64)
            feed: dict[str, np.ndarray] = {}
            for name in dec_input_names:
                if name == "input_ids":
                    feed[name] = input_ids
                elif name == "encoder_hidden_states":
                    feed[name] = encoder_hidden_states
                elif name == "encoder_attention_mask" and encoder_attention_mask is not None:
                    feed[name] = encoder_attention_mask

            logits = self._decoder.run(None, feed)[0]
            next_token = int(np.argmax(logits[0, -1, :]))
            generated.append(next_token)
            if next_token == self._eos_token_id:
                break

        decoded = self._tokenizer.decode(generated, skip_special_tokens=True)
        return clean_latex_output(decoded)

    def unload(self) -> None:
        self._encoder = None
        self._decoder = None
        self._tokenizer = None
        gc.collect()
