"""Run in the app container via docker compose exec -T app python - < qa/docker-smoke.py."""
from http.client import HTTPConnection
import io
import json
import re
import sys
import zipfile
from urllib.parse import urlsplit, parse_qs
from xml.etree import ElementTree

API = "/api/v1"
CABINET = API + "/cabinet"


def require(condition, label):
    if not condition:
        raise RuntimeError(label)


def http(path, data=None, *, key=None, method=None, status=200, mime="application/json"):
    """Request only this container's loopback interface. Never follow redirects or use a proxy."""
    client = HTTPConnection("127.0.0.1", 8783, timeout=30)
    headers = {"Accept": mime}
    payload = None
    if data is not None:
        headers["Content-Type"] = "application/json"
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
    if key:
        headers["Authorization"] = "Bearer " + key
    operation = method or ("POST" if data is not None else "GET")
    try:
        client.request(operation, path, body=payload, headers=headers)
        response = client.getresponse()
        require(response.status == status, f"{operation} {path} returned HTTP {response.status}")
        require(response.headers.get_content_type() == mime, f"Unexpected content type at {path}")
        content = response.read()
        return json.loads(content) if mime == "application/json" else content
    finally:
        client.close()


def exports(journey, event):
    track_id = journey["selected"]
    body = {"plan": journey["plan"], "track_id": track_id, "done": journey["done"][track_id]}
    for name in ("map.pdf", "resume.pdf"):
        options = {"played": journey["played"][track_id]} if name == "resume.pdf" else {}
        pdf = http(API + "/exports/" + name, {**body, **options}, mime="application/pdf")
        require(pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF"), "Invalid " + name)
    slides = http(API + "/exports/map.pptx", body,
                  mime="application/vnd.openxmlformats-officedocument.presentationml.presentation")
    with zipfile.ZipFile(io.BytesIO(slides)) as doc:
        require(doc.testzip() is None, "PPTX checksum error")
        root = ElementTree.fromstring(doc.read("ppt/presentation.xml"))
        require(root.find(".//{*}sldId") is not None, "Empty slide list")
        ElementTree.fromstring(doc.read("ppt/slides/slide1.xml"))
    print("PASS map PDF, resume PDF and map PPTX")
    if event:
        data = http(API + "/exports/next.ics", body, mime="text/calendar")
        calendar = re.sub(rb"\r?\n[ \t]", b"", data).decode("utf-8")
        require("BEGIN:VEVENT" in calendar and "END:VEVENT" in calendar
                and calendar.strip().endswith("END:VCALENDAR")
                and event["start"].replace("-", "") in calendar, "Invalid ICS event")
        links = http(API + "/exports/calendar-links", body)
        hosts = {"google": "calendar.google.com", "outlook": "outlook.live.com", "office": "outlook.office.com"}
        for key, link in links.items():
            target = urlsplit(link)
            require(target.scheme == "https" and target.netloc == hosts.get(key), "Wrong calendar target")
            fields = parse_qs(target.query)
            description = fields["details" if key == "google" else "body"][0]
            require(event["url"] in description and "[x]" in description, "Missing event or checklist")
            require(body["plan"]["signature"] not in description, "Signed plan in draft")
        print("PASS calendar ICS and", len(links), "browser drafts")


def check_event(key, event):
    def action(name, **extra):
        return http(CABINET + "/events", {"id": event["id"], "action": name, **extra}, key=key)

    def verify(state, status):
        records = [e for e in state["events"] if e["id"] == event["id"]]
        require(len(records) == 1 and records[0]["status"] == status, "Unexpected event status")

    extra = {"document_confirmed": True} if event.get("document_required") else {}
    verify(action("join", **extra)["state"], "joined")
    ticket = action("ticket")["ticket"]
    matrix = ticket["matrix"]
    require(re.fullmatch(r"[a-f0-9]{32}", ticket["code"])
            and len(matrix) >= 21 and matrix[0].startswith("1111111")
            and all(len(row) == len(matrix) and set(row) <= {"0", "1"} for row in matrix),
            "Invalid QR pass")
    verify(action("cancel")["state"], "cancelled")
    verify(http(CABINET + "/me", key=key), "cancelled")
    print("PASS local event registration, QR matrix and cancellation")


def main():
    health = http("/api/health")
    require(health.get("status") == "ok", "Application not ready")
    require(health.get("database") == "postgres", "Smoke test requires PostgreSQL mode")
    require(b'id="root"' in http("/", mime="text/html"), "Missing built frontend")
    print("PASS app, frontend and PostgreSQL configuration")
    if health.get("gigachat") != "disabled" or health.get("mode") != "local":
        print("SKIP synthetic requests: model configured or offline mode not confirmed")
        return

    student = {"answers": [{"id": "interest", "text": "Анализировать данные в таблицах и строить графики"},
                           {"id": "experience", "text": "Учебный проект по SQL"}], "finish": True}
    plan = http(API + "/plan", student)
    require(plan.get("signature") and 2 <= len(plan["tracks"]) <= 3, "Missing signed plan or career tracks")
    track = plan["tracks"][0]
    require(track["steps"] and track["scene"], "No steps or interactive role available")
    axes = plan["portrait"]["axes"]
    require([a["id"] for a in axes] == ["logic", "communication", "code", "product", "system"]
            and all(a["source"] and a["evidence"] and 0 <= a["value"] <= 100 for a in axes),
            "Expected five sourced profile axes")
    for candidate in plan["tracks"]:
        require(len(candidate["scene"]) == 3, "Missing part of the role simulation")
        for task in candidate["scene"]:
            choices = task["choices"]
            require(len(choices) == 3 and sum(option["correct"] for option in choices) == 1
                    and all(option["feedback"] for option in choices), "Invalid simulation feedback")
    selection = track["id"]
    body = {"plan": plan, "track_id": selection, "done": []}
    adjusted = http(API + "/plan/adjust", {**body, "played": [2]})["proposal"]["plan"]
    http(API + "/plan/adjust", {**body, "plan": adjusted, "played": [0]}, status=409)
    edit = http(API + "/plan/adjust", {**body, "correction": "Хочу рисовать интерфейсы"})
    require(edit["reason"] and edit["proposal"]["plan"]["tracks"][0]["id"] == "16",
            "A specific correction should re-rank the plan")
    counter = http(API + "/ai/audit")
    require(counter["total"] == sum(row["count"] for row in counter["rows"])
            and all(set(row) == {"provider", "task", "status", "fields", "count"} for row in counter["rows"]),
            "Unexpected model-use telemetry")
    print("PASS activity profile, locked simulation, revised track and aggregate model audit")
    journey = {"plan": plan, "selected": selection, "done": {selection: [track["steps"][0]["id"]]},
               "played": {selection: [0]}}
    event = track.get("event", plan.get("event"))
    print("PASS signed plan")
    exports(journey, event)

    key = http(CABINET + "/create", {"consent": True})["token"]
    try:
        state = http(CABINET + "/versions", {"version": 0, "journey": journey}, key=key)
        require(state.get("version") == 1, "Version was not saved")
        require(http(CABINET + "/versions/1", key=key) == journey, "Restored journey mismatch")
        print("PASS PostgreSQL save and restore")
        if event:
            check_event(key, event)
        else:
            print("SKIP ICS, event registration, QR and cancellation: no upcoming event")
    finally:
        deleted = http(CABINET + "/me", method="DELETE", key=key)
        require(deleted.get("removed") is True, "Synthetic account cleanup failed")
        http(CABINET + "/me", key=key, status=401)
        print("PASS synthetic account deleted")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Never output the HTTP response, signed plan, QR pass or session key.
        label = str(exc) if type(exc) is RuntimeError else type(exc).__name__
        print("FAIL " + label, file=sys.stderr)
        raise SystemExit(1) from None
