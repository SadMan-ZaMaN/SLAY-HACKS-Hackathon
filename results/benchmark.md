# Benchmark

*50 random mornings on the sample 43-person polo line; each worker absent with a 6% chance (0–7 absent, median 2). Made by `npm run benchmark` on 2026-12-18.*

| Shirts an hour | Usual seating | Supervisor's quick fix | LineSathi |
|---|---|---|---|
| Median | 0.0 | 94.5 | **159.9** |
| Mean | 40.7 | 88.5 | **151.6** |
| Worst morning | 0.0 | 0.0 | **0.0** |
| Mornings the line stops (0 an hour) | 30 of 50 | 4 of 50 | **1 of 50** |
| Median people moved | 0 | 1 | 9.5 |

- LineSathi made more than the quick fix on 49 of 50 mornings, the same on 1, and less on 0; median gain +59.6 shirts an hour.
- For comparison, the full line with everyone present and the usual seating makes 109.8 an hour.
- The solver settled all three of its rounds (the most shirts, then the fewest moves, then the most shirts with those moves) within its time limit on 13 of 50 mornings; on the rest it gives the best plan it found in time. It took a median 4.8 s (longest 6.4 s) on 16 processor threads.
- Morning 32 (7 absent) can't run with any seating: nobody present is trained for armhole top stitch.
