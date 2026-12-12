from datetime import timedelta
import pytest
import events
import pilot
from test_cabinet import isolated, journey, call, save, create, ADMIN


@pytest.mark.parametrize("group", ["A","B","C"])
def test_opt_in_and_return(monkeypatch, journey, group):
    today = events.today()
    key = create()
    save(key,journey)
    monkeypatch.setattr(pilot.secrets,"choice",lambda choices:group)
    assert call("/hr/pilot",ADMIN)["groups"][0]["total"] == 0
    call("/preferences",key,{"pilot_consent":True,"notify":True})
    def report():
        return next(r for r in call("/hr/pilot",ADMIN)["groups"] if r["group"]==group)
    assert report()["total"] == 1
    assert call("/pilot/visit",key,{})["hint"] is None
    monkeypatch.setattr(events,"today",lambda:today+timedelta(days=7))
    hint = call("/pilot/visit",key,{})["hint"]
    if group == "A":
        assert hint is None
    else:
        assert hint["url"] == journey["plan"]["tracks"][0]["steps"][0]["url"]
        assert hint["adaptive"] == (group=="C")
    assert call("/pilot/visit",key,{})["hint"] is None
    monkeypatch.setattr(events,"today",lambda:today+timedelta(days=21))
    call("/preferences",key,{"pilot_consent":True,"notify":False})
    assert call("/pilot/visit",key,{})["hint"] is None
    journey["done"] = {journey["selected"]:[journey["plan"]["tracks"][0]["steps"][0]["id"]]}
    save(key,journey,1)
    assert report()["mature"] == 0
    monkeypatch.setattr(events,"today",lambda:today+timedelta(days=30))
    assert report() == dict(group=group,total=1,mature=1,returned=1,acted=1)
    call("/preferences",key,{"pilot_consent":False})
    assert report()["total"] == 0


def test_background_refresh_and_minor(monkeypatch,journey):
    today = events.today()
    minor=call("/create",data={"consent":True,"minor":True,"guardian":True})["token"]
    save(minor,journey)
    call("/preferences",minor,{"pilot_consent":True},409)
    key=create()
    save(key,journey)
    call("/preferences",key,{"pilot_consent":True})
    monkeypatch.setattr(events,"today",lambda:today+timedelta(days=29))
    call("/me",key)
    monkeypatch.setattr(events,"today",lambda:today+timedelta(days=30))
    call("/pilot/visit",key,{})
    assert not any(row["returned"] for row in call("/hr/pilot",ADMIN)["groups"])
