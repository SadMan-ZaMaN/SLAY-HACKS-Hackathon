"""Train the digit reader and report how well it does. Run from the ml folder:

    .venv\\Scripts\\python -m digits.train

Each run gets its own folder in ml/runs/ with the best weights (best.pt), the
numbers (metrics.json) and a picture of the test digits it got wrong
(mistakes.png). Then export the run with  python -m digits.export
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import torch
import torchvision
from PIL import Image, ImageDraw
from torch import nn

from digits.data import FONT_AUGMENT, ML_DIR, Augment, Split, augment, augmented_copy, load_splits, normalise, steps_for
from digits.fonts import VAL_FAMILIES, render_glyphs, split_glyphs
from digits.model import DigitCNN, count_weights

RUNS_DIR = ML_DIR / "runs"
TRAIN_CHECK_SIZE = 6_000  # same size as val, so the two are easy to compare
EXAM_SEED = 1234  # the augmented val/test copies are the same on every run, so runs can be compared


@torch.no_grad()
def evaluate(model: nn.Module, split: Split, batch_size: int = 1_000) -> dict:
    """Loss, accuracy and every prediction, with dropout and BatchNorm in test mode."""
    model.eval()
    loss_fn = nn.CrossEntropyLoss(reduction="sum")
    total_loss, predictions, confidences = 0.0, [], []
    for images, labels in zip(split.images.split(batch_size), split.labels.split(batch_size), strict=True):
        logits = model(normalise(images))
        total_loss += float(loss_fn(logits, labels))
        probabilities = logits.softmax(dim=1)
        confidence, prediction = probabilities.max(dim=1)
        predictions.append(prediction)
        confidences.append(confidence)
    predictions = torch.cat(predictions)
    return {
        "loss": total_loss / len(split),
        "accuracy": float((predictions == split.labels).float().mean()),
        "predictions": predictions,
        "confidences": torch.cat(confidences),
    }


def confusion_matrix(labels: torch.Tensor, predictions: torch.Tensor) -> list[list[int]]:
    """matrix[true][predicted]: how often each digit was read as each other digit."""
    matrix = torch.zeros(10, 10, dtype=torch.int64)
    matrix.index_put_((labels, predictions), torch.ones_like(labels), accumulate=True)
    return matrix.tolist()


def save_mistakes(split: Split, result: dict, path: Path, limit: int = 60) -> None:
    """A grid of misread test digits, each labelled "true > read"."""
    wrong = torch.nonzero(result["predictions"] != split.labels).flatten()[:limit].tolist()
    if not wrong:
        return
    cell, columns = 56, 10
    rows = -(-len(wrong) // columns)
    sheet = Image.new("L", (columns * cell, rows * (cell + 14)), 255)
    draw = ImageDraw.Draw(sheet)
    for k, i in enumerate(wrong):
        x, y = (k % columns) * cell, (k // columns) * (cell + 14)
        digit = Image.fromarray(255 - (split.images[i, 0] * 255).byte().numpy()).resize((cell - 4, cell - 4))
        sheet.paste(digit, (x + 2, y + 2))
        draw.text((x + 4, y + cell - 1), f"{int(split.labels[i])} > {int(result['predictions'][i])}", fill=0)
    sheet.save(path)


def selection_score(epoch: dict) -> float:
    return epoch["val_accuracy"] + epoch["val_hard_accuracy"] + epoch["val_fonts_accuracy"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--epochs", type=int, default=8)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--lr", type=float, default=3e-3, help="peak learning rate")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--no-augment", action="store_true", help="train on plain MNIST, to see what augmentation buys")
    parser.add_argument(
        "--font-share", type=float, default=0.25, help="font digits added to each batch, as a share of the batch (0 = MNIST only)"
    )
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252, which can't print every character

    torch.manual_seed(args.seed)
    generator = torch.Generator().manual_seed(args.seed)
    run_dir = RUNS_DIR / datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True)

    train, val, test = load_splits(args.seed)
    val_hard = augmented_copy(val, EXAM_SEED)
    # A slice of the training set, checked in test mode like val. If the model does
    # much better here than on val, it is memorising its training digits: overfitting.
    train_check = Split(train.images[:TRAIN_CHECK_SIZE], train.labels[:TRAIN_CHECK_SIZE])
    # Print-style digits from fonts (see fonts.py). A few font families are held back:
    # 25 wobbled copies of each of their digits make the "fonts" validation set.
    font_train, font_val = split_glyphs(render_glyphs())
    val_fonts = augmented_copy(Split(font_val.images, font_val.labels), EXAM_SEED, FONT_AUGMENT, copies=25)
    fonts_per_batch = round(args.batch_size * args.font_share)

    model = DigitCNN()
    optimiser = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    steps = steps_for(len(train), args.batch_size)
    # One-cycle: the learning rate warms up, peaks, then glides down to almost zero,
    # which lets the last epochs settle into a good spot.
    schedule = torch.optim.lr_scheduler.OneCycleLR(optimiser, max_lr=args.lr, total_steps=args.epochs * steps)
    # Label smoothing: aim for 95% sure instead of 100%, so the model stays honest
    # about doubt. Useful later, when low confidence means "ask a person".
    loss_fn = nn.CrossEntropyLoss(label_smoothing=0.05)

    print(f"{len(train):,} train · {len(val):,} val · {len(test):,} test · {count_weights(model):,} weights")
    print(f"+ {fonts_per_batch} font digits per batch from {len(font_train.labels)} glyphs; {len(val_fonts):,} held-out font digits")
    print(f"{'epoch':>5} {'train loss':>10} {'train acc':>9} {'val loss':>8} {'val acc':>7} {'val hard':>8} {'fonts':>7} {'secs':>5}")
    history, best_val = [], -1.0
    started = time.perf_counter()
    for epoch in range(1, args.epochs + 1):
        model.train()
        epoch_started = time.perf_counter()
        order = torch.randperm(len(train), generator=generator)
        for batch in order.split(args.batch_size):
            images, labels = train.images[batch], train.labels[batch]
            if not args.no_augment:
                images = augment(images, generator)
            if fonts_per_batch:
                pick = torch.randint(len(font_train.labels), (fonts_per_batch,), generator=generator)
                images = torch.cat([images, augment(font_train.images[pick], generator, FONT_AUGMENT)])
                labels = torch.cat([labels, font_train.labels[pick]])
            loss = loss_fn(model(normalise(images)), labels)
            optimiser.zero_grad()
            loss.backward()  # work out how each weight should change to lower the loss
            optimiser.step()  # change them a little
            schedule.step()

        on_train, on_val, on_hard = evaluate(model, train_check), evaluate(model, val), evaluate(model, val_hard)
        on_fonts = evaluate(model, val_fonts)
        seconds = time.perf_counter() - epoch_started
        history.append(
            {
                "epoch": epoch,
                "train_loss": on_train["loss"],
                "train_accuracy": on_train["accuracy"],
                "val_loss": on_val["loss"],
                "val_accuracy": on_val["accuracy"],
                "val_hard_accuracy": on_hard["accuracy"],
                "val_fonts_accuracy": on_fonts["accuracy"],
                "seconds": round(seconds, 1),
            }
        )
        print(
            f"{epoch:>5} {on_train['loss']:>10.4f} {on_train['accuracy']:>9.2%} {on_val['loss']:>8.4f}"
            f" {on_val['accuracy']:>7.2%} {on_hard['accuracy']:>8.2%} {on_fonts['accuracy']:>7.2%} {seconds:>5.0f}"
        )
        # Keep the epoch that reads val best: plain, augmented and held-out fonts together.
        score = selection_score(history[-1])
        if score > best_val:
            best_val = score
            torch.save(model.state_dict(), run_dir / "best.pt")

    # The exam: load the best epoch and look at the test set, once.
    model.load_state_dict(torch.load(run_dir / "best.pt"))
    best_epoch = max(history, key=selection_score)["epoch"]
    on_test, on_test_hard = evaluate(model, test), evaluate(model, augmented_copy(test, EXAM_SEED))
    save_mistakes(test, on_test, run_dir / "mistakes.png")

    confident = on_test_hard["confidences"] >= 0.9
    metrics = {
        "best_epoch": best_epoch,
        "test_accuracy": on_test["accuracy"],
        "test_hard_accuracy": on_test_hard["accuracy"],
        "test_hard_share_confident": float(confident.float().mean()),
        "test_hard_accuracy_when_confident": float(
            (on_test_hard["predictions"][confident] == test.labels[confident]).float().mean()
        ),
        "test_confusion": confusion_matrix(test.labels, on_test["predictions"]),
        "test_hard_confusion": confusion_matrix(test.labels, on_test_hard["predictions"]),
        "history": history,
        "settings": {
            **vars(args),
            "augment": None if args.no_augment else asdict(Augment()),
            "font_augment": asdict(FONT_AUGMENT),
            "font_glyphs_train": len(font_train.labels),
            "font_families_held_out": sorted(VAL_FAMILIES),
        },
        "val_fonts_accuracy_best_epoch": history[best_epoch - 1]["val_fonts_accuracy"],
        "weights": count_weights(model),
        "minutes": round((time.perf_counter() - started) / 60, 1),
        "versions": {"python": platform.python_version(), "torch": torch.__version__, "torchvision": torchvision.__version__},
    }
    (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    print(f"\nbest epoch {best_epoch}")
    print(f"test accuracy        {on_test['accuracy']:.2%}  (plain MNIST test digits)")
    print(f"test accuracy, hard  {on_test_hard['accuracy']:.2%}  (same digits, augmented)")
    print(
        f"when at least 90% sure ({metrics['test_hard_share_confident']:.0%} of hard digits): "
        f"{metrics['test_hard_accuracy_when_confident']:.2%} right"
    )
    print(f"saved to {run_dir.relative_to(ML_DIR)}")


if __name__ == "__main__":
    main()
