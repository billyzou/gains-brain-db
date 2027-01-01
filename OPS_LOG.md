# Ops log

Manual changes to the saved data, newest first: why, what was run, how it was checked.

## 2027-01-01: rename "Dumbell Lateral Raise" to "Dumbbell Lateral Raise"

- **Why:** typo in the name.
- **What was run:** a one-off script through `/api/data` that changed the name in the log and the plan, like a rename in the Exercises tab.
- **Checked:** the script confirmed that only the name changed.

## 2027-01-01: remove Kettlebell Swing from the plan

- **Why:** it was on both Tuesday plans but had never been logged, so it would have shown up as "Left over" after almost every Tuesday workout.
- **What was run:** a one-off script through `/api/data` that removed it from Tuesday A and B in `data.json`. `seed.json`, the starting plan for a fresh setup, still has it.
- **Checked:** rehearsed on a copy first; nothing in the log changed.

## 2027-01-01: log missed belt squats, clear old add-on cards

- **Why:** Belt squats on Oct 20, Nov 17 and Dec 1 had reps entered but were never checked off (confirmed done). Separately, add-on exercises used to stay in `extras` after being logged; the app now removes them when checked off, so the old ones would have shown up as "Not checked off".
- **What was run:** a one-off script through `/api/data` that moved the three belt squat drafts into the log and removed 19 add-ons whose exercise was already logged that day. Two were kept to decide on in the app: Wrist Curls on Dec 6 and the second Bench Press on Dec 24.
- **Run twice:** an old open copy of the app saved over the first run seconds later (it held no new workouts). Re-run after the server restart, which now refuses saves from old copies.
- **Checked:** rehearsed on a copy first; afterwards the log has all 6 belt squat sessions. The data from before is in `~/gains-brain-backups/data-2027-01-01-before-cleanup.json`.
