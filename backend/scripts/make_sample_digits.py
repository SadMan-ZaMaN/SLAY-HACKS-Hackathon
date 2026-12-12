"""Picks the handwritten digits the demo's sample photo is written with.

    .venv\\Scripts\\python scripts\\make_sample_digits.py

From MNIST's test set (10,000 digits by writers the reader never trained on), 40 of
each digit, chosen at random and not filtered: some are neat, some are not, as on a
real sheet. Needs MNIST in ml/data/MNIST/raw (downloaded by npm run ml:train).

MNIST is by Yann LeCun and Corinna Cortes (from NIST's Special Databases 1 and 3),
made available under Creative Commons Attribution-Share Alike 3.0. The file written
here is a selection from it, under the same licence.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

BACKEND = Path(__file__).resolve().parents[1]
RAW = BACKEND.parent / "ml" / "data" / "MNIST" / "raw"
OUT = BACKEND / "app" / "data" / "sample_digits.npz"
PER_DIGIT = 40
SEED = 4471


def read_idx(path: Path) -> np.ndarray:
    """MNIST's own format: a magic number, the sizes, then the bytes."""
    data = path.read_bytes()
    dims = data[3]
    shape = [int.from_bytes(data[4 + 4 * i : 8 + 4 * i], "big") for i in range(dims)]
    return np.frombuffer(data, np.uint8, offset=4 + 4 * dims).reshape(shape)


def main() -> None:
    images = read_idx(RAW / "t10k-images-idx3-ubyte")
    labels = read_idx(RAW / "t10k-labels-idx1-ubyte")
    rng = np.random.default_rng(SEED)
    chosen = np.concatenate([np.sort(rng.choice(np.flatnonzero(labels == d), PER_DIGIT, replace=False)) for d in range(10)])
    np.savez_compressed(
        OUT,
        images=images[chosen],
        labels=labels[chosen].astype(np.int64),
        test_index=chosen.astype(np.int32),  # where each one is in MNIST's test set, to trace it back
    )
    print(f"{len(chosen)} digits from MNIST's test set -> {OUT.relative_to(BACKEND)} ({OUT.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
