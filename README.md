<p align="center"><img src="docs/logo.svg" width="120" alt="Gains Brain logo"></p>

# Gains Brain

A small web app for tracking my workout plan, weights, and reps. It reads workout moves from Google Calendar. On a phone it's a single column with tabs at the bottom; on a wider screen the tabs and week move to a sidebar and cards sit in columns. The Trends tab charts each exercise over time.

<p align="center">
  <img src="docs/screenshots/today.png" width="260" alt="A workout day with weight and reps for each exercise">
  <img src="docs/screenshots/log.png" width="260" alt="A day's log of completed exercises">
  <img src="docs/screenshots/calendar.png" width="260" alt="Calendar tab with planned and completed days">
</p>

## Run

```
python3 server.py
```

Then open the printed address on your phone (same Wi-Fi). Needs Python 3.9+ and nothing else.

On iPhone, open it in Safari and tap Share → Add to Home Screen. It opens full-screen like an app.

## Exercises

The Exercises tab is the list everything else picks from: each exercise's name, rep range, main muscle, and how its total weight is worked out. It's the only place to add, rename or delete one. Renaming keeps the history together, and deleting leaves past workouts in the log. The A | B switch moves an exercise to the other week's plan on the same day. On the Today tab, **Edit** changes which exercises are on a day's plan.

## Calendar

The Calendar tab shows everything in the calendar at `calendar_url.txt`, as a week on a wide screen and one day at a time on a phone, or as a month of workouts. Tap a workout to move it. The app has no login, so only workouts show by name; the server sends everything else as "Busy". Events that repeat other than daily or weekly aren't drawn, and the page says how many.

## Moving and skipping workouts

Tap **Move** on a workout to change its day or time, or **Skip this one** to delete it. Only that one occurrence changes in Google Calendar. This needs `calendar_url.txt` and a small script in your Google account; until both are set up, the Move button is hidden.

1. Put a long random password in `calendar_move_secret.txt`. Copy `calendar_move.example.gs` to `calendar_move.gs` and put the same password in it.
2. At [script.google.com](https://script.google.com), create a project, paste in `calendar_move.gs`, and choose Deploy → New deployment → Web app, with "Execute as: Me" and "Who has access: Anyone".
3. Save the web app URL (it ends in `/exec`) in `calendar_move_url.txt`.

If `calendar_move.example.gs` changes later, paste the new version in and use Deploy → Manage deployments → Edit → New version, which keeps the same URL.

Only the example file is in git.

## Splitting a workout

If you check off only part of a workout, the rest shows up on the Today tab as "Left over" for the next 6 days. Tap **Do today** to add an exercise to today, or **Drop** to leave it out. Each exercise is logged on the day you do it, and the calendar doesn't change.

## Saving and backups

- Edits are kept in the browser until the server has them, so an open page works offline and syncs later. Edits from two devices are combined.
- Every save also updates that day's copy in `~/gains-brain-backups` (set `GAINS_BACKUP_DIR` to change it). To restore, stop the server and copy one over `data.json`.
- `/api/health` returns 500 if the last backup failed.

## Files

- `index.html`: the app
- `server.py`: serves the app, saves data, and reads the calendar
- `manifest.webmanifest`, `icon-*.png`: Home Screen app name and icons (`icon.svg` is the source)
- `favicon.svg`, `favicon.png`: browser tab icon, the logo alone with no background
- `docs/logo.svg`, `docs/screenshots/`: the logo and screenshots above
- `seed.json`: the starting plan, used when `data.json` doesn't exist yet
- `data.json`: your plan and log (created on first save, not in git). See `data.example.json` for the format.
- `OPS_LOG.md`: one-off fixes made by hand to the saved data
- `calendar_url.txt`: optional Google Calendar secret iCal address (not in git). Copy `calendar_url.example.txt` and paste in your own.
