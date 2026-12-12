"""Offline reproducible exercise, no service, credentials, or external traffic required."""
import asyncio
import json
import os
from pathlib import Path
import secrets
from statistics import median
import sys
import tempfile
import time
from unittest.mock import patch
import uuid

import httpx

if "__file__" in globals() and Path(__file__).is_file():
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))


async def replay():
    # Replace the HTTP transport, not the application code. All tools get fabricated keys.
    import economy
    import gigachat
    import main

    records=[]
    def mock(request):
        assert str(request.url)==gigachat.CHAT
        body=json.loads(request.content)
        assert not any(word in repr(body) for word in ("Private marker","private@example.org"))
        records.append(body)
        question=body["messages"][0]["content"]==gigachat.SYSTEM
        return httpx.Response(200,json={
            "usage":{"prompt_tokens":140,"completion_tokens":10},
            "choices":[{"finish_reason":"stop","message":{"content":
                "Что тебя привлекает в аналитике данных?" if question else "11"}}]})

    constructor=httpx.AsyncClient
    h1={"X-Pulse-Session":str(uuid.uuid4())}
    h2={"X-Pulse-Session":str(uuid.uuid4())}
    body={"answers":[{"id":"goal","text":"Анализ данных Private marker private@example.org"}]}
    async with constructor(transport=httpx.ASGITransport(app=main.app),base_url="http://testserver") as client:
        async def submit(path,headers,values):
            result=await client.post("/api/v1/"+path,headers=headers,json=values)
            result.raise_for_status()
            return result.json()

        with patch.object(httpx,"AsyncClient",lambda **kw:constructor(transport=httpx.MockTransport(mock),**kw)):
            await submit("interview",h1,{})
            await submit("interview",h1,body)
            await submit("interview",h1,body)
            plan=await submit("plan",h1,body)
            packet={"plan":plan,"track_id":plan["tracks"][0]["id"]}
            await submit("economy/choices",h1,packet)
            first=await submit("economy/map",h1,packet)
            second=await submit("economy/map",h1,packet)
            assert first["recorded"] and not second["recorded"]
            await submit("interview",h2,{"answers":[{"id":"goal","text":"Интересен дизайн и визуальные макеты"}]})
            await submit("economy/exit",h2,{"reason":"time"})
            result=await client.get("/api/v1/hr/economy?days=1",headers={"Authorization":"Bearer "+os.environ["PULSE_HR_TOKEN"]})
            result.raise_for_status()
            report=result.json()
    assert len(records)==3 and report["calls"]==3 and report["cache_hits"]==1
    assert (report["dialogs"],report["maps"],report["abandoned"])==(2,1,1)
    assert report["provider_tokens"]==450 and report["estimated_tokens"]==0
    assert report["cost_per_map"]==3 and report["cost_all_per_map"]==4.5
    return {k:report[k] for k in ("dialogs","maps","abandoned","calls","cache_hits","tokens","cost_per_map","cost_all_per_map","benchmark")}


def volume():
    """Analytic query over a fabricated cohort. No concurrent load is implied."""
    import economy
    import trajectory
    now=time.time()
    org=economy.partner()
    with economy.tx() as db:
        db.executemany("""INSERT INTO dialogs
        (sid,org,began,last,mapped,stage,messages,cloud,provider,spent,calls,reason)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        ((f"synthetic-{i}",org,now-80,now,now if i%5<3 else 0,5 if i%5<3 else 2,10 if i%5<3 else 2,
          *([450 if i%5<3 else 150]*3),3 if i%5<3 else 1,"" if i%5<3 else "time") for i in range(10_000)))
    times=[]
    for _ in range(5):
        before=time.perf_counter()
        data=economy.report(30)
        times.append(round(1000*(time.perf_counter()-before),2))
    assert data["dialogs"]==10_000 and data["maps"]==6000 and data["conversion"]==.6
    assert data["tokens"]==3_300_000 and data["cost_per_map"]==4.5 and data["cost_all_per_map"]==5.5
    turn=economy.Turn("offline","feed",time.time())
    token=economy.current.set(turn)
    try:
        queries=["Python","SQL","Excel","Python","Excel","SQL"]
        matched=[trajectory.search_catalog(q) for q in queries]
        assert all(matched) and matched[:3]==[matched[3],matched[5],matched[4]]
        assert turn.search_hits==3
    finally:
        economy.current.reset(token)
    return {"dialogs":data["dialogs"],"maps":data["maps"],"tokens":data["tokens"],
            "median_read_ms":median(times),"queries":turn.searches,"search_hits":turn.search_hits}


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="pulse-synthetic-") as work:
        os.environ.update({
            "PULSE_SIGNING_KEY":secrets.token_hex(32),"PULSE_HR_TOKEN":secrets.token_hex(32),
            "PULSE_CABINET_POSTGRES":"","PULSE_CABINET_DB":str(Path(work)/"accounts.sqlite3"),
            "PULSE_AUDIT_MEMORY":"1","PULSE_ECONOMY_DB":str(Path(work)/"turns.sqlite3"),
            "GIGACHAT_CREDENTIALS":"","GIGACHAT_ACCESS_TOKEN":"demo","PULSE_LLAMA_URL":"",
            "PULSE_SESSION_TOKEN_LIMIT":"8000","PULSE_PRICE_PER_1K":"10","PULSE_CACHE_TTL":"300",
            "PULSE_EVENTS_PATH":"","PULSE_OPPORTUNITIES_PATH":"","GIGACHAT_CA_BUNDLE":""})
        test=asyncio.run(replay())
        os.environ["PULSE_ECONOMY_DB"]=str(Path(work)/"cohort.sqlite3")
        print(json.dumps({"synthetic":True,"test_rate_per_1000":10,"mock_transport":test,"cohort":volume()},
                         ensure_ascii=False,indent=2))
