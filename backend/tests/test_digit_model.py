"""The exported digit reader, checked on 50 MNIST test digits it never trained on."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from app.digit_model import MODEL_PATH, load_digit_model

FIXTURE = Path(__file__).parent / "fixtures" / "mnist_sample.npz"


@pytest.fixture(scope="module")
def sample():
    data = np.load(FIXTURE)
    return data["images"].astype(np.float32) / 255, data["labels"]


def test_reads_held_out_digits(sample):
    images, labels = sample
    digits, confidence = load_digit_model().predict(images)
    assert (digits == labels).mean() >= 0.96
    assert confidence.shape == (len(labels),)
    assert ((confidence > 0) & (confidence <= 1)).all()


def test_chances_add_up_to_one_whatever_the_batch_size(sample):
    images, _ = sample
    model = load_digit_model()
    one = model.probabilities(images[:1])
    many = model.probabilities(images[:, np.newaxis])  # (N, 1, 28, 28) works too
    assert one.shape == (1, 10) and many.shape == (50, 10)
    assert np.allclose(many.sum(axis=1), 1, atol=1e-5)
    assert np.allclose(one, many[:1], atol=1e-5)
    assert model.probabilities(np.zeros((0, 28, 28))).shape == (0, 10)


def test_refuses_wrong_shapes_and_0_to_255_pixels(sample):
    images, _ = sample
    model = load_digit_model()
    with pytest.raises(ValueError, match="shaped"):
        model.predict(np.zeros((2, 32, 32)))
    with pytest.raises(ValueError, match="0..1"):
        model.predict(images * 255)


def test_model_card_matches_the_model_file():
    card = json.loads(MODEL_PATH.with_suffix(".json").read_text(encoding="utf-8"))
    assert card["sha256"] == hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest()
    assert card["input"]["shape"] == ["batch", 1, 28, 28]
    assert card["test_accuracy"] >= 0.99


def test_the_sure_threshold_comes_from_the_model_card():
    card = json.loads(MODEL_PATH.with_suffix(".json").read_text(encoding="utf-8"))
    assert 0.5 <= card["sure_threshold"] <= 0.95
    assert load_digit_model().sure_threshold == card["sure_threshold"]
    # The rule it was picked by held on the validation sets.
    chosen = next(row for row in card["calibration"] if row["threshold"] == card["sure_threshold"])
    assert min(chosen["right_when_sure"]) >= 0.998
