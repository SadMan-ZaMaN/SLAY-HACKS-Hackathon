"""Export a trained run to ONNX for the backend, and prove the export reads digits
exactly like the PyTorch model it came from. Run from the ml folder:

    .venv\\Scripts\\python -m digits.export                    the newest run
    .venv\\Scripts\\python -m digits.export runs\\20261207-1530   a chosen run

ONNX is a standard file format for trained networks. The backend runs it with
onnxruntime, a small library, so the server never needs PyTorch (about 1 GB).

Writes:
    backend/app/models/digit_cnn.onnx            the model
    backend/app/models/digit_cnn.json            what goes in, what comes out, how good it is
    backend/tests/fixtures/mnist_sample.npz      50 test digits for the backend's own test
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
import torch

from digits.data import FONT_AUGMENT, ML_DIR, Split, augmented_copy, load_splits
from digits.fonts import render_glyphs, split_glyphs
from digits.model import DeployedDigitCNN, DigitCNN
from digits.train import EXAM_SEED, RUNS_DIR

REPO_DIR = ML_DIR.parent
MODELS_DIR = REPO_DIR / "backend" / "app" / "models"
FIXTURE = REPO_DIR / "backend" / "tests" / "fixtures" / "mnist_sample.npz"
MODEL_NAME = "digit_cnn"


def newest_run() -> Path:
    runs = sorted(p for p in RUNS_DIR.glob("*") if (p / "best.pt").exists())
    if not runs:
        sys.exit("No trained runs in ml/runs. Train first: python -m digits.train")
    return runs[-1]


SURE_TARGET = 0.998  # a "sure" digit must be right at least this often...
THRESHOLDS = [round(0.5 + 0.05 * i, 2) for i in range(10)]  # ...at the lowest of these thresholds that manages it


def calibrate(session: ort.InferenceSession) -> tuple[float, list[dict]]:
    """Pick how sure the model must be before the app skips the human check.

    Measured on the validation sets (augmented MNIST and held-back fonts), never on
    the test set or real photos: the threshold is a choice, and choices are made on
    validation data.
    """
    _, val, _ = load_splits()
    _, font_val = split_glyphs(render_glyphs())
    sets = [
        augmented_copy(val, EXAM_SEED),
        augmented_copy(Split(font_val.images, font_val.labels), EXAM_SEED, FONT_AUGMENT, copies=25),
    ]
    scored = []
    for split in sets:
        chances = session.run(None, {"images": split.images.numpy()})[0]
        scored.append((chances.max(axis=1), chances.argmax(axis=1) == split.labels.numpy()))
    table = []
    for t in THRESHOLDS:
        rows = [(float((c >= t).mean()), float(ok[c >= t].mean())) for c, ok in scored]
        table.append({"threshold": t, "share_sure": [r[0] for r in rows], "right_when_sure": [r[1] for r in rows]})
    chosen = next((row["threshold"] for row in table if min(row["right_when_sure"]) >= SURE_TARGET), THRESHOLDS[-1])
    return chosen, table


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252, which can't print every character
    run_dir = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else newest_run()
    metrics = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))

    net = DigitCNN()
    net.load_state_dict(torch.load(run_dir / "best.pt"))
    model = DeployedDigitCNN(net).eval()  # eval: dropout off, BatchNorm uses its learned averages
    _, _, test = load_splits()

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    onnx_path = MODELS_DIR / f"{MODEL_NAME}.onnx"
    torch.onnx.export(
        model,
        (test.images[:8],),
        onnx_path,
        dynamo=True,
        input_names=["images"],
        output_names=["probabilities"],
        # The first axis may be any size, so the backend can read a whole sheet (792 boxes) in one call.
        dynamic_shapes={"images": {0: torch.export.Dim("batch", min=1, max=4096)}},
        external_data=False,  # weights inside the one file
        verbose=False,
    )
    onnx.checker.check_model(str(onnx_path))  # is the file well-formed?
    opset = next(o.version for o in onnx.load(str(onnx_path)).opset_import if o.domain in ("", "ai.onnx"))

    # Parity: the ONNX file and PyTorch must agree on every one of the 10,000 test digits.
    session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    with torch.no_grad():
        expected = model(test.images).numpy()
    images = test.images.numpy()
    got = np.concatenate([session.run(None, {"images": chunk})[0] for chunk in np.array_split(images, 10)])
    odd_batches = [session.run(None, {"images": images[:n]})[0] for n in (1, 7)]
    largest_gap = float(np.abs(got - expected).max())
    same_answers = float((got.argmax(1) == expected.argmax(1)).mean())
    if largest_gap > 1e-4 or same_answers < 1.0 or not all(np.allclose(b, expected[: len(b)], atol=1e-4) for b in odd_batches):
        sys.exit(f"Export does not match PyTorch: largest gap {largest_gap:.2e}, same answers {same_answers:.2%}")
    onnx_accuracy = float((got.argmax(1) == test.labels.numpy()).mean())
    sure_threshold, calibration = calibrate(session)

    card = {
        "file": onnx_path.name,
        "sha256": sha256(onnx_path),
        "bytes": onnx_path.stat().st_size,
        "input": {
            "name": "images",
            "shape": ["batch", 1, 28, 28],
            "dtype": "float32",
            "values": "0 = paper, 1 = ink",
            "framing": "MNIST style: digit scaled to fit a 20x20 box, centre of mass at the image centre",
        },
        "output": {"name": "probabilities", "shape": ["batch", 10], "meaning": "chance of each digit 0-9; each row sums to 1"},
        "trained_on": (
            "MNIST training digits (54,000; 6,000 more held out for validation), randomly augmented"
            + (
                f", plus {metrics['settings']['font_glyphs_train']} print-style digits rendered from free (OFL)"
                " handwriting and print fonts, with elastic distortion"
                if metrics["settings"].get("font_share")
                else ""
            )
        ),
        "val_fonts_accuracy": round(metrics["val_fonts_accuracy_best_epoch"], 4) if "val_fonts_accuracy_best_epoch" in metrics else None,
        "test_accuracy": round(onnx_accuracy, 4),
        "test_hard_accuracy": round(metrics["test_hard_accuracy"], 4),
        "test_hard_accuracy_when_confident": round(metrics["test_hard_accuracy_when_confident"], 4),
        "test_hard_share_confident": round(metrics["test_hard_share_confident"], 4),
        "confident_means": "probability of at least 0.9",
        "sure_threshold": sure_threshold,
        "sure_threshold_rule": (
            f"lowest of {THRESHOLDS[0]}..{THRESHOLDS[-1]} at which digits that sure are right at least "
            f"{SURE_TARGET:.1%} of the time on both validation sets (augmented MNIST, held-out fonts)"
        ),
        "calibration": calibration,
        "run": run_dir.name,
        "best_epoch": metrics["best_epoch"],
        "opset": opset,
        "exported": date.today().isoformat(),
        "versions": {**metrics["versions"], "onnx": onnx.__version__, "onnxruntime": ort.__version__},
    }
    (MODELS_DIR / f"{MODEL_NAME}.json").write_text(json.dumps(card, indent=2) + "\n", encoding="utf-8")

    # Five test digits of each kind, so the backend can test the model without MNIST.
    labels = test.labels.numpy()
    picked = np.concatenate([np.flatnonzero(labels == d)[:5] for d in range(10)])
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(FIXTURE, images=(images[picked, 0] * 255).round().astype(np.uint8), labels=labels[picked])

    print(f"exported {run_dir.name} -> {onnx_path.relative_to(REPO_DIR)} ({card['bytes'] / 1e6:.1f} MB, opset {opset})")
    print(f"matches PyTorch: largest gap {largest_gap:.1e}, same answer on all {len(test):,} test digits")
    print(f"ONNX test accuracy {onnx_accuracy:.2%}")
    print(f"sure threshold {sure_threshold} (digits less sure than this are flagged for a person)")
    print(f"fixture -> {FIXTURE.relative_to(REPO_DIR)}")


if __name__ == "__main__":
    main()
