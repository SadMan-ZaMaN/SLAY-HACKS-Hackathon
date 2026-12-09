r"""Check the sheet reader on real photos of filled-in answer keys. From the backend folder:

    .venv\Scripts\python scripts\evaluate_photos.py      (or, from the root: npm run sheets:check)
    .venv\Scripts\python scripts\evaluate_photos.py --model path\to\other.onnx   (compare another model)

Reads every photo in sheet-photos/ (JPEG or PNG). The first letter of the file name
says which answer key it was copied from: A-1.jpg, a-daylight.jpg and A_2.png all use
sheet-photos/keys/A.json.

Prints how many numbers were read right, and saves a marked-up copy of each sheet to
sheet-photos/checked/:
    green   read right
    orange  flagged for a person to check (right or wrong: the review screen catches it)
    red     read WRONG and not flagged: the dangerous kind of mistake
    purple  an empty cell read as a number
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))  # so `app` can be imported when run as a script

from app.data_loader import load_line, load_style  # noqa: E402
from app.digit_model import DigitModel, load_digit_model
from app.sheet_layout import layout_for
from app.sheet_reader import PX_PER_MM, SheetPhotoError, read_straightened, straighten_photo

PHOTOS = Path(__file__).resolve().parents[2] / "sheet-photos"
KEYS, CHECKED = PHOTOS / "keys", PHOTOS / "checked"
COLOURS = {"right": (60, 160, 60), "flagged": (0, 150, 240), "wrong": (40, 40, 220), "ghost": (180, 60, 160)}


@dataclass
class Tally:
    numbers: int = 0
    right: int = 0
    right_flagged: int = 0
    wrong_flagged: int = 0
    wrong_unflagged: int = 0
    ghosts: int = 0
    digits: int = 0
    digits_right: int = 0
    unreadable: list[str] = field(default_factory=list)

    def add(self, other: Tally) -> None:
        for name in ("numbers", "right", "right_flagged", "wrong_flagged", "wrong_unflagged", "ghosts", "digits", "digits_right"):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        self.unreadable += other.unreadable


def pct(part: int, whole: int) -> str:
    return f"{part / whole:6.1%}" if whole else "     -"


def check(photo: Path, layout, model) -> tuple[Tally, np.ndarray | None]:
    tally = Tally()
    key_file = KEYS / f"{photo.name[0].upper()}.json"
    if not key_file.exists():
        tally.unreadable.append(f"{photo.name}: no key {key_file.name}")
        return tally, None
    truth = {(c["operation_id"], c["hour"]): c["value"] for c in json.loads(key_file.read_text(encoding="utf-8"))["cells"]}
    try:
        sheet = straighten_photo(photo.read_bytes(), layout)
    except SheetPhotoError as error:
        tally.unreadable.append(f"{photo.name}: {error}")
        return tally, None
    cells = read_straightened(sheet, layout, model)

    picture = cv2.cvtColor(sheet.page, cv2.COLOR_GRAY2BGR)
    row_index = {row.operation_id: i for i, row in enumerate(layout.rows)}
    for cell in cells:
        expected = truth.get((cell.operation_id, cell.hour))
        if expected is None:
            if cell.value is None:
                continue
            tally.ghosts += 1
            outcome = "ghost"
        else:
            tally.numbers += 1
            written = str(expected).rjust(len(cell.digits))
            for char, digit in zip(written, cell.digits, strict=True):
                if char != " ":
                    tally.digits += 1
                    tally.digits_right += digit.digit == int(char)
            if cell.value == expected:
                tally.right += 1
                tally.right_flagged += cell.needs_check
                outcome = "flagged" if cell.needs_check else "right"
            elif cell.needs_check:
                tally.wrong_flagged += 1
                outcome = "flagged"
            else:
                tally.wrong_unflagged += 1
                outcome = "wrong"

        r = row_index[cell.operation_id]
        boxes = layout.rows[r].boxes[cell.hour]
        dx, dy = sheet.offsets[r, cell.hour]
        top_left = (round(boxes[0].x * PX_PER_MM + dx) - 3, round(boxes[0].y * PX_PER_MM + dy) - 3)
        bottom_right = (round(boxes[-1].right * PX_PER_MM + dx) + 3, round(boxes[-1].bottom * PX_PER_MM + dy) + 3)
        cv2.rectangle(picture, top_left, bottom_right, COLOURS[outcome], 3)
        if outcome != "right":
            read = "-" if cell.value is None else str(cell.value)
            cv2.putText(picture, read, (top_left[0], top_left[1] - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.6, COLOURS[outcome], 2)
    return tally, picture


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
    photos = sorted(p for p in PHOTOS.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"}) if PHOTOS.exists() else []
    if not photos:
        sys.exit(f"No photos in {PHOTOS}. See sheet-photos/README.md.")
    style, line = load_style(), load_line()
    parser = argparse.ArgumentParser(description="Check the sheet reader on real photos.")
    parser.add_argument("--model", type=Path, help="another .onnx model to try instead of the app's (to compare)")
    args = parser.parse_args()
    layout = layout_for(style, line)
    model = DigitModel(args.model) if args.model else load_digit_model()
    if args.model:
        print(f"model: {args.model}")
    CHECKED.mkdir(exist_ok=True)

    print(f"{'photo':24} {'numbers':>7} {'right':>7} {'flagged':>8} {'missed':>7} {'ghosts':>6} {'digits':>7}")
    total = Tally()
    for photo in photos:
        tally, picture = check(photo, layout, model)
        total.add(tally)
        if picture is None:
            print(f"{photo.name:24} could not be read")
            continue
        cv2.imwrite(str(CHECKED / f"{photo.stem}.jpg"), picture, [cv2.IMWRITE_JPEG_QUALITY, 85])
        flagged = tally.right_flagged + tally.wrong_flagged
        print(
            f"{photo.name:24} {tally.numbers:>7} {pct(tally.right, tally.numbers)} {pct(flagged, tally.numbers):>8}"
            f" {tally.wrong_unflagged:>7} {tally.ghosts:>6} {pct(tally.digits_right, tally.digits)}"
        )

    n = total.numbers
    print()
    print(f"numbers read right       {pct(total.right, n)}  ({total.right} of {n})")
    print(f"digits read right        {pct(total.digits_right, total.digits)}")
    print(f"flagged for a person     {pct(total.right_flagged + total.wrong_flagged, n)}")
    print(f"wrong and NOT flagged    {pct(total.wrong_unflagged, n)}  ({total.wrong_unflagged})  <- the number that matters most")
    print(f"empty cells read as numbers: {total.ghosts}")
    if n:
        print(f"after the supervisor checks the flagged ones: {pct(n - total.wrong_unflagged, n)} right")
    for problem in total.unreadable:
        print("could not read:", problem)
    print(f"\nmarked-up sheets: {CHECKED}")


if __name__ == "__main__":
    main()
