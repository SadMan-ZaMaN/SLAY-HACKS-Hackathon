# Digit reader

A small convolutional network that reads one handwritten digit (0–9) from a box on LineSathi's printed hourly sheet. It's trained here with PyTorch and exported to ONNX. The backend runs the exported file with onnxruntime (`backend/app/digit_model.py`), so the server doesn't need PyTorch.

## Results

Run `20261209-233417`: 8 epochs, 13 minutes on a laptop CPU.

| Measure | Result |
|---|---|
| MNIST test set (10,000 digits by writers not in training) | **99.59%** |
| Same digits, augmented to look like phone photos ("hard") | **99.25%** |
| Print-style digits from 3 font families held out of training (validation) | **99.5%** |
| Size | 468,010 weights, 1.9 MB |
| Speed (onnxruntime, CPU) | a full sheet of 792 boxes in about 90 ms |

### On real photos of hand-filled sheets

Four answer keys (99 numbers each) were copied by hand onto printed sheets and photographed twice each with a phone: 8 photos, 792 numbers, 2,050 digits. None of them was used for training.

| | Version 1: MNIST only | Version 2: + fonts, line-based alignment |
|---|---|---|
| Numbers read right | 80.9% | **96.6%** |
| Digits read right | 92.0% | **98.6%** |
| Flagged for the supervisor to check | 68.6% | **21.6%** |
| Wrong and **not** flagged | 16 (2.0%) | **0** |
| Empty boxes read as numbers | 0 | 0 |
| Right after the supervisor checks the flagged numbers | 98.0% | **100%** |

Version 1 read a 1 written with a flag and a foot (common outside the US, and rare in MNIST) as a 7: 141 of 640 times. Version 2 adds print-style digits from fonts. Separately, the reader's box alignment now ignores handwriting (`backend/app/sheet_reader.py`, `frame_lines`).

**Caveat:** these 8 photos showed us what to fix, so they're no longer an untouched test. The final accuracy figures will come from fresh photos, written by other people.

### When to ask a person

A number is flagged when any of its digits is less sure than the **sure threshold**, which is **0.8** for this model. `export.py` picks it on the validation sets, never on test data: the lowest threshold from 0.50 to 0.95 at which "sure" digits are right at least 99.8% of the time on both augmented MNIST (99.81%) and held-out fonts (100%). The threshold is stored in the model card, so a retrained model comes with its own.

## Input and output

| | |
|---|---|
| Input `images` | float32 `[batch, 1, 28, 28]`, 0 = paper, 1 = ink, MNIST framing (digit fitted to 20×20, centre of mass in the middle) |
| Output `probabilities` | float32 `[batch, 10]`, chance of each digit; rows sum to 1 |

Normalisation and softmax are built into the ONNX graph. The full card, with a SHA-256 of the model file, is `backend/app/models/digit_cnn.json`, and a backend test checks that it matches the file.

## How it was trained

- **Data:** MNIST. The 60,000 training digits are split with a fixed seed into 54,000 for training and 6,000 for validation. The 10,000 test digits are only used once, at the end.
- **Print-style digits:** 600 digits rendered from 37 free fonts (`digits/fonts.py`), both handwriting fonts (Kalam, Patrick Hand, Caveat, school-handwriting fonts and others) and print fonts. Each batch adds 32 of them to 128 MNIST digits. Three font families (Handlee, Lato, PT Serif) are held out as a validation set.
- **Augmentation:** a fresh random change on every batch:
  - rotation ±12° and shear ±10°
  - zoom 0.85–1.15 and shift ±2.5 px
  - thicker or thinner strokes
  - blur
  - a faint line at one edge (a leftover box border)
  - weaker ink, tinted paper, camera grain
  - elastic distortion (Simard et al., 2003): a smooth random warp that makes strokes wobble like a hand's. It's applied to 30% of MNIST digits and 90% of font digits, so a font digit looks handwritten.
- **Model:** two blocks of [3×3 conv → BatchNorm → ReLU] ×2 + max-pool (32 and 64 channels), then dropout → 128 → dropout → 10.
- **Training:** AdamW (weight decay 1e-4), one-cycle learning rate peaking at 3e-3, batch 128, label smoothing 0.05. It keeps the epoch with the best combined accuracy on plain, augmented and held-out-font validation.
- **Export:** ONNX opset 20 with a dynamic batch axis. The export is checked against PyTorch on all 10,000 test digits; the largest difference is 4.5e-7, with the same answer every time. The export also calibrates the sure threshold (above).

## Run it

From the project root (Windows):

```sh
npm run setup:ml     # once: ml/.venv with CPU-only PyTorch
npm run ml:train     # train; writes ml/runs/<timestamp>/ (best.pt, metrics.json, mistakes.png)
npm run ml:export    # export the newest run to backend/app/models/ and check it
npm test             # backend tests, including the exported model
```

`npm run ml:train -- --font-share 0` trains without font digits, and `-- --no-augment` without augmentation, for comparison. `npm run sheets:check -- --model <file.onnx>` compares any model on the real photos in `sheet-photos/`. MNIST downloads to `ml/data/` on first use. `ml/data/` and `ml/runs/` are not committed.

## Limits

- The real-photo results come from 8 photos of 4 sheets. That's a small sample, and they were used to find problems (see above). More writers and fresh photos are needed.
- 1 and 4 are still the weak digits: a flagged 1 is read as 7 about 4% of the time, and 4 is flagged about 40% of the time. A second check, comparing each number with what that step can make in an hour, will catch a 1 read as 7 in the hundreds place.
- Western digits only. Many factory floors write Bangla digits. The one Bangla digit dataset we could verify (CMATERdb) is licensed for non-commercial use only. Some Bangla digits also look like other Western ones (৪ and 8, ৭ and 9), so a mixed model would need to know which script a sheet uses.

## Credits

- MNIST database: Yann LeCun, Corinna Cortes and Christopher J. C. Burges. Used under CC BY-SA 3.0. Fifty test digits are included as a test fixture in `backend/tests/fixtures/mnist_sample.npz`.
- Fonts, all under the SIL Open Font License, from the Google Fonts repository: Kalam, Patrick Hand, Caveat, Indie Flower, Gochi Hand, Architects Daughter, Shadows Into Light, Handlee, Nanum Pen Script, Itim, Mali, Delius, Playpen Sans, Edu SA Beginner, Edu NSW ACT Foundation, Sriracha, Roboto, Noto Sans, Open Sans, Lato, Source Sans 3, Work Sans, IBM Plex Sans, Roboto Mono, Courier Prime, Space Mono, Atkinson Hyperlegible, Oswald, Merriweather, PT Serif, Fira Sans, Inconsolata. They're downloaded to `ml/data/fonts/` (not committed) with their licences.
- Built with PyTorch, torchvision, ONNX and onnxruntime.
