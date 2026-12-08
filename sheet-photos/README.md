# Test photos

Real photos of hand-filled hourly sheets, used to measure how well LineSathi reads them. Photos and generated files here are not committed (see `.gitignore`); only this README is.

## Make a test photo

1. **Make the keys.** From the project root: `npm run sheets:keys`. This writes `keys/`:
   - `blank.pdf`: the sheet to write on. **Print one per key** (A4, one page per sheet).
   - `A.pdf` to `D.pdf`: answer keys with the numbers to copy. No need to print these; reading them on a screen is fine.
2. **Copy the numbers.** Take a blank sheet and a key. Copy every number into the same boxes, one digit per box, in normal handwriting with a normal pen. Leave the other hours empty. One key is 99 numbers, about 10 minutes.
   - Ask other people to fill a key too (C and D are spare), so the test covers more than one person's handwriting.
3. **Photograph it** with your phone: the whole sheet, all four black corner squares in view. Mix the conditions:
   - daylight by a window, and under a tube light at night
   - straight from above, and at a slant
   - flat on a table, and a little curled or held in the hand
   - with your shadow over part of it
4. **Name each photo after its key** and put it in this folder: `A-1.jpg`, `A-2.jpg`, `B-1.jpg` ... Only the first letter matters.
5. **Check them.** From the project root: `npm run sheets:check`. It prints how many numbers were read right, and saves marked-up copies to `checked/`:
   - green: read right
   - orange: flagged for a person to check
   - red: read wrong and not flagged (the mistakes that matter)
   - purple: an empty cell read as a number
