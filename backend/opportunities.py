"""Read the partner's opt-in catalog. No network I/O or invented openings."""
import json
import os
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import events
from hr_catalog import rows as publications, search_materials

KINDS = {"course", "internship", "vacancy"}


def _tags(value):
    if not isinstance(value, list) or len(value) > 200:
        raise ValueError
    if any(type(s) not in (str, int) or not str(s).strip() or len(str(s)) > 200 for s in value):
        raise ValueError
    return [str(s).strip() for s in value]


def _clean(row):
    if not isinstance(row, dict):
        raise ValueError
    item = {}
    for key, limit in {"id": 128, "kind": 20, "title": 240, "url": 2048,
                       "description": 1500, "deadline": 10}.items():
        value = row.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError
        item[key] = value.strip()
    if not re.fullmatch(r"[\w.-]+", item["id"]) or item["kind"] not in KINDS:
        raise ValueError
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", item["deadline"]) or date.fromisoformat(item["deadline"]) < events.today():
        raise ValueError
    link = urlsplit(item["url"])
    if (link.scheme != "https" or not link.hostname or link.username is not None
            or "\\" in item["url"] or re.search(r"[\s\x00-\x1f]", item["url"])
            or link.port == 0):
        raise ValueError
    item["roles"] = _tags(row.get("roles", []))
    item["skills"] = _tags(row.get("skills", []))
    if isinstance(row.get("city"), str) and re.fullmatch(r"[а-яёa-z][а-яёa-z .'-]{1,63}",row["city"].strip(),re.I):
        item["city"] = row["city"].strip()
    return item


def _feed():
    filename = os.getenv("PULSE_OPPORTUNITIES_PATH")
    if not filename:
        return []
    try:
        feed = Path(filename)
        if feed.stat().st_size > 4_000_000:
            return []
        rows = json.loads(feed.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return []
    if not isinstance(rows, list):
        return []
    return rows


def list_open(track=None, *, db=None) -> list[dict]:
    """Specific role, then shared skill, then unrestricted cards, nearest deadlines first."""
    rows = _feed() + [r for r in publications(db) if r["kind"] in KINDS]
    roles = {str(track.get("id", "")), str(track.get("title", "")).casefold()} if track else set()
    skills = {str(s.get("name", "") if isinstance(s, dict) else s).strip().casefold()
              for s in track.get("skills", [])} if track else set()
    offers = {}
    repeated = set()
    for row in rows:
        try:
            item = _clean(row)
        except (ValueError, TypeError):
            continue
        if item["id"] in offers:
            repeated.add(item["id"])
        offers[item["id"]] = item

    result = []
    for item in offers.values():
        if item["id"] in repeated:
            continue
        if not track:
            rank = 0
        elif roles.intersection(v.casefold() for v in item["roles"]):
            rank = 0
        elif skills.intersection(v.casefold() for v in item["skills"]):
            rank = 1
        elif not item["roles"] and not item["skills"]:
            rank = 2
        else:
            continue
        result.append((rank, item["deadline"], item["id"], item))
    return [item for _, _, _, item in sorted(result)]
