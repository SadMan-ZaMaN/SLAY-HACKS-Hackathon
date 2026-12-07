"""The network: a small convolutional neural network (CNN).

A convolution slides a small 3x3 window of learned weights over the image and
asks "does this patch look like my pattern?" at every position. The first layers
learn simple patterns (edges, stroke ends); later layers combine them into
bigger ones (loops, corners). Max-pooling halves the image size so later layers
see more of the digit at once.

    input       1 x 28 x 28   the digit
    block 1    32 x 14 x 14   two 3x3 convolutions, then pool
    block 2    64 x  7 x  7   two 3x3 convolutions, then pool
    classifier             -> 128 -> 10 scores, one per digit

About 0.48 million weights, about 1.9 MB on disk.
"""

from __future__ import annotations

import torch
from torch import nn

from digits.data import MEAN, STD


def conv_block(channels_in: int, channels_out: int) -> nn.Sequential:
    return nn.Sequential(
        # bias=False because BatchNorm right after adds its own shift
        nn.Conv2d(channels_in, channels_out, 3, padding=1, bias=False),
        nn.BatchNorm2d(channels_out),  # keeps each layer's outputs at a steady scale, so training is stable
        nn.ReLU(inplace=True),  # keeps positives, zeroes negatives: what lets the network learn curves, not just straight lines
        nn.Conv2d(channels_out, channels_out, 3, padding=1, bias=False),
        nn.BatchNorm2d(channels_out),
        nn.ReLU(inplace=True),
        nn.MaxPool2d(2),
    )


class DigitCNN(nn.Module):
    """Normalised images in, 10 raw scores ("logits") out. Used for training."""

    def __init__(self, dropout: float = 0.3):
        super().__init__()
        self.features = nn.Sequential(conv_block(1, 32), conv_block(32, 64))
        self.classifier = nn.Sequential(
            nn.Flatten(),
            # Dropout switches off a random 30% of values during training only, so the
            # network can't lean on any single detail: a guard against memorising.
            nn.Dropout(dropout),
            nn.Linear(64 * 7 * 7, 128),
            nn.ReLU(inplace=True),
            nn.Dropout(dropout),
            nn.Linear(128, 10),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.classifier(self.features(x))


class DeployedDigitCNN(nn.Module):
    """What gets exported: plain 0..1 pixels in, probabilities out.

    Building normalisation and softmax into the exported file means the backend
    can't forget either step or use the wrong numbers.
    """

    def __init__(self, net: DigitCNN):
        super().__init__()
        self.net = net
        self.register_buffer("mean", torch.tensor(MEAN))
        self.register_buffer("std", torch.tensor(STD))

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        return torch.softmax(self.net((images - self.mean) / self.std), dim=1)


def count_weights(model: nn.Module) -> int:
    return sum(p.numel() for p in model.parameters())
