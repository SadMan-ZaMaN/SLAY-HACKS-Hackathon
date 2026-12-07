# Digit reader

A small convolutional network that reads one handwritten digit (0–9) from a box on LineSathi's printed hourly sheet. It's trained here with PyTorch and exported to ONNX. The backend runs the exported file with onnxruntime (`backend/app/digit_model.py`), so the server doesn't need PyTorch.

## Results

Run `20261207-233705`: 8 epochs, 10.5 minutes on a laptop CPU.

| Measure | Result |
|---|---|
| MNIST test set (10,000 digits by writers not in training) | **99.54%** |
| Same digits, augmented to look like phone photos ("hard") | **99.33%** |
| Hard digits where the model is at least 90% sure | 91.7% of them, and **99.98%** of those are right |
| Size | 468,010 weights, 1.9 MB |
| Speed (onnxruntime, CPU) | a full sheet of 792 boxes in about 90 ms |

The third row matters most for the product. The app accepts confident readings and asks the supervisor to check the rest, so what counts is that confident answers are almost never wrong.

The most common mistakes are 9 read as 4, 6 read as 1, and 1 read as 7. Each run saves the misread test digits to `runs/<run>/mistakes.png`.

## Input and output

| | |
|---|---|
| Input `images` | float32 `[batch, 1, 28, 28]`, 0 = paper, 1 = ink, MNIST framing (digit fitted to 20×20, centre of mass in the middle) |
| Output `probabilities` | float32 `[batch, 10]`, chance of each digit; rows sum to 1 |

Normalisation and softmax are built into the ONNX graph. The full card, with a SHA-256 of the model file, is `backend/app/models/digit_cnn.json`, and a backend test checks that it matches the file.

## How it was trained

- **Data:** MNIST. The 60,000 training digits are split with a fixed seed into 54,000 for training and 6,000 for validation. The 10,000 test digits are only used once, at the end.
- **Augmentation:** a fresh random change on every batch:
  - rotation ±12° and shear ±10°
  - zoom 0.85–1.15 and shift ±2.5 px
  - thicker or thinner strokes
  - blur
  - a faint line at one edge (a leftover box border)
  - weaker ink, tinted paper, camera grain
- **Model:** two blocks of [3×3 conv → BatchNorm → ReLU] ×2 + max-pool (32 and 64 channels), then dropout → 128 → dropout → 10.
- **Training:** AdamW (weight decay 1e-4), one-cycle learning rate peaking at 3e-3, batch 128, label smoothing 0.05. It keeps the epoch with the best plain + augmented validation accuracy.
- **Export:** ONNX opset 20 with a dynamic batch axis. The export is checked against PyTorch on all 10,000 test digits; the largest difference is 5.7e-7, with the same answer every time.

## Run it

From the project root (Windows):

```sh
npm run setup:ml     # once: ml/.venv with CPU-only PyTorch
npm run ml:train     # train; writes ml/runs/<timestamp>/ (best.pt, metrics.json, mistakes.png)
npm run ml:export    # export the newest run to backend/app/models/ and check it
npm test             # backend tests, including the exported model
```

`npm run ml:train -- --no-augment` trains on plain MNIST for comparison. MNIST downloads to `ml/data/` on first use. `ml/data/` and `ml/runs/` are not committed.

## Limits

- It's trained on MNIST, not on photos of our sheet. Accuracy on real photographed sheets still has to be measured (Day 5, with handwritten test sheets).
- Western digits only. Many factory floors write Bangla digits. The one Bangla digit dataset we could verify (CMATERdb) is licensed for non-commercial use only. Some Bangla digits also look like other Western ones (৪ and 8, ৭ and 9), so a mixed model would need to know which script a sheet uses.
- MNIST's writers were mostly American. Local styles, such as a 1 with a long flag or a crossed 7, are covered only by augmentation, and that is the most likely gap.

## Credits

- MNIST database: Yann LeCun, Corinna Cortes and Christopher J. C. Burges. Used under CC BY-SA 3.0. Fifty test digits are included as a test fixture in `backend/tests/fixtures/mnist_sample.npz`.
- Built with PyTorch, torchvision, ONNX and onnxruntime.
