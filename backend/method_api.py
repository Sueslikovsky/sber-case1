"""Independent editor access. No student, recruiter or history credentials in browser storage."""
from datetime import datetime, timezone
import json
from fastapi import APIRouter, Depends, HTTPException

import cabinet_store as store
from cabinet import auth, no_store
from catalogue import BY_ID
import methodology as method
import opportunities
import events
import trajectory
from hr_catalog import rows

def editor(token: str = Depends(auth)):
    if not method.allowed(token):
        raise HTTPException(403,"Нужен отдельный ключ методиста.")
    return "Методист"


router=APIRouter(prefix="/api/v1/method", tags=["methodology"],
                 dependencies=[Depends(editor),Depends(no_store)])


@router.get("")
def settings():
    with store.archive() as db:
        history=method.lookup(db,20)
        offers=opportunities.list_open(db=db)
        materials=rows(db)
        scheduled=list(events.schedule(db=db))
    roles=[]
    for i,r in BY_ID.items():
        key=str(i)
        names=method.choices(key)
        def linked(item):
            return key in item.get("roles",[]) or bool(set(names).intersection(item.get("skills",[])))
        jobs=sum(1 for x in offers if x["kind"]!="course" and linked(x))
        courses=sum(1 for x in offers if x["kind"]=="course" and linked(x))
        meetings=sum(1 for x in scheduled if linked(x))
        missing=[s for s in names if not trajectory.material_for_skill(s) and
                 not any(s in x.get("skills",[]) and x["kind"] in ("article","video","audio") for x in materials)]
        roles.append({"id":key,"title":r.title,"skills":names,"jobs":jobs,
                      "events":meetings,"courses":courses,"gaps":missing})
    return {"current":history[0] if history else method.DEFAULT,"history":history,"roles":roles}


@router.post("/check")
def preview(draft:method.Draft):
    live=method.read()
    issues=method.conflict_report(draft)
    if live["version"]!=draft.version:
        raise HTTPException(409,"Кто-то уже опубликовал другую версию. Обновите страницу.")
    return {"issues":issues,"examples":method.preview(draft, live) if not issues else []}


@router.post("/publish")
def publish(draft:method.Draft, author:str=Depends(editor)):
    issues=method.conflict_report(draft)
    if issues:
        raise HTTPException(422,issues[0]["why"])
    content=method.serialize(draft)
    with store.archive() as db:
        if db.postgres:
            db.execute("SELECT pg_advisory_xact_lock(83891248)")
        db.execute(method.TABLE)
        live=next(iter(method.lookup(db)),method.DEFAULT)
        if live["version"]!=draft.version:
            raise HTTPException(409,"Версия уже изменилась. Обновите страницу и проверьте правки.")
        if all(live[k]==v for k,v in content.items()):
            raise HTTPException(409,"Эти настройки уже действуют.")
        updated={**content,"version":draft.version+1,"author":author,
                 "when":datetime.now(timezone.utc).isoformat(timespec="seconds")}
        db.execute("INSERT INTO pulse_methodology (tenant,version,body) VALUES (?,?,?)",
                   (store.tenant(),updated["version"],json.dumps(updated,ensure_ascii=False)))
    return updated
