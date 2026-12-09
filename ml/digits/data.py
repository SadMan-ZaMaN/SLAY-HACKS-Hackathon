"""The training data: MNIST, split three ways, and augmentation that makes it look
more like pen digits photographed on a factory floor.

MNIST is 70,000 handwritten digits, 28x28 pixels, light ink on a dark background
(0 = paper, 1 = ink once scaled). That is also the model's input contract, so the
photo reader on the backend must turn its crops into the same thing: ink bright,
paper dark, digit centred the MNIST way.

The three splits:
    train  54,000  the model learns from these
    val     6,000  held back from training, checked after every epoch to pick the
                   best epoch and to notice overfitting
    test   10,000  looked at once, at the very end. MNIST's test digits come from
                   different writers than its training digits, so this measures
                   how well the model reads people it has never seen.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import torch
import torch.nn.functional as F
import torchvision

ML_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ML_DIR / "data"

# Mean and spread of MNIST's training pixels (0..1). Networks learn faster when the
# input is centred near 0 with spread near 1. This step is built into the exported
# model, so the backend sends plain 0..1 pixels.
MEAN, STD = 0.1307, 0.3081

VAL_SIZE = 6_000


@dataclass(frozen=True)
class Split:
    images: torch.Tensor  # (N, 1, 28, 28) float32, 0 = paper, 1 = ink
    labels: torch.Tensor  # (N,) int64, 0..9

    def __len__(self) -> int:
        return len(self.labels)


def to_split(dataset: torchvision.datasets.MNIST) -> Split:
    return Split(dataset.data.unsqueeze(1).float() / 255, dataset.targets.clone())


def load_splits(seed: int = 0) -> tuple[Split, Split, Split]:
    """Train, val and test. Downloads MNIST (about 12 MB) the first time."""
    full_train = to_split(torchvision.datasets.MNIST(DATA_DIR, train=True, download=True))
    test = to_split(torchvision.datasets.MNIST(DATA_DIR, train=False, download=True))

    # Shuffle with a fixed seed, so the same images land in val on every run.
    order = torch.randperm(len(full_train), generator=torch.Generator().manual_seed(seed))
    val_ids, train_ids = order[:VAL_SIZE], order[VAL_SIZE:]
    train = Split(full_train.images[train_ids], full_train.labels[train_ids])
    val = Split(full_train.images[val_ids], full_train.labels[val_ids])
    return train, val, test


def normalise(images: torch.Tensor) -> torch.Tensor:
    return (images - MEAN) / STD


# --- augmentation -------------------------------------------------------------


@dataclass(frozen=True)
class Augment:
    """How far each random change may go. Every training batch gets fresh random
    changes, so the model never sees exactly the same picture twice."""

    rotate_degrees: float = 12  # sheet photographed slightly crooked, slanted handwriting
    shear_degrees: float = 10  # italic-style lean
    zoom: tuple[float, float] = (0.85, 1.15)  # small or large writing
    shift_pixels: float = 2.5  # digit not quite centred in its box
    thicken_chance: float = 0.3  # felt pen, or a pen pressed hard
    thin_chance: float = 0.2  # a fine ballpoint
    blur_chance: float = 0.3  # phone camera slightly out of focus
    edge_line_chance: float = 0.15  # a sliver of the printed box border left in the crop
    ink_strength: tuple[float, float] = (0.55, 1.0)  # faint pen or a dark one
    paper_tint: float = 0.08  # paper that isn't perfectly blank after thresholding
    noise: float = 0.06  # camera grain
    elastic_chance: float = 0.3  # wobble the strokes, as a hand does
    elastic_pixels: tuple[float, float] = (0.3, 0.8)


def _uniform(n: int, low: float, high: float, generator: torch.Generator) -> torch.Tensor:
    return torch.empty(n).uniform_(low, high, generator=generator)


def _chance(n: int, p: float, generator: torch.Generator) -> torch.Tensor:
    return (torch.rand(n, generator=generator) < p).view(n, 1, 1, 1)


def augment(images: torch.Tensor, generator: torch.Generator, settings: Augment = Augment()) -> torch.Tensor:
    """Randomly changed copies of a batch of (N, 1, 28, 28) images. The labels don't change."""
    s, n = settings, images.shape[0]
    out = _elastic(images, s, generator)
    out = _move(out, s, generator)

    # Stroke weight. "Dilate" (max of each 3x3 neighbourhood) fattens strokes,
    # "erode" (min) thins them. Blending part of the way keeps it from overdoing it.
    dilated = F.max_pool2d(out, 3, stride=1, padding=1)
    eroded = -F.max_pool2d(-out, 3, stride=1, padding=1)
    amount = _uniform(n, 0.3, 1.0, generator).view(n, 1, 1, 1)
    out = torch.where(_chance(n, s.thicken_chance, generator), out + amount * (dilated - out), out)
    out = torch.where(_chance(n, s.thin_chance, generator), out + 0.6 * amount * (eroded - out), out)

    # Blur with a small Gaussian kernel.
    kernel = _gaussian_kernel(sigma=0.8)
    blurred = F.conv2d(out, kernel, padding=1)
    out = torch.where(_chance(n, s.blur_chance, generator), blurred, out)

    out = _edge_lines(out, s.edge_line_chance, generator)

    strength = _uniform(n, *s.ink_strength, generator).view(n, 1, 1, 1)
    tint = _uniform(n, 0, s.paper_tint, generator).view(n, 1, 1, 1)
    grain = torch.randn(out.shape, generator=generator) * _uniform(n, 0, s.noise, generator).view(n, 1, 1, 1)
    return (out * strength + tint + grain).clamp(0, 1)


def _move(images: torch.Tensor, s: Augment, generator: torch.Generator) -> torch.Tensor:
    """Rotate, shear, zoom and shift each image by its own random amount."""
    n = images.shape[0]
    angle = torch.deg2rad(_uniform(n, -s.rotate_degrees, s.rotate_degrees, generator))
    shear = torch.tan(torch.deg2rad(_uniform(n, -s.shear_degrees, s.shear_degrees, generator)))
    zoom = _uniform(n, *s.zoom, generator)
    shift = _uniform(2 * n, -s.shift_pixels, s.shift_pixels, generator).view(n, 2) * (2 / 28)

    cos, sin, zeros, ones = angle.cos(), angle.sin(), torch.zeros(n), torch.ones(n)
    rotate = torch.stack([torch.stack([cos, -sin], 1), torch.stack([sin, cos], 1)], 1)
    lean = torch.stack([torch.stack([ones, shear], 1), torch.stack([zeros, ones], 1)], 1)
    forward = rotate @ lean * zoom.view(n, 1, 1)

    # grid_sample asks the opposite question: for each output pixel, where in the
    # input should I read? So it needs the inverse of the forward change.
    inverse = torch.linalg.inv(forward)
    theta = torch.cat([inverse, -(inverse @ shift.unsqueeze(2))], dim=2)
    grid = F.affine_grid(theta, list(images.shape), align_corners=False)
    return F.grid_sample(images, grid, mode="bilinear", padding_mode="zeros", align_corners=False)


def _elastic(images: torch.Tensor, s: Augment, generator: torch.Generator) -> torch.Tensor:
    """Elastic distortion (Simard et al., 2003): push every pixel a little, in a
    direction that changes smoothly across the image. Strokes bend and wobble the
    way a hand makes them, so even a font's digit starts to look handwritten."""
    n = images.shape[0]
    field = torch.rand((n, 2, 28, 28), generator=generator) * 2 - 1  # random push, x and y
    kernel = _gaussian_kernel_1d(sigma=4.0)  # wide: neighbouring pixels move together
    field = F.conv2d(field, kernel.view(1, 1, 1, -1).expand(2, 1, 1, -1), padding=(0, 6), groups=2)
    field = F.conv2d(field, kernel.view(1, 1, -1, 1).expand(2, 1, -1, 1), padding=(6, 0), groups=2)  # smooth it
    field = field / field.flatten(1).std(dim=1).clamp_min(1e-6).view(n, 1, 1, 1)
    strength = _uniform(n, *s.elastic_pixels, generator) * (2 / 28)  # pixels -> grid units
    field = field * (strength.view(n, 1, 1, 1) * _chance(n, s.elastic_chance, generator))
    identity = F.affine_grid(torch.eye(2, 3).expand(n, 2, 3), list(images.shape), align_corners=False)
    return F.grid_sample(images, identity + field.permute(0, 2, 3, 1), padding_mode="zeros", align_corners=False)


def _gaussian_kernel_1d(sigma: float) -> torch.Tensor:
    x = torch.arange(-6, 7, dtype=torch.float32)
    g = torch.exp(-(x**2) / (2 * sigma**2))
    return g / g.sum()


def _gaussian_kernel(sigma: float) -> torch.Tensor:
    x = torch.tensor([-1.0, 0.0, 1.0])
    g = torch.exp(-(x**2) / (2 * sigma**2))
    k = torch.outer(g, g)
    return (k / k.sum()).view(1, 1, 3, 3)


def _edge_lines(images: torch.Tensor, p: float, generator: torch.Generator) -> torch.Tensor:
    """Draw a faint 1-pixel line along one edge of some images."""
    out = images.clone()
    picked = torch.nonzero(torch.rand(len(out), generator=generator) < p).flatten().tolist()
    for i in picked:
        side = int(torch.randint(4, (1,), generator=generator))
        at = int(torch.randint(3, (1,), generator=generator))  # 0..2 pixels in from the edge
        strength = float(_uniform(1, 0.3, 0.9, generator))
        index = at if side in (0, 2) else 27 - at
        if side < 2:
            out[i, 0, index, :] = out[i, 0, index, :].clamp(min=strength)
        else:
            out[i, 0, :, index] = out[i, 0, :, index].clamp(min=strength)
    return out


# Font digits get the full treatment: almost always wobbled, more strongly.
FONT_AUGMENT = Augment(elastic_chance=0.9, elastic_pixels=(0.4, 1.0))


def augmented_copy(split: Split, seed: int, settings: Augment = Augment(), copies: int = 1) -> Split:
    """A fixed augmented version of a split, the same on every run: a harder exam."""
    generator = torch.Generator().manual_seed(seed)
    images = split.images.repeat(copies, 1, 1, 1)
    labels = split.labels.repeat(copies)
    return Split(torch.cat([augment(chunk, generator, settings) for chunk in images.split(2_000)]), labels)


def steps_for(n: int, batch_size: int) -> int:
    return math.ceil(n / batch_size)
