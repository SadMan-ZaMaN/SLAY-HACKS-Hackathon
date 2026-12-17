"""Reads handwritten digits with the network trained in ml/ (see ml/README.md).

The model file holds the whole recipe: it takes plain 0..1 pixels (0 = paper,
1 = ink) in 28x28 MNIST framing and returns the chance of each digit. The
server runs it with onnxruntime, so it never needs PyTorch.

Retrain and re-export from the ml folder; this file doesn't change.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import onnxruntime as ort

from app.machine import cpus

MODEL_PATH = Path(__file__).parent / "models" / "digit_cnn.onnx"
SIZE = 28


class DigitModel:
    def __init__(self, path: Path = MODEL_PATH):
        options = ort.SessionOptions()
        if cpus() is not None:  # on a small server, as many threads as it has processors (see machine.py)
            options.intra_op_num_threads = cpus()
            options.inter_op_num_threads = cpus()
        self.session = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name
        # How sure a reading must be to skip the human check. It belongs to the model
        # (export.py calibrates it on validation data), so it lives in the model card.
        card = path.with_suffix(".json")
        self.sure_threshold = float(json.loads(card.read_text(encoding="utf-8")).get("sure_threshold", 0.9)) if card.exists() else 0.9

    def probabilities(self, images: np.ndarray) -> np.ndarray:
        """(N, 10): the chance of each digit, for a stack of (N, 28, 28) or (N, 1, 28, 28) images."""
        x = np.asarray(images, dtype=np.float32)
        if x.ndim == 3:
            x = x[:, np.newaxis]
        if x.ndim != 4 or x.shape[1:] != (1, SIZE, SIZE):
            raise ValueError(f"Expected images shaped (N, 28, 28) or (N, 1, 28, 28), got {np.shape(images)}")
        if len(x) == 0:
            return np.zeros((0, 10), dtype=np.float32)
        if x.min() < -1e-3 or x.max() > 1 + 1e-3:  # a little slack for rounding
            raise ValueError("Pixels must be 0..1 (0 = paper, 1 = ink). Divide 0..255 images by 255 first.")
        return self.session.run(None, {self.input_name: np.ascontiguousarray(x)})[0]

    def predict(self, images: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The most likely digit for each image, and how sure the model is (0..1)."""
        chances = self.probabilities(images)
        return chances.argmax(axis=1), chances.max(axis=1)


@lru_cache
def load_digit_model() -> DigitModel:
    """One shared model per process: loading takes a moment, reading is fast."""
    return DigitModel()
