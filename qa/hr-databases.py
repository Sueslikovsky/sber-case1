"""Run the same HR scenario on SQLite and a disposable copy of PostgreSQL.

From the project directory, after the Compose build, run python qa/hr-databases.py.
The host needs Docker and stdlib Python only. No published ports, Compose secrets,
bind mounts, production DB, package downloads or outbound network are used.
"""
import asyncio
from datetime import timedelta
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import time


def docker(*args, **kwargs):
    return subprocess.run(["docker", *args], check=True, **kwargs)


def launch():
    root = Path(__file__).resolve().parents[1]
    result = docker("compose", "images", "app", "--format", "json", capture_output=True, cwd=root)
    images = json.loads(result.stdout)
    if len(images) != 1 or images[0]["Repository"] != "pulse-gallery-app":
        raise RuntimeError("Start the pulse-gallery Compose app before running this check.")
    image = images[0]["ID"]
    if not re.fullmatch("sha256:[a-f0-9]{64}", image):
        raise RuntimeError("Expected the immutable id of the running image")
    # Use a private throwaway password propagated via the host process environment.
    env = dict(os.environ, POSTGRES_PASSWORD=secrets.token_urlsafe(28))
    pg = docker("run", "--pull=never", "--rm", "-d", "--network", "none",
                "--tmpfs", "/var/lib/postgresql/data:rw,nosuid,nodev,size=256m",
                "-e", "POSTGRES_USER=qa", "-e", "POSTGRES_DB=hr_qa",
                "-e", "POSTGRES_PASSWORD", "postgres:16-alpine",
                env=env, capture_output=True).stdout.decode().strip()
    if not re.fullmatch("[a-f0-9]{64}", pg):
        raise RuntimeError("Temporary PostgreSQL did not return a container ID.")
    try:
        # The second container sees only the private loopback of this exact database.
        print("Read-only app image", image[:19], "with disposable offline PostgreSQL", flush=True)
        docker("run", "--pull=never", "--rm", "-i", "--network", "container:" + pg,
               "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
               "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=64m", "--entrypoint", "python",
               "-e", "POSTGRES_PASSWORD", "-e", "PULSE_QA_PRIVATE=1", image, "-B", "-",
               env=env, input=Path(__file__).read_bytes(), timeout=120)
    finally:
        # Only the id returned by the dedicated docker run above. --rm deletes its tmpfs.
        docker("stop", "--time", "3", pg, stdout=subprocess.DEVNULL, timeout=15)


async def exercise(database):
    import httpx
    import events
    from main import app
    hr = secrets.token_urlsafe(36)
    tenant = "qa-" + secrets.token_hex(8)
    os.environ.update(PULSE_HR_TOKEN=hr, PULSE_CABINET_PARTNER=tenant)
    base = "/api/v1/cabinet"
    sequence = []
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(base_url="http://testserver", transport=transport) as client:
        async def call(path, body=None, key=hr, expect=200, method=None):
            path = path if path.startswith("/api/") else base + path
            token = {"Authorization": "Bearer " + key} if key else {}
            resp = await client.request(method or ("POST" if body is not None else "GET"),
                                        path, headers=token, json=body)
            if expect is None:
                return resp
            if resp.status_code != expect:
                raise AssertionError(f"{database} {path} expected {expect}, got {resp.status_code}: {resp.text[:180]}")
            sequence.append([path, expect])
            return resp.json()

        health = await call("/api/health")
        assert health["database"] == database and health["mode"] == "local"
        assert not (await call("/hr/catalog"))["items"]
        deadline = str(events.today() + timedelta(days=30))
        draft = dict(kind="vacancy", title="Аналитик данных", description="Работа с SQL и Excel",
                     roles=["3"], url="https://example.org/study", deadline=deadline)
        # Simultaneous first connections, including first-time table creation.
        v, account = await asyncio.gather(call("/hr/catalog", draft, expect=None),
                      call("/create", {"consent":True,"minor":True,"guardian":True}, None, expect=None))
        assert v.status_code==account.status_code==200
        v, key = v.json(), account.json()["token"]
        assert v["version"] == 1 and set(v["skills"]) >= {"SQL", "Excel"}
        await call("/hr/catalog", key=key, expect=403)
        await call("/create", {"consent":True,"minor":True}, None, 403)
        await call("/hr/catalog", dict(draft, url="javascript:void(0)"), expect=422)
        material = {k:x for k,x in draft.items() if k != "deadline"}
        video = await call("/hr/catalog", dict(material, kind="video", title="Видео про SQL"))
        day = str(events.today())
        event = await call("/hr/catalog", dict(material, kind="event", start=day, end=day))
        assert len((await call("/hr/catalog"))["items"]) == 3
        # The planner, the chat and the student account use the same live catalog.
        plan = await call("/api/v1/plan", {"minor":True, "finish":True,
                          "answers":[{"id":"interest","text":"Анализ данных и SQL"}]},None)
        t = plan["tracks"][0]
        assert t["id"]=="3" and plan["portrait"]["minor"]
        selected = dict(plan=plan, selected=t["id"], done={}, played={})
        snapshot = dict(plan=plan,track_id=t["id"],done=[])
        await call("/versions",dict(version=0,journey=selected), key)
        await call("/preferences",dict(pilot_consent=True),key,409)
        await call("/preferences",dict(share=True,work_format="Гибрид"), key)
        offer_id = v["id"]

        async def verify(active):
            feed = await call("/api/v1/plan/feed", snapshot, None)
            chat = await call("/api/v1/plan/ask",dict(snapshot,message="Найди видео по SQL"),None)
            me = await call("/me", key=key)
            for record, items in [(v,me["offers"]), (v,feed["opportunities"]),
                                  (video,feed["materials"]), (video,chat["items"]),
                                  (event,events.schedule())]:
                found = [i for i in items if i["id"]==record["id"]]
                assert len(found)==int(active), (database,record["kind"],active)
                if found:
                    assert "_index" not in found[0]
                    if record is event:
                        assert found[0]["end"] == str(events.today()+timedelta(days=1))
            candidates = await call("/hr/search", {"offer":offer_id},expect=200 if active else 409)
            if active:
                profile = candidates["candidates"][0]
                assert profile["work_format"]=="Гибрид" and "minor" not in profile
                assert not profile["skills"] and "SQL" in profile["studying"]
                return profile["id"]
            await call("/applications", {"action":"apply","id":offer_id},key,409)

        candidate = await verify(True)
        invite = (await call("/hr/invite", {"candidate":candidate,"offer":offer_id,
                                        "topic":"Собеседование"}))["invites"][0]
        # Consecutive deactivation/reactivation must preserve ids and access conditions.
        for n, active in enumerate([False, True, False, True],2):
            for row in (v,video,event):
                flip = dict(id=row["id"],version=row["version"],active=active)
                updated = await call("/hr/catalog/visibility",flip)
                assert updated == dict(row, active=active,version=n)
                await call("/hr/catalog/visibility",flip,expect=409)
                row.update(updated)
            if not active:
                await call("/reply",{"id":invite["id"],"answer":"accepted"},key,409)
            await verify(active)
        applied = await call("/applications", {"id":offer_id,"action":"apply"},key)
        sub = applied["applications"][0]["submission"]
        await call("/reply",{"id":invite["id"],"answer":"accepted"},key)
        contact = {"id":invite["id"],"consent":True}
        await call("/contact", contact,key,403)
        await call("/contact",dict(contact,sber_demo=True),key)
        assert "@example.invalid" in str(await call("/hr"))
        decision = dict(candidate=candidate,id=offer_id,submission=sub,answer="accepted")
        os.environ["PULSE_CABINET_PARTNER"] = "other-"+tenant
        assert not (await call("/hr/catalog"))["items"] and not (await call("/hr"))["candidates"]
        await call("/me",key=key,expect=401)
        await call("/hr/decision",decision,expect=409)
        os.environ["PULSE_CABINET_PARTNER"] = tenant
        await call("/hr/decision",decision)
        assert (await call("/me", key=key))["applications"][0]["status"] == "accepted"
        # Concurrent edits from the same initial version cannot overwrite each other.
        async def edit(name):
            body = dict(draft,id=offer_id,version=v["version"],title=name)
            return await call("/hr/catalog",body,expect=None)
        edited = await asyncio.gather(edit("Аналитик 1"),edit("Аналитик 2"))
        assert sorted(x.status_code for x in edited)==[200,409]
        winner = next(x.json() for x in edited if x.status_code==200)
        assert winner["version"]==6 and winner in (await call("/hr/catalog"))["items"]
        # A subsequent school version keeps a verified program ID with this track only.
        school=await call("/api/v1/plan",{"minor":True,"finish":True,"education":{"year":"10 класс"},
                          "answers":[{"id":"interest","text":"Мне интересно программировать на Python"}]},None)
        track=school["tracks"][0]["id"]
        choices=await call("/api/v1/plan/admission",dict(plan=school,track_id=track),None)
        admission={track:choices["programs"][0]["id"]}
        await call("/versions",dict(version=1,journey=dict(plan=school,selected=track,admission=admission)),key)
        assert (await call("/versions/2",key=key))["admission"]==admission
        await call("/guardian", {"agree":False},key)
        assert (await call("/me",key=key))["locked"] and not (await call("/hr"))["candidates"]
        await call("/versions/1",key=key,expect=403)
        await call("/me",key=key,method="DELETE")
        await call("/me",key=key,expect=401)
        # A separate adult profile subscribes to future publications and marks a result.
        import career_life_worker as alerts
        from pulse_bot import Bot
        from pulse_bot_transport import Telegram
        alerts.CHANNEL=Path(os.environ["PULSE_CABINET_DB"]).with_name("mock-worker.key")
        alerts.heartbeat()
        adult=(await call("/create",{"consent":True},None))["token"]
        plan=await call("/api/v1/plan",{"minor":False,"finish":True,
                        "answers":[{"id":"interest","text":"Анализ данных и SQL"}]},None)
        journey={"plan":plan,"selected":plan["tracks"][0]["id"]}
        await call("/versions",dict(version=0,journey=journey),adult)
        await call("/hr/pilot",key=adult,expect=403)
        await call("/preferences",dict(pilot_consent=True),adult)
        assert (await call("/pilot/visit",{},adult))["hint"] is None
        groups=(await call("/hr/pilot"))["groups"]
        assert len(groups)==3 and sum(r["total"] for r in groups)==1
        await call("/life/outcomes",{"journey":journey,"kind":"offer"},adult)
        await call("/life/outcomes",{"journey":journey,"kind":"offer"},adult)
        await call("/life/watches",{"kind":"vacancy","city":"Москва","query":"SQL","consent":True},adult)
        await call("/life/watches",{"kind":"all","city":"МСК","query":"SQL","consent":True},adult)
        code=(await call("/life/link",{},adult))["code"]
        outgoing=[]
        async def fake_telegram(request):
            assert request.url.path.endswith("/sendMessage")
            outgoing.append(json.loads(request.content))
            return httpx.Response(200,json={"ok":True,"result":{}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(fake_telegram)) as fake:
            bot=Bot(Telegram(fake,"123456:offline_telegram_test_only"),client)
            await bot.handle({"message":{"chat":{"id":17,"type":"private"},"from":{"id":17},"text":"/alerts "+code}})
            await call("/hr/catalog",dict(draft,city="Москва",title="Практикант SQL"))
            await call("/hr/catalog",dict(draft,city="Самара",title="Другая вакансия SQL"))
            # Concurrent polls must consume a matching publication only once,
            # even if both subscriptions match it.
            await asyncio.gather(alerts.deliver(bot),alerts.deliver(bot))
            await alerts.deliver(bot)
            assert len(outgoing)==2 and outgoing[1]["chat_id"]==17 and "Практикант SQL" in outgoing[1]["text"]
            await bot.handle({"message":{"chat":{"id":17,"type":"private"},"from":{"id":17},"text":"/alerts off"}})
        state=await call("/life",key=adult)
        assert not state["linked"] and len(state["news"])==1
        report=await call("/hr/outcomes")
        assert report["participants"]==report["totals"]["offer"]==report["notifications"]==1
        assert report["subscriptions"]==2
        await call("/preferences",dict(pilot_consent=False),adult)
        assert not any(r["total"] for r in (await call("/hr/pilot"))["groups"])
        await call("/me",key=adult,method="DELETE")
        assert not (await call("/hr/outcomes"))["participants"]
        print(f"PASS {database}: {len(sequence)} serial + 4 concurrent requests, 2 republish cycles, concurrent mock Telegram, outcomes, admission, pilot")
    return sequence


def private_check():
    import psycopg
    if os.getenv("PULSE_CABINET_POSTGRES") or os.getenv("PULSE_DB_PASSWORD"):
        raise RuntimeError("Refusing to use existing app database settings")
    dsn = "host=127.0.0.1 dbname=hr_qa user=qa port=5432 connect_timeout=2"
    os.environ.update(PULSE_SIGNING_KEY=secrets.token_urlsafe(32), PULSE_AUDIT_MEMORY="1",
                      PULSE_DB_PASSWORD=os.environ.pop("POSTGRES_PASSWORD"))
    for n in range(90):
        try:
            with psycopg.connect(dsn, password=os.environ["PULSE_DB_PASSWORD"]) as conn:
                version, name = conn.execute("SELECT version(),current_database()").fetchone()
                assert name=="hr_qa" and version.startswith("PostgreSQL 16.")
                print(version.partition(" on ")[0])
            break
        except psycopg.OperationalError:
            if n==89:
                raise
            time.sleep(.25)
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["PULSE_CABINET_DB"]=str(Path(tmp)/"test.db")
        sqlite_result = asyncio.run(exercise("sqlite"))
        os.environ["PULSE_CABINET_POSTGRES"]=dsn
        postgres_result = asyncio.run(exercise("postgres"))
        assert postgres_result==sqlite_result
        print("PASS matching response statuses on both database engines")


if __name__=="__main__":
    if os.getenv("PULSE_QA_PRIVATE")=="1" and __file__=="<stdin>":
        private_check()
    else:
        launch()
