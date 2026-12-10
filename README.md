# SLAY-HACKS-Hackathon

## Run it locally (Windows)

You need Python 3.12+ and Node.js 20+.

```sh
npm run setup   # first time only: creates backend/.venv and installs everything
npm run dev     # starts the API and the web app together
```

Then open http://localhost:5173. Press `Ctrl+C` to stop both.

The app saves each working day (plan and hourly counts) in `backend/linesathi.db`, which is not committed. Delete it to start over.

| Command | What it does |
|---|---|
| `npm run dev` | API on port 8000 (restarts when backend code changes) and the web app on port 5173 |
| `npm test` | Backend tests |
| `npm run build` | Type-checks and builds the web app |
| `npm run setup:ml` | Optional, only to retrain the digit reader: creates `ml/.venv` with CPU-only PyTorch (a large download) |
| `npm run ml:train` | Trains the digit reader on MNIST; results go to `ml/runs/` |
| `npm run ml:export` | Exports the newest run to `backend/app/models/digit_cnn.onnx` and checks it matches PyTorch |
| `npm run sheets:keys` | Makes a blank hourly sheet and answer keys A–D in `sheet-photos/keys/`, for testing the reader on real handwriting |
| `npm run sheets:check` | Reads every photo in `sheet-photos/`, compares it with its key, and saves marked-up copies (see `sheet-photos/README.md`) |
| `npm run forecast:curve` | Measures, with the optimizer, how much output the line keeps when people are absent, for the order forecast. Only needed when the line file changes (about 25 minutes) |
| `npm run forecast:calibrate` | Checks whether the order forecast's chances are honest: forecasts orders on pretend lines whose true habits it never sees, then counts how many of the "about 80%" orders really shipped on time (a few minutes) |
| `npm run learning:simulate` | Runs a pretend line for 10 days and compares plans made from the line file's speeds with plans made from learned speeds (about a minute) |
