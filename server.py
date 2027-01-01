#!/usr/bin/env python3
"""Tiny local server for Gains Brain. Stdlib only.

Serves index.html and stores everything in data.json next to this file.
If calendar_url.txt holds a Google Calendar secret iCal address, workouts
moved or deleted in that calendar are sent to the page via /api/schedule.
Workouts are moved in the calendar through the Apps Script at calendar_move_url.txt.
Each save is also copied to BACKUP_DIR, one file per day.
Run: python3 server.py [port]
"""
import hashlib
import json
import os
import re
import socket
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data.json")
SEED = os.path.join(HERE, "seed.json")
CAL_URL = os.path.join(HERE, "calendar_url.txt")
MOVE_URL = os.path.join(HERE, "calendar_move_url.txt")
MOVE_SECRET = os.path.join(HERE, "calendar_move_secret.txt")
BACKUP_DIR = os.environ.get("GAINS_BACKUP_DIR", os.path.expanduser("~/gains-brain-backups"))
WORKOUT_TITLE = re.compile(r"^billy (lifting|muay thai)\b", re.I)
STATIC = {  # files besides index.html the page can load, with their content types
    "/manifest.webmanifest": "application/manifest+json",
    "/icon-180.png": "image/png",
    "/icon-192.png": "image/png",
    "/icon-512.png": "image/png",
    "/favicon.svg": "image/svg+xml",
    "/favicon.png": "image/png",
}
_cache = {"body": None}  # last good result, used if Google can't be reached
_moved = {}  # moves just made from the app, shown until the calendar feed catches up
_lock = threading.Lock()  # one save at a time, so the version check and the write can't interleave
_backup = {"error": None}  # why the last backup failed, reported by /api/health


def read_data():
    with open(DATA if os.path.exists(DATA) else SEED, "rb") as f:
        return f.read()


def etag(body):
    """Version of the saved data. A page must send back the one it last saw to save."""
    return '"%s"' % hashlib.sha256(body).hexdigest()[:16]


def backup():
    """Copy data.json to today's file in BACKUP_DIR."""
    if not os.path.exists(DATA):
        return
    try:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        path = os.path.join(BACKUP_DIR, "data-%s.json" % date.today().isoformat())
        with open(path + ".tmp", "wb") as f:
            f.write(read_data())
        os.replace(path + ".tmp", path)
        _backup["error"] = None
    except OSError as e:
        _backup["error"] = str(e)
        print("backup failed:", e, flush=True)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=HERE, **kwargs)

    def do_GET(self):
        if self.path == "/api/data":
            body = read_data()
            self.send_response(200)
            self.send_header("ETag", etag(body))
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/health":  # for the home lab monitor: 500 if the last backup failed
            self.send_response(500 if _backup["error"] else 200)
            self.end_headers()
            self.wfile.write((_backup["error"] or "ok").encode())
        elif self.path.startswith("/api/events?"):
            q = dict(urllib.parse.parse_qsl(self.path.split("?", 1)[1]))
            try:
                first, days = date.fromisoformat(q["from"]), min(int(q["days"]), 42)
            except (KeyError, ValueError):
                return self.send_error(400, "invalid request")
            body = json.dumps(calendar_events(first, first + timedelta(days))).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/schedule":
            body = json.dumps(schedule()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif self.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")  # Home Screen apps otherwise keep a stale copy
            self.end_headers()
            self.wfile.write(body)
            print("page loaded", self.log_date_time_string(), self.client_address[0], self.headers.get("User-Agent", "")[:90], flush=True)
        elif self.path in STATIC:
            with open(os.path.join(HERE, self.path.lstrip("/")), "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", STATIC[self.path])
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def do_PUT(self):
        if self.path != "/api/data":
            return self.send_error(404)
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        try:
            json.loads(raw)
        except ValueError:
            return self.send_error(400, "invalid JSON")
        with _lock:
            if self.headers.get("If-Match") != etag(read_data()):
                return self.send_error(409, "data changed since this page loaded it")
            tmp = DATA + ".tmp"
            with open(tmp, "wb") as f:
                f.write(raw)
            os.replace(tmp, DATA)  # atomic, so a crash never leaves half a file
            backup()
        self.send_response(204)
        self.send_header("ETag", etag(raw))
        self.end_headers()
        print("saved", self.log_date_time_string(), flush=True)

    def do_POST(self):
        # Requiring JSON stops other websites from posting here through your browser.
        if self.path != "/api/move" or self.headers.get("Content-Type") != "application/json":
            return self.send_error(404)
        try:
            out = move(json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)))))
        except (ValueError, KeyError, TypeError):
            return self.send_error(400, "invalid request")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(out).encode())

    def log_message(self, fmt, *args):
        pass


def parse_ics(text):
    """Return VEVENTs as dicts of NAME -> list of (params, value)."""
    lines = re.sub(r"\r?\n[ \t]", "", text).splitlines()  # unfold continuation lines
    events, ev = [], None
    for line in lines:
        if line == "BEGIN:VEVENT":
            ev = {}
        elif line == "END:VEVENT":
            events.append(ev)
            ev = None
        elif ev is not None and ":" in line:
            head, value = line.split(":", 1)
            name, *params = head.split(";")
            ev.setdefault(name.upper(), []).append((dict(p.split("=", 1) for p in params if "=" in p), value))
    return events


def local_date(params, value):
    """Turn an iCal date/datetime into a date in this computer's time zone."""
    if params.get("VALUE") == "DATE" or len(value) == 8:
        return date(int(value[:4]), int(value[4:6]), int(value[6:8]))
    return local_datetime(params, value).date()


def local_time(params, value):
    """Start time as "HH:MM", or "" for an all-day event."""
    return "" if params.get("VALUE") == "DATE" or len(value) == 8 else local_datetime(params, value).strftime("%H:%M")


def local_datetime(params, value):
    dt = datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        dt = dt.replace(tzinfo=timezone.utc)
    elif "TZID" in params:
        dt = dt.replace(tzinfo=ZoneInfo(params["TZID"]))
    else:
        return dt
    return dt.astimezone()


def sun0(d):
    return (d.weekday() + 1) % 7  # Sun=0 … Sat=6, matching the page


def kind(title):
    return WORKOUT_TITLE.match(title).group(1).lower()


def schedule():
    """The calendar feed's changes, plus moves just made from the app that it doesn't show yet."""
    s = feed()
    if not s["ok"]:
        return s
    s = dict(s, canMove=os.path.exists(MOVE_URL) and os.path.exists(MOVE_SECRET))
    for key, (m, expires) in list(_moved.items()):
        if m["to"] is None:  # skipped
            if time.time() > expires or any((kind(c["title"]), c["date"]) == key for c in s["cancels"]):
                _moved.pop(key, None)
                continue
            s["cancels"] = s["cancels"] + [{"date": m["from"], "day": m["day"], "title": m["title"]}]
            for name in ("moves", "retimes"):
                s[name] = [x for x in s[name] if (kind(x["title"]), x["from"]) != key]
            continue
        same = [x for x in s["moves"] + s["retimes"] if (kind(x["title"]), x["from"]) == key]
        if time.time() > expires or any((x["to"], x["time"]) == (m["to"], m["time"]) for x in same):
            _moved.pop(key, None)
            continue
        for name in ("moves", "retimes"):
            s[name] = [x for x in s[name] if x not in same]
        name = "moves" if m["to"] != m["from"] else "retimes"
        s[name] = s[name] + [m]
    return s


def move(q):
    """Move or skip one workout in Google Calendar.

    q: kind, orig (its regular date), from (the date it's on now), then to and time, or skip: true.
    """
    change = {"skip": True} if q.get("skip") is True else {"to": q["to"], "time": q["time"]}
    for d in [q["orig"], q["from"]] + ([] if "skip" in change else [q["to"]]):
        date.fromisoformat(d)
    if "skip" not in change:
        datetime.strptime(q["time"], "%H:%M")
    if q["kind"] not in ("lifting", "muay thai"):
        raise ValueError("kind")
    try:
        with open(CAL_URL) as f:
            calendar = urllib.parse.unquote(re.search(r"/ical/([^/]+)/", f.read()).group(1))
        with open(MOVE_URL) as f:
            url = f.read().strip()
        with open(MOVE_SECRET) as f:
            secret = f.read().strip()
    except (OSError, AttributeError):
        return {"ok": False, "error": "moving workouts isn't set up yet"}
    body = json.dumps({"secret": secret, "calendar": calendar, "kind": q["kind"], "from": q["from"], **change})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, body.encode(), {"Content-Type": "application/json"}), timeout=40) as r:
            out = json.loads(r.read())
    except OSError as e:
        return {"ok": False, "error": "couldn't confirm with Google (%s). Check your calendar before trying again" % type(e).__name__}
    except ValueError:
        return {"ok": False, "error": "Google sent back a page instead of an answer. Check the script's deployment"}
    if "skip" in change and "v" not in out:
        return {"ok": False, "error": "the Google script needs updating first"}
    if not out.get("ok"):
        return {"ok": False, "error": out.get("error", "unknown error")}
    _moved[(q["kind"], q["orig"])] = ({"from": q["orig"], "to": change.get("to"), "time": change.get("time"), "day": sun0(date.fromisoformat(q["orig"])),
                                       "title": "Billy " + q["kind"].title()}, time.time() + 600)
    print("skipped" if "skip" in change else "moved", q["kind"], q["from"], *([] if "skip" in change else ["to", q["to"], q["time"]]), flush=True)
    return {"ok": True, "schedule": schedule()}


def fetch_events():
    with open(CAL_URL) as f:
        url = f.read().strip()
    with urllib.request.urlopen(url, timeout=10) as r:
        return parse_ics(r.read().decode("utf-8"))


def wall_time(params, value):
    """An iCal date/datetime as this computer's clock would show it (midnight for a date)."""
    if params.get("VALUE") == "DATE" or len(value) == 8:
        return datetime.combine(local_date(params, value), datetime.min.time())
    return local_datetime(params, value).replace(tzinfo=None)


def repeats(rule, start, last):
    """Start times of a repeating event up to a date. None for rules other than plain daily or weekly ones."""
    r = dict(p.split("=", 1) for p in rule.split(";"))
    codes = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
    by = r["BYDAY"].split(",") if "BYDAY" in r else None
    if r["FREQ"] not in ("DAILY", "WEEKLY") or set(r) - {"FREQ", "INTERVAL", "COUNT", "UNTIL", "BYDAY", "WKST"} or set(by or []) - set(codes):
        return None
    weekly, step, count = r["FREQ"] == "WEEKLY", int(r.get("INTERVAL", 1)), int(r.get("COUNT", 0))
    until = wall_time({}, r["UNTIL"]) if "UNTIL" in r else datetime.max
    if len(r.get("UNTIL", "")) == 8:
        until += timedelta(days=1, seconds=-1)
    by = by or ([codes[start.weekday()]] if weekly else codes)
    week0 = start.date() - timedelta((start.weekday() - codes.index(r.get("WKST", "MO"))) % 7)
    out, t = [], start
    while t.date() <= last and t <= until and not (count and len(out) == count):
        n = (t.date() - week0).days // 7 if weekly else (t - start).days
        if codes[t.weekday()] in by and n % step == 0:
            out.append(t)
        t += timedelta(1)
    return out


def calendar_events(first, last):
    """Everything in the calendar from first up to (not including) last, for the week and day views.

    The app has no login, so only workouts keep their name and place; the rest are sent as "Busy".
    """
    if not os.path.exists(CAL_URL):
        return {"ok": False, "error": "not set up yet"}
    try:
        events = fetch_events()
    except Exception as e:
        return {"ok": False, "error": "couldn't reach calendar (%s)" % type(e).__name__}
    # Occurrences of repeating events that were deleted, or changed (those are events of their own).
    gone = set()
    for ev in events:
        uid = ev["UID"][0][1]
        if "RECURRENCE-ID" in ev:
            gone.add((uid, local_date(*ev["RECURRENCE-ID"][0])))
        for params, value in ev.get("EXDATE", []):
            gone.update((uid, local_date(params, v)) for v in value.split(","))
    out, skipped = [], 0
    for ev in events:
        if ev.get("STATUS", [({}, "")])[0][1].upper() == "CANCELLED":
            continue
        text = lambda key: re.sub(r"\\(.)", lambda m: " " if m.group(1) in "nN" else m.group(1), ev.get(key, [({}, "")])[0][1])
        title, start = text("SUMMARY"), wall_time(*ev["DTSTART"][0])
        all_day = ev["DTSTART"][0][0].get("VALUE") == "DATE"
        length = wall_time(*ev["DTEND"][0]) - start if "DTEND" in ev else timedelta(days=1 if all_day else 0)
        starts = [start]
        if "RRULE" in ev and "RECURRENCE-ID" not in ev:
            starts = repeats(ev["RRULE"][0][1], start, last + timedelta(21))  # past the end: a moved one may land in range
            if starts is None:
                skipped += 1
                continue
            starts = [t for t in starts if (ev["UID"][0][1], t.date()) not in gone]
        workout = WORKOUT_TITLE.match(title)
        for t in starts:
            if workout:  # a move just made in the app, which the feed may not show yet
                orig = local_date(*ev["RECURRENCE-ID"][0]) if "RECURRENCE-ID" in ev else t.date()
                m = _moved.get((kind(title), orig.isoformat()))
                if m and time.time() < m[1]:
                    if m[0]["to"] is None:
                        continue
                    t = datetime.fromisoformat(m[0]["to"] + "T" + m[0]["time"])
            end = t + length
            if t.date() < last and (end.date() > first or (end.date() == first and end.time() != datetime.min.time()) or t.date() >= first):
                out.append({"title": title if workout else "Busy", "start": t.isoformat()[:16], "end": end.isoformat()[:16], "allDay": all_day,
                            "where": text("LOCATION") if workout else "", "kind": kind(title) if workout else ""})
    return {"ok": True, "events": sorted(out, key=lambda e: e["start"]), "skipped": skipped}


def feed():
    """Workouts moved or deleted in the calendar, keyed by their original weekday, and usual start times."""
    if not os.path.exists(CAL_URL):
        return {"ok": False, "error": "not set up yet"}
    try:
        events = fetch_events()
    except Exception as e:
        return _cache["body"] or {"ok": False, "error": "couldn't reach calendar (%s)" % type(e).__name__}

    moves, retimes, cancels, times = [], [], [], {}
    for ev in events:
        title = ev.get("SUMMARY", [({}, "")])[0][1].replace("\\,", ",")
        if not WORKOUT_TITLE.match(title):
            continue
        if "RECURRENCE-ID" in ev:  # one occurrence of a repeating event that was changed
            orig = local_date(*ev["RECURRENCE-ID"][0])
            if ev.get("STATUS", [({}, "")])[0][1].upper() == "CANCELLED":
                cancels.append({"date": orig.isoformat(), "day": sun0(orig), "title": title})
            else:
                new = local_date(*ev["DTSTART"][0])
                (moves if new != orig else retimes).append({"from": orig.isoformat(), "to": new.isoformat(),
                    "time": local_time(*ev["DTSTART"][0]), "day": sun0(orig), "title": title})
        elif "RRULE" in ev:  # a repeating event: its usual start time, unless the series has ended
            until = re.search(r"UNTIL=(\d{8})", ev["RRULE"][0][1])
            if not until or until.group(1) >= date.today().strftime("%Y%m%d"):
                times["%s:%d" % (kind(title), sun0(local_date(*ev["DTSTART"][0])))] = local_time(*ev["DTSTART"][0])
        for params, value in ev.get("EXDATE", []):  # occurrences deleted from a repeating event
            for v in value.split(","):
                d = local_date(params, v)
                cancels.append({"date": d.isoformat(), "day": sun0(d), "title": title})

    _cache["body"] = {"ok": True, "moves": moves, "retimes": retimes, "cancels": cancels, "times": times}
    return _cache["body"]


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))  # no packets sent; just picks the LAN interface
        return s.getsockname()[0]
    except OSError:
        return "localhost"


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8642
    backup()
    print("Gains Brain running:")
    print("  this computer: http://localhost:%d" % port)
    print("  your phone:    http://%s:%d  (same Wi-Fi)" % (lan_ip(), port), flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
