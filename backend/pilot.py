"""Anonymous group statistics from consenting adult accounts. No background polling counts."""
import json
import secrets
from fastapi import HTTPException
from cabinet_store import chosen, latest, tenant
import events

GROUPS = ("A", "B", "C")


def eligible(a):
    j = latest(a)
    if a.get("minor") or not j or not chosen(j):
        return False
    portrait = j["plan"].get("portrait", {})
    return not (portrait.get("minor") or portrait.get("grade") or chosen(j).get("school_area"))


def enroll(a, agree):
    if not agree:
        a.pop("pilot", None)
    elif not eligible(a):
        raise HTTPException(409, "Нужна сохранённая карта студента с выбранным направлением.")
    elif "pilot" not in a:
        today = events.today().toordinal()
        a["pilot"] = dict(group=secrets.choice(GROUPS), start=today, last=today,
                          returned=False, acted=False, shown=0)


def progress(a, old, new):
    if "pilot" not in a:
        return
    if not eligible(a):
        a.pop("pilot", None)
        return
    role = new["selected"]
    completed = set(new.get("done", {}).get(role, [])) - set(old.get("done", {}).get(role, []))
    scene = len(new.get("played", {}).get(role, [])) > len(old.get("played", {}).get(role, []))
    if completed or scene:
        visit(a, action=True)
    elif role != old.get("selected"):
        a["pilot"]["last"] = events.today().toordinal()


def visit(a, action=False):
    data = a.get("pilot")
    if not data or not eligible(a):
        return None
    day = events.today().toordinal()
    # Day 1 is the day of consent. Only explicit opens and meaningful actions count.
    if 21 <= day - data["start"] <= 29:
        data["returned"] = True
        data["acted"] |= action
    if action:
        data["last"] = day
        return None
    if (day - data["start"] >= 30 or data["group"] == "A" or
            day - max(data["last"],data["shown"]) < 7 or not a["notify"]):
        return None
    j = latest(a)
    t = chosen(j)
    step = next((s for s in t["steps"] if s["id"] not in j["done"].get(t["id"],[])),None)
    if not step or t.get("paused"):
        return None
    data["shown"] = day
    return {"title":step["title"], "url":step["url"], "adaptive":data["group"]=="C",
            "version":a["versions"][0]["version"]}


def report(db):
    result = {key:dict(group=key,total=0,mature=0,returned=0,acted=0) for key in GROUPS}
    field = "state::jsonb->'pilot'" if db.postgres else "json_extract(state,'$.pilot')"
    rows = db.execute("SELECT "+field+" FROM pulse_accounts WHERE tenant=? AND state LIKE ?",(tenant(),'%"pilot":%'))
    day = events.today().toordinal()
    for (raw,) in rows:
        record = json.loads(raw) if isinstance(raw,str) else raw
        if not record:
            continue
        row = result[record["group"]]
        row["total"] += 1
        if day - record["start"] >= 30:
            row["mature"] += 1
            row["returned"] += int(record["returned"])
            row["acted"] += int(record["acted"])
    return list(result.values())
