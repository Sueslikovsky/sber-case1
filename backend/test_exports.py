"""Offline contract checks against FastAPI, PDF annotations and a parsed RFC 5545 file."""

import asyncio
from copy import deepcopy
from datetime import date, timedelta
from html import unescape
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from icalendar import Calendar
from pypdf import PdfReader

import events
import handout
import main

ORIGIN = "http://testserver"
PLAN = "/api/v1/plan"
PDF = "/api/v1/exports/map.pdf"
ICS = "/api/v1/exports/next.ics"
NEAREST = "/api/v1/events/nearest"
PRIVATE = ("Тестович", "student-private@example.org", "9990011223", "Абракодаброво")
PROFILE = {
    "education": {"area": "Бизнес-информатика, Абракодаброво", "year": "3"},
    "tests": {"logic": 8, "numeric": 9},
    "answers": [
        {"id": "goal", "text": "Подходит ли мне дизайн интерфейсов?"},
        {"id": "interest", "text": "Изучить цифры"},
        {"id": "experience", "text": "Графики на Python. Тестович student-private@example.org 9990011223"},
        {"id": "behavior", "text": "С помощью графика"},
        {"id": "values", "text": "Учиться у наставника"},
    ],
}


def call(path, body=None, **kwargs):
    async def run():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url=ORIGIN) as client:
            if body is not None:
                return await client.post(path, json=body, **kwargs)
            return await client.get(path, **kwargs)
    return asyncio.run(run())


def assert_anonymous(text):
    for token in PRIVATE:
        assert token not in text


@pytest.fixture(autouse=True)
def frozen_offline(monkeypatch):
    monkeypatch.delenv("PULSE_PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("PULSE_EVENTS_PATH", raising=False)
    monkeypatch.setattr(main.provider, "credentials", "")
    monkeypatch.setattr(main.app.state.coach, "local", "")
    monkeypatch.setattr(events, "today", lambda: date(2026, 12, 12))
    monkeypatch.setattr(handout, "today", lambda: events.today(), raising=False)


@pytest.fixture
def plan():
    response = call(PLAN, PROFILE)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert_anonymous(response.text)
    result = response.json()
    assert len(result["signature"]) == 64
    assert len(result["tracks"]) == 2
    assert [len(t["steps"]) for t in result["tracks"]] == [3, 3]
    assert result["event"] == call(NEAREST).json()["event"]
    assert result["event"]["start"] == "2026-12-15"
    return result


def export(plan, index=1):
    track = plan["tracks"][index]
    return {"plan": plan, "track_id": track["id"], "done": [track["steps"][1]["id"]]}


@pytest.mark.parametrize("endpoint", [PDF, ICS, "/api/v1/exports/calendar-links"])
def test_export_rejects_unsanctioned_changes(plan, endpoint):
    altered = deepcopy(plan)
    altered["tracks"][0]["steps"][1]["url"] = "/api/v1/catalog/unrelated"
    assert call(endpoint, export(altered)).status_code == 409
    altered = deepcopy(plan)
    altered["event"]["title"] = "Другое мероприятие"
    assert call(endpoint, export(altered)).status_code == 409
    unsigned = deepcopy(plan)
    del unsigned["signature"]
    assert call(endpoint, export(unsigned)).status_code == 409
    assert call(endpoint, {**export(plan), "done": ["unrelated"]}).status_code == 422
    assert call(endpoint, {**export(plan), "track_id": "unrelated"}).status_code == 422


def compact(s):
    return " ".join(s.split())


def test_pdf_all_six_links_and_embedded_annotations(plan):
    response = call(PDF, export(plan))
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["cache-control"] == "no-store"
    reader = PdfReader(BytesIO(response.content))
    text = [compact(p.extract_text()) for p in reader.pages]
    assert_anonymous(" ".join(text) + str(reader.metadata))
    assert len(text) == 5  # two hypotheses, then six distinct annotations, two per page
    assert "Выполнено" in text[0] and "Выполнено" not in text[1]
    page_numbers = {p.indirect_reference.idnum: i for i, p in enumerate(reader.pages)}
    expected_uris = set()
    for i, track in enumerate(reversed(plan["tracks"])):
        assert track["title"] in text[i]
        assert "12.12.2026" in text[i]
        links, destinations = set(), []
        for ref in reader.pages[i]["/Annots"]:
            link = ref.get_object()
            assert link["/Subtype"] == "/Link"
            if "/Dest" in link:
                dest = link["/Dest"]
                assert dest[1] == "/FitH"
                destinations.append((page_numbers[dest[0].idnum], float(dest[2])))
            else:
                links.add(link["/A"]["/URI"])
        assert len(set(destinations)) == 3
        assert links == {plan["event"]["url"]} | {ORIGIN + s["url"] for s in track["steps"]}
        for step, (target, _) in zip(track["steps"], destinations):
            expected_uris.add(ORIGIN + step["url"])
            item = call(step["url"]).json()
            assert item["id"] == step["id"]
            assert target >= 2
            assert compact(step["title"]) in text[target]
            assert compact(item["source"]) in text[target]
            assert compact(item["description"]) in text[target]
            html = call(step["url"], headers={"accept": "text/html"})
            assert html.status_code == 200 and html.headers["content-type"].startswith("text/html")
            assert item["description"] in unescape(html.text)
    annotation_links = {
        ref.get_object()["/A"]["/URI"]
        for page in list(reader.pages)[2:] for ref in page["/Annots"]
    }
    assert len(expected_uris) == 6 and annotation_links == expected_uris
    assert call("/api/v1/catalog/dev-0").status_code == 404


@pytest.mark.parametrize("selected", [0, 1])
def test_calendar_matches_event_and_checklist(plan, selected):
    response = call(ICS, export(plan, selected))
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/calendar")
    assert response.headers["cache-control"] == "no-store"
    assert_anonymous(response.text)
    cal = Calendar.from_ical(response.content)
    assert str(cal["VERSION"]) == "2.0"
    (entry,) = cal.walk("VEVENT")
    track = plan["tracks"][selected]
    event = track["event"]
    assert str(entry["UID"]) == f"{event['id']}-{track['id']}@pulse.student"
    assert str(entry["SUMMARY"]) == event["title"]
    assert str(entry["URL"]) == event["url"]
    assert entry.decoded("DTSTAMP").utcoffset() == timedelta(0)
    assert entry.decoded("DTSTART") == date.fromisoformat(event["start"])
    assert entry.decoded("DTEND") == date.fromisoformat(event["end"])
    assert str(entry["TRANSP"]) == "TRANSPARENT"
    description = str(entry["DESCRIPTION"])
    assert_anonymous(description)
    assert event["description"] in description and event["url"] in description
    assert track["title"] in description
    checklist = []
    for i, step in enumerate(track["steps"], 1):
        flag = "x" if step["id"] in export(plan, selected)["done"] else " "
        checklist.extend([f"{i}. [{flag}] {step['title']}", ORIGIN + step["url"]])
    assert description.splitlines()[-6:] == checklist
    assert str(entry["X-MICROSOFT-CDO-ALLDAYEVENT"])=="TRUE"
    assert str(entry["X-MICROSOFT-CDO-BUSYSTATUS"])=="FREE"
    assert b"\n" not in response.content.replace(b"\r\n",b"")
    assert all(len(line)<=75 for line in response.content.split(b"\r\n"))


@pytest.mark.parametrize("selected", [0,1])
def test_calendar_drafts_match_signed_file(plan, selected):
    payload = export(plan, selected)
    links=call("/api/v1/exports/calendar-links",payload)
    assert links.status_code==200 and links.headers["cache-control"]=="no-store"
    entry=Calendar.from_ical(call(ICS,payload).content).walk("VEVENT")[0]
    urls=links.json()
    assert set(urls)=={"google","outlook","office"}
    for key,host in [("google","calendar.google.com"),("outlook","outlook.live.com"),("office","outlook.office.com")]:
        target=urlsplit(urls[key])
        assert target.scheme=="https" and target.netloc==host
        query=parse_qs(target.query)
        assert_anonymous(str(query))
        assert plan["signature"] not in str(query)
        assert query.get("text",query.get("subject"))==[str(entry["SUMMARY"])]
        body=query.get("details",query.get("body"))[0]
        assert len(urls[key])<=2000
        assert body==str(entry["DESCRIPTION"]) or body.startswith(str(entry["URL"])+"\n")
        assert body.splitlines()[-7]==str(entry["DESCRIPTION"]).splitlines()[-7]
        for i,s in enumerate(plan["tracks"][selected]["steps"], 1):
            assert ORIGIN + s["url"] in body
            assert f"{i}. [{'x' if i==2 else ' '}] "+s['title'][:12] in body
        if key=="google":
            assert query["dates"]==["20261215/20261226"]
        else:
            assert query["allday"]==["true"]
            assert query["startdt"]==["2026-12-15"] and query["enddt"]==["2026-12-26"]


def test_one_day_calendar_reserved_characters_and_long_text(plan):
    row={**plan["event"], "start":"2026-12-31","end":"2027-01-01","title":"C++ & Python? #1 / 100%",
         "description":"а\nб"}
    track=plan["tracks"][0]
    def urls():
        return events.calendar_links(row,track,lambda path:ORIGIN+path)
    for key, target in urls().items():
        query=parse_qs(urlsplit(target).query)
        assert query.get("text",query.get("subject"))==[row["title"]]
        assert query.get("body",query.get("details"))[0].startswith("а б\n")
        if key=="google":
            assert query["dates"]==["20261231/20270101"]
        else:
            assert query["enddt"]==["2027-01-01"]
    row["description"]="Длинное описание"*500
    assert len(urls())==3
    for target in urls().values():
        assert len(target)<=2000
        assert all(s["id"] in target for s in track["steps"])
    row["title"]="А"*1200
    assert urls()=={}


def test_stale_and_exhausted_schedule(plan, monkeypatch):
    monkeypatch.setattr(events, "today", lambda: date(2026, 12, 26))
    event = call(NEAREST).json()["event"]
    assert date.fromisoformat(event["start"]) >= events.today()
    assert event["id"] != plan["event"]["id"]
    assert call(ICS, export(plan)).status_code == 409
    assert call("/api/v1/exports/calendar-links",export(plan)).status_code==409
    monkeypatch.setattr(events, "today", lambda: date(2099, 1, 1))
    assert call(NEAREST).json()["event"] is None
    fresh = call(PLAN, PROFILE).json()
    assert fresh["event"] is None
    assert call(ICS, export(fresh)).status_code == 409
    assert call(PDF, export(fresh)).status_code == 200
