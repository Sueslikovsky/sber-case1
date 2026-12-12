"""Verified all-day dates from a supplementary catalogue, with an injectable host feed."""
import json
import os
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlencode, quote

from icalendar import Calendar, Event
from hr_catalog import event_rows

DEFAULT = Path(__file__).with_name("sber_events.json")
LOCAL = timezone(timedelta(hours=5))


def today():
    return datetime.now(LOCAL).date()


def document_condition(row):
    """Validate a partner's check-in requirement. Never request or accept a file."""
    required = row.get("document_required", False)
    if type(required) is not bool:
        raise ValueError("Invalid document condition")
    if not required:
        return {"document_required": False}
    label = row.get("document_label", "Документ для входа")
    if not isinstance(label, str) or not re.fullmatch(r"[А-Яа-яЁёA-Za-z ()«»–—-]{2,90}", label.strip()):
        raise ValueError("Invalid document label")
    if re.search(r"скан|копи[яию]|пришли|загруз|введи|номер|сери[яию]|отправ|фото", label, re.I):
        raise ValueError("Expected a label, not a document collection request")
    return {"document_required": True, "document_label": label.strip()}


def schedule(on: date | None = None, *, db=None):
    on = on or today()
    feed = Path(os.environ.get("PULSE_EVENTS_PATH") or DEFAULT)
    candidates = []
    try:
        rows = json.loads(feed.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError):
        rows = []
    if not isinstance(rows, list):
        rows = []
    rows.extend(event_rows(db))
    counts = Counter(r["id"] for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str))
    for row in rows:
        try:
            if not all(isinstance(row[k], str) and row[k].strip() for k in ("id","url","title","start","end","description","source")):
                continue
            url = urlsplit(row["url"])
            start, end = date.fromisoformat(row["start"]), date.fromisoformat(row["end"])
            if counts[row["id"]] != 1 or url.scheme != "https" or not url.hostname or url.username or start < on or start >= end:
                continue
            condition = document_condition(row)
            # Do not forward arbitrary partner file fields into the student map.
            item = {key: row[key] for key in ("id", "title", "url", "start", "end", "description", "source", "roles", "skills") if key in row}
            if isinstance(row.get("city"), str) and re.fullmatch(r"[а-яёa-z][а-яёa-z .'-]{1,63}",row["city"].strip(),re.I):
                item["city"]=row["city"].strip()
            candidates.append({**item, **condition})
        except (ValueError, TypeError, KeyError):
            continue
    return sorted(candidates, key=lambda x:x["start"])


def match(row, track):
    if not track:
        return 2
    roles=row.get("roles",[])
    if isinstance(roles,list) and track["id"] in map(str,roles):
        return 0
    tags=row.get("skills",[])
    skills={s["name"].casefold() for s in track["skills"]}
    if isinstance(tags,list) and any(str(tag).casefold() in skills for tag in tags):
        return 1
    return 2


def nearest(on: date | None = None, track=None):
    return min(schedule(on),key=lambda row:match(row,track), default=None)


def event_notes(row, track, full_url, done=()):
    remaining = [s for s in track["steps"] if s["id"] not in done]
    label = "Первые шаги · " if track["steps"] else "Материалов пока нет · "
    if done and remaining:
        label = f"Осталось {len(remaining)} из {len(track['steps'])} · "
    if done and not remaining:
        label = "Все шаги выполнены · "
    # Keep one physical line per field in the description, even with multi-line feeds.
    lines = [" ".join(row["description"].split()), row["url"], "", label + track["title"]]
    for i, step in enumerate(track["steps"][:3],1):
        state = "[x]" if step["id"] in done else "[ ]"
        lines.extend([f"{i}. {state} " + " ".join(step["title"].split()), full_url(step["url"])])
    return "\n".join(lines)


def calendar_links(row, track, full_url, done=()):
    """Local construction only. A provider receives data when the student opens its link."""
    notes = event_notes(row, track, full_url, done)
    start, end = row["start"], row["end"]
    # As in RFC 5545 the end of the range is the first day AFTER the event.
    dates = (start + "/" + end).replace("-", "")
    def links(body):
        google = urlencode({"action":"TEMPLATE", "text":row["title"], "dates":dates,
                            "details":body, "trp":"false"}, quote_via=quote)
        outlook = urlencode({"path":"/calendar/action/compose", "rru":"addevent",
                             "subject":row["title"], "allday":"true", "startdt":start,
                             "enddt":end, "body":body}, quote_via=quote)
        return {
            "google":"https://calendar.google.com/calendar/render?" + google,
            "outlook":"https://outlook.live.com/calendar/0/deeplink/compose?" + outlook,
            "office":"https://outlook.office.com/calendar/0/deeplink/compose?" + outlook,
        }
    # Avoid an unusable or truncated draft on redirects through a provider's sign-in page.
    urls = links(notes)
    if max(map(len, urls.values())) > 2000:
        compact = notes.partition("\n")[2].split("\n")
        # Keep every link and completion mark. Shorten only the titles of very long lessons.
        for width in (None, 55, 32, 16):
            body = list(compact)
            for i in range(3, len(body), 2):
                if width and len(body[i]) > width:
                    body[i] = body[i][:width].rstrip() + "…"
            urls = links("\n".join(body))
            if max(map(len, urls.values())) <= 2000:
                break
    return {key:value for key,value in urls.items() if len(value) <= 2000}


def make_calendar(row, track, full_url, done=()):
    cal = Calendar()
    cal.add("prodid", "-//Pulse Student//Career Assistant//RU")
    cal.add("version", "2.0")
    cal.add("calscale", "GREGORIAN")
    ev = Event()
    ev.add("uid", f"{row['id']}-{track['id']}@pulse.student")
    ev.add("dtstamp", datetime.now(timezone.utc))
    ev.add("summary", row["title"])
    ev.add("dtstart", date.fromisoformat(row["start"]))
    ev.add("dtend", date.fromisoformat(row["end"]))
    ev.add("url", row["url"])
    ev.add("transp", "TRANSPARENT")
    ev.add("status", "CONFIRMED")
    ev.add("X-MICROSOFT-CDO-ALLDAYEVENT", "TRUE")
    ev.add("X-MICROSOFT-CDO-BUSYSTATUS", "FREE")
    pending=[s for s in track["steps"] if s["id"] not in done]
    ev.add("description", event_notes(row, track, full_url, done))
    for step in pending[:3]:
        ev.add("X-PULSE-NEXT",full_url(step["url"]))
    cal.add_component(ev)
    return cal.to_ical()
