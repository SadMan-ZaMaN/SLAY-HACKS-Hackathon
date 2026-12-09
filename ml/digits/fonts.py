"""Print-style digits rendered from free fonts, to go with MNIST's handwriting.

Why: MNIST was written by Americans around 1990. Many people, in Bangladesh and
elsewhere, write digits more like print: a 1 with a flag and a foot, a closed 4,
a 9 with a straight stem. MNIST barely has those, so the first model read such a
1 as a 7. Fonts, especially handwriting fonts, have exactly these shapes, and
elastic distortion during training (data.py) makes them look hand-drawn.

All fonts are from the Google Fonts repository and use the SIL Open Font License
(free to use, including for this). They're downloaded once to ml/data/fonts/.

Families are split: most train the model, a few are held back as a validation
set, to check the model reads font styles it has never seen.
"""

from __future__ import annotations

import urllib.request
from dataclasses import dataclass

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont

from digits.data import DATA_DIR

FONTS_DIR = DATA_DIR / "fonts"
SOURCE = "https://raw.githubusercontent.com/google/fonts/main/ofl/{family}/{file}"

# (repository folder, file). Handwriting first, then print.
FONT_FILES = [
    ("kalam", "Kalam-Light.ttf"),  # drawn from Indian handwriting
    ("kalam", "Kalam-Regular.ttf"),
    ("kalam", "Kalam-Bold.ttf"),
    ("patrickhand", "PatrickHand-Regular.ttf"),
    ("caveat", "Caveat[wght].ttf"),
    ("indieflower", "IndieFlower-Regular.ttf"),
    ("gochihand", "GochiHand-Regular.ttf"),
    ("architectsdaughter", "ArchitectsDaughter-Regular.ttf"),
    ("shadowsintolight", "ShadowsIntoLight.ttf"),
    ("handlee", "Handlee-Regular.ttf"),
    ("nanumpenscript", "NanumPenScript-Regular.ttf"),
    ("itim", "Itim-Regular.ttf"),
    ("mali", "Mali-Regular.ttf"),
    ("mali", "Mali-Italic.ttf"),
    ("delius", "Delius-Regular.ttf"),
    ("playpensans", "PlaypenSans[wght].ttf"),
    ("edusabeginner", "EduSABeginner[wght].ttf"),  # school handwriting models
    ("edunswactfoundation", "EduNSWACTFoundation[wght].ttf"),
    ("sriracha", "Sriracha-Regular.ttf"),
    ("roboto", "Roboto[wdth,wght].ttf"),
    ("notosans", "NotoSans[wdth,wght].ttf"),
    ("opensans", "OpenSans[wdth,wght].ttf"),
    ("lato", "Lato-Regular.ttf"),
    ("lato", "Lato-Bold.ttf"),
    ("sourcesans3", "SourceSans3[wght].ttf"),
    ("worksans", "WorkSans[wght].ttf"),
    ("ibmplexsans", "IBMPlexSans[wdth,wght].ttf"),
    ("robotomono", "RobotoMono[wght].ttf"),
    ("courierprime", "CourierPrime-Regular.ttf"),
    ("spacemono", "SpaceMono-Regular.ttf"),
    ("atkinsonhyperlegible", "AtkinsonHyperlegible-Regular.ttf"),
    ("oswald", "Oswald[wght].ttf"),
    ("merriweather", "Merriweather[opsz,wdth,wght].ttf"),
    ("ptserif", "PT_Serif-Web-Regular.ttf"),
    ("firasans", "FiraSans-Light.ttf"),
    ("firasans", "FiraSans-Regular.ttf"),
    ("inconsolata", "Inconsolata[wdth,wght].ttf"),
]
# Held back from training: one handwriting, two print.
VAL_FAMILIES = {"handlee", "lato", "ptserif"}


@dataclass(frozen=True)
class Glyphs:
    images: torch.Tensor  # (N, 1, 28, 28), MNIST framing, 0 = paper, 1 = ink
    labels: torch.Tensor  # (N,)
    families: list[str]


def download() -> None:
    FONTS_DIR.mkdir(parents=True, exist_ok=True)
    for family, file in FONT_FILES:
        target = FONTS_DIR / file
        if not target.exists():
            url = SOURCE.format(family=family, file=urllib.request.quote(file))
            urllib.request.urlretrieve(url, target)
        licence = FONTS_DIR / f"{family}-OFL.txt"
        if not licence.exists():
            urllib.request.urlretrieve(SOURCE.format(family=family, file="OFL.txt"), licence)


def frame_like_mnist(ink: np.ndarray) -> np.ndarray | None:
    """Fit the ink into 20x20 (keeping its shape) and centre its mass in 28x28.

    The same framing as clean_box() in backend/app/sheet_reader.py: the model must
    see training digits and sheet digits framed the same way.
    """
    ys, xs = np.nonzero(ink > 0.05)
    if len(ys) == 0:
        return None
    ink = ink[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    scale = 20 / max(ink.shape)
    size = (max(1, round(ink.shape[1] * scale)), max(1, round(ink.shape[0] * scale)))
    small = np.asarray(Image.fromarray((ink * 255).astype(np.uint8)).resize(size, Image.Resampling.LANCZOS), np.float32) / 255
    small = np.clip(small, 0, 1)
    total = small.sum()
    cy = (small.sum(axis=1) * np.arange(small.shape[0])).sum() / total
    cx = (small.sum(axis=0) * np.arange(small.shape[1])).sum() / total
    top = int(np.clip(round(14 - cy), 0, 28 - small.shape[0]))
    left = int(np.clip(round(14 - cx), 0, 28 - small.shape[1]))
    out = np.zeros((28, 28), np.float32)
    out[top : top + small.shape[0], left : left + small.shape[1]] = small
    return out


def weights_for(font: ImageFont.FreeTypeFont) -> list[float | None]:
    """A variable font gets a light, a regular and a bold version; others only their own."""
    try:
        axes = font.get_variation_axes()
    except (OSError, AttributeError):
        return [None]
    for axis in axes:
        name = axis.get("name", b"")
        if (name.decode() if isinstance(name, bytes) else str(name)).lower().startswith("weight"):
            low, high = axis["minimum"], axis["maximum"]
            return [w for w in (300, 400, 700) if low <= w <= high] or [None]
    return [None]


def render_glyphs() -> Glyphs:
    """Every digit in every font (and weight), framed like MNIST."""
    download()
    images, labels, families = [], [], []
    for family, file in FONT_FILES:
        for weight in weights_for(ImageFont.truetype(str(FONTS_DIR / file), 120)):
            font = ImageFont.truetype(str(FONTS_DIR / file), 120)
            if weight is not None:
                axes = font.get_variation_axes()
                values = [weight if "eight" in str(a.get("name", "")) else a.get("default", a["minimum"]) for a in axes]
                font.set_variation_by_axes(values)
            for digit in range(10):
                canvas = Image.new("L", (220, 220), 0)
                ImageDraw.Draw(canvas).text((40, 20), str(digit), fill=255, font=font)
                framed = frame_like_mnist(np.asarray(canvas, np.float32) / 255)
                if framed is not None:
                    images.append(framed)
                    labels.append(digit)
                    families.append(family)
    return Glyphs(torch.from_numpy(np.stack(images)).unsqueeze(1), torch.tensor(labels), families)


def split_glyphs(glyphs: Glyphs) -> tuple[Glyphs, Glyphs]:
    """Training fonts and held-back fonts."""
    held = [f in VAL_FAMILIES for f in glyphs.families]
    pick = lambda keep: [i for i, h in enumerate(held) if h == keep]  # noqa: E731
    train, val = pick(False), pick(True)
    return (
        Glyphs(glyphs.images[train], glyphs.labels[train], [glyphs.families[i] for i in train]),
        Glyphs(glyphs.images[val], glyphs.labels[val], [glyphs.families[i] for i in val]),
    )
