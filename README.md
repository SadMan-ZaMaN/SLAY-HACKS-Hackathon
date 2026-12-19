# LineSathi

**A phone app that helps a small garment factory ship its orders on time.** Every morning it works out who should sit where on the sewing line. Every hour it reads the paper count sheet from a photo and finds what is slowing the line. And it says, as an honest chance, whether the order will ship on time.

No sensors, no paid software, no API keys. *Sathi* (সাথী) is Bangla for companion.

**[Try the live demo](https://linesathi.onrender.com)**: no login, and a short guide walks you through it. Every visitor gets their own copy, so try anything. It runs on a free server that sleeps when nobody is using it, so the first page can take about half a minute to open.

| Plan the morning | Check the photo | Find the slow step | Forecast the order |
|---|---|---|---|
| <img src="docs/images/morning-plan.png" width="200" alt="The morning plan: 137 shirts an hour with three people absent and nine moves"> | <img src="docs/images/check-the-numbers.png" width="200" alt="Handwritten counts from the photo beside the numbers the app read, ready to check and save"> | <img src="docs/images/this-hour.png" width="200" alt="One hour's result: 88 shirts finished of 137 planned, with collar making the slowest step"> | <img src="docs/images/order-forecast.png" width="200" alt="The order forecast: a 68% chance without overtime, 94% with one extra hour a day"> |

## The problem

A shirt is sewn by a row of people, each doing one or two small steps. The line is only as fast as its slowest step.

Some people are absent most mornings, so a supervisor has to rearrange the line from memory, juggling who can do which step, which machines there are, and the ship date. Through the day, each step's output is written on paper every hour, but nobody has time to work out what those numbers mean. A slow step goes unnoticed and the order slips.

Large factories can buy sensors and planning software. Small ones have paper and a phone, so LineSathi works with those.

## What it does

1. **Morning plan.** Tap who is absent. The app finds the seating that makes the most shirts, then the fewest moves that get there, and compares it with a supervisor's usual quick fix.
2. **This hour.** Print the count sheet, fill it in by hand, photograph it. The app reads the numbers and marks the ones it isn't sure of. It then shows the real bottleneck and the one change that would help most.
3. **Order.** See the chance of shipping on time, what overtime would change, what is safe to promise the buyer, and whether the line can take another order.
4. **Safeguards.** See the limits the app keeps to, and where each one stands today.

It also learns. Confirmed counts show how fast each job really goes, and the next morning's plan uses those speeds. The Morning and This hour screens are in English and Bangla.

## Results

### Better plans on 50 random mornings

The sample line has 43 people. Each is absent with a 6% chance. "Usual seating" means nobody moves; the "quick fix" imitates a supervisor covering the gaps by rule of thumb.

| Shirts an hour | Usual seating | Supervisor's quick fix | LineSathi |
|---|---|---|---|
| Median | 0.0 | 94.5 | **159.9** |
| Mean | 40.7 | 88.5 | **151.6** |
| Worst morning | 0.0 | 0.0 | **0.0** |
| Mornings the line stops (0 an hour) | 30 of 50 | 4 of 50 | **1 of 50** |
| Median people moved | 0 | 1 | 9.5 |

LineSathi beat the quick fix on 49 of the 50 mornings and matched it on the other. The cost is more moves; a slider lets the supervisor trade output for fewer. On the one morning it couldn't run the line, nobody present was trained for one of the steps.

Source: [results/benchmark.md](results/benchmark.md), made by `npm run benchmark`. These are planned outputs on a synthetic line, not measurements from a factory.

### The other parts

| What was tested | Result | Source |
|---|---|---|
| Digit reader, on the 10,000 MNIST test digits | 99.59% right | [model card](backend/app/models/digit_cnn.json) |
| Sheet reader, on 8 phone photos of hand-filled sheets | 96.6% of 792 numbers right, 21.6% marked for checking, none wrong without being marked | [ml/README.md](ml/README.md#on-real-photos-of-hand-filled-sheets) |
| Forecast, on simulated orders given about an 85% chance | 84–86% shipped on time | [calibration.json](backend/app/data/calibration.json) |
| Plans made from learned speeds, second week of 3 simulated runs | 16–19% more shirts an hour | [results/learning.txt](results/learning.txt) |

**The 8 photos are not a fair test.** They showed me what to fix, so the reader has been tuned on them. A test on fresh sheets, filled in by other people, is still to come and will be added here.

## How it works

```
  Phone browser: React + TypeScript
        |
        |  JSON over HTTP
        v
  FastAPI server
        |-- seating plan      OR-Tools CP-SAT solver
        |-- sheet reader      OpenCV, then a small neural network (ONNX)
        |-- learned speeds    confirmed counts blended with the starting guess
        |-- order forecast    5,000 simulated futures
        |-- safeguards        overtime law, reachable targets, privacy check
        |
        v
  SQLite: days, plans, hourly counts, the order
```

One server does everything: FastAPI also serves the built web app. The network is trained separately in [ml/](ml/README.md), so the server doesn't need PyTorch.

### The AI, and why each part is there

| Part | Method | Why this one |
|---|---|---|
| [Seating plan](backend/app/optimizer.py) | Constraint optimization | Every plan must obey hard rules about skills and machines. A solver guarantees that; a learned model wouldn't. |
| [Digit reader](ml/README.md) | A convolutional network I trained on MNIST and digits drawn from free fonts | It runs on our own server, so photos never go to an outside AI service. |
| [Sheet reader](backend/app/sheet_reader.py) | Computer vision | Corner markers straighten a tilted photo, so each digit is read from its own box. |
| [Learned speeds](backend/app/skill_learning.py) | A weighted average that starts from a guess | It works from the first day and moves only as evidence builds up. |
| [Forecast](backend/app/forecast.py) | Monte Carlo simulation | A chance is more honest than a single date, and it can be tested. |

### Responsible by design

- **A person decides.** The app suggests; nothing changes until the supervisor accepts, and they can keep anyone in their seat.
- **It says when it's unsure.** Doubtful digits are marked for checking instead of guessed.
- **Nobody is ranked.** Individual speeds stay on the server. [A test](backend/tests/test_safeguards.py) checks that no API answer contains one.
- **Overtime stays within limits.** It never plans more than 2 hours a day, and it counts overtime against a yearly limit of 416 hours, following my reading of the Bangladesh Labour Act, 2006.
- **Targets must be reachable.** If an order needs more than the line can make, the app says what to promise instead.

## What is real and what is made up

| Data | Status |
|---|---|
| The polo shirt's 33 steps and their times | **Real**, from a [published operation bulletin](https://textilesscholars.blogspot.com/2019/08/operation-bulletin-of-polo-t-shirt-with.html) |
| The 43 workers, their names, skills and speeds | **Synthetic** |
| The demo's working days, counts and order | **Simulated** |
| The demo's sample photo | **Drawn by the app**, using handwritten MNIST digits the reader wasn't trained on |
| The photos used to test the sheet reader | **Real** phone photos of sheets filled in by hand; not published |

## Limits

- It hasn't been tried in a factory yet.
- It handles one line and one style at a time, and has no user accounts.
- The sheet reader knows English digits only. The Order and Safeguards screens are in English only.
- The forecast assumes each day's luck is independent. When good and bad days come in runs, it is too confident: orders it gave about an 85% chance shipped 74–78% of the time ([same file](backend/app/data/calibration.json)).
- The live demo has a tenth of a processor. The plans its guide leads to are worked out ahead of time; an unusual set of absences is solved on the spot, which takes longer and can give a weaker plan than on a laptop. The app says so when it happens.

## Run it yourself

**With Docker**, on any system:

```sh
docker build -t linesathi .
docker run --rm -p 7860:7860 linesathi
```

Open http://localhost:7860. This is the same demo as the live link.

**On Windows, for development**, with Python 3.12+ and Node.js 20+:

```sh
npm run setup      # first time only
npm run dev:demo   # the demo, with a working day already in progress
npm run dev        # or an empty app, to use from scratch
```

Open http://localhost:5173. Press `Ctrl+C` to stop. The npm scripts use Windows paths, so use Docker on macOS or Linux.

Your own days are saved in `backend/linesathi.db`, and the demo's in `backend/demo.db`. Neither is committed.

### Tests

```sh
npm test           # 311 backend tests, about 3 minutes
npm run build      # type-checks and builds the web app
```

Run the tests with nothing heavy alongside: the solver works against a clock, so some tests fail on a busy computer.

<details>
<summary>All commands</summary>

| Command | What it does |
|---|---|
| `npm run dev`, `npm run dev:demo` | API on port 8000 and the web app on port 5173, both reloading on changes |
| `npm run serve`, `npm run serve:demo` | The built app and the API from one server on port 8000 (run `npm run build` first) |
| `npm run docker:build`, `npm run docker:run` | The two Docker commands above |
| `npm run benchmark` | The 50-morning benchmark; writes `results/` (about 4 minutes) |
| `npm run learning:simulate` | Compares plans from the starting speeds with plans from learned speeds on a pretend line (1–2 minutes) |
| `npm run forecast:calibrate` | Checks the forecast's chances on pretend lines (a few minutes) |
| `npm run forecast:curve` | Measures how absences reduce output, for the forecast. Needed only when the line file changes (about 25 minutes) |
| `npm run plans:cache` | Records the demo's plans for the small server. Needed after changing the solver or the sample line |
| `npm run sheets:keys`, `npm run sheets:check` | Makes test sheets, then scores the reader on photos of them ([guide](sheet-photos/README.md)) |
| `npm run setup:ml`, `npm run ml:train`, `npm run ml:export` | Installs the training tools, trains the digit reader, exports it ([details](ml/README.md)) |

</details>

### Where things are

| Folder | Contents |
|---|---|
| [backend/app/](backend/app) | The API and everything behind it |
| [backend/tests/](backend/tests) | The tests |
| [backend/scripts/](backend/scripts) | Benchmark, simulations and data preparation |
| [frontend/src/](frontend/src) | The four screens |
| [ml/](ml) | Training and exporting the digit reader |
| [results/](results) | Saved benchmark and simulation results |

## How AI tools were used

I built this alone, with [Claude Code](https://claude.com/claude-code) as a coding assistant. It wrote most of the code with me; I set the direction, made the decisions, filled in test sheets by hand and checked the Bangla. The app itself calls no outside AI service.

## Credits and license

The code is under the [MIT License](LICENSE). These parts keep their own terms:

- **MNIST** handwritten digits, by Yann LeCun and Corinna Cortes, [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/). Used to train the digit reader. A small sample, [`sample_digits.npz`](backend/app/data/sample_digits.npz), is included for the demo's photo.
- **Anek Bangla** and **IBM Plex Mono**, under the SIL Open Font License ([Anek Bangla](backend/app/fonts/OFL-AnekBangla.txt), [IBM Plex Mono](backend/app/fonts/OFL-IBMPlexMono.txt)). The training digits were drawn from other fonts under the same license, listed in [`fonts.py`](ml/digits/fonts.py).
- **The polo shirt bulletin**, from the [Textiles Scholars blog](https://textilesscholars.blogspot.com/2019/08/operation-bulletin-of-polo-t-shirt-with.html).

Made for SLAY HACKS 2026.
