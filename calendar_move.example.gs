// Lets Gains Brain move or skip one workout in Google Calendar. Runs in your Google account as an
// Apps Script web app; see "Moving and skipping workouts" in README.md for setup.
// It only ever touches events titled "Billy Lifting" or "Billy Muay Thai".
const SECRET = "PASTE_YOUR_SECRET";
const TITLES = { "lifting": /^billy lifting\b/i, "muay thai": /^billy muay thai\b/i };

function doPost(e) {
  let out;
  try {
    out = handle(JSON.parse(e.postData.contents));
  } catch (err) {
    out = { ok: false, error: String(err.message || err) };
  }
  out.v = 2; // lets the app tell when this script is too old to skip workouts
  return ContentService.createTextOutput(JSON.stringify(out)).setMimeType(ContentService.MimeType.JSON);
}

// q: { secret, calendar, kind, from: "YYYY-MM-DD" (the day it's on now), to: "YYYY-MM-DD", time: "HH:MM" }
// or { secret, calendar, kind, from, skip: true } to delete that one workout,
// or { secret, calendar, ping: true } to check the setup without changing anything.
function handle(q) {
  if (q.secret !== SECRET) return { ok: false, error: "wrong secret" };
  const cal = CalendarApp.getCalendarById(q.calendar);
  if (!cal) return { ok: false, error: "calendar not found" };
  if (q.ping) return { ok: true };
  const title = TITLES[q.kind], tz = cal.getTimeZone();
  if (!title) return { ok: false, error: "unknown workout" };

  const at = (day, time) => Utilities.parseDate(day + " " + time, tz, "yyyy-MM-dd HH:mm");
  const dayStart = at(q.from, "00:00"), dayEnd = new Date(dayStart.getTime() + 26 * 3600e3); // covers a 25-hour day
  const found = cal.getEvents(dayStart, dayEnd).filter((ev) => title.test(ev.getTitle()) && !ev.isAllDayEvent()
    && Utilities.formatDate(ev.getStartTime(), tz, "yyyy-MM-dd") === q.from);
  if (found.length !== 1) return { ok: false, error: (found.length ? "more than one" : "no") + " matching workout in the calendar on " + q.from };

  // For a repeating event, getEvents returns single occurrences, so only this one changes.
  const ev = found[0];
  if (q.skip) {
    ev.deleteEvent();
    return { ok: true };
  }
  const length = ev.getEndTime() - ev.getStartTime(), start = at(q.to, q.time);
  ev.setTime(start, new Date(start.getTime() + length));
  return { ok: true };
}
