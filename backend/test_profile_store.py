"""Storage boundaries and upgrades. Uses only test_cabinet's isolated test DB."""
from contextlib import closing, contextmanager
import json
import os
import sqlite3

import pytest

from cabinet_store import Store, archive, _postgres, COLUMNS, owner_id, tenant
from test_cabinet import ADMIN, call, create, isolated, journey, save


@contextmanager
def legacy_store():
    dsn = os.getenv("PULSE_CABINET_POSTGRES")
    with closing(_postgres(dsn) if dsn else sqlite3.connect(os.environ["PULSE_CABINET_DB"])) as conn:
        with conn:
            conn.execute(COLUMNS)
            yield Store(conn, bool(dsn))


def old_state(journey, profile_id):
    return {"id":profile_id, "created":"2026-01-21", "versions":[
                {"when":"2026-12-10","version":1,"journey":journey}],
            "project":{"notes":["private notebook"]}, "contact":"private@example.invalid",
            "share":True,"notify":False,"events":[],"notes":[],"invites":[], "follow":[]}


def test_migration_preserves_accounts_and_skips_other_partners(journey,monkeypatch):
    legacy = old_state(journey,"a123456789012345")
    token = "local-before-split"
    owner = owner_id(token)
    with legacy_store() as store:
        for i in range(4):
            record=old_state(journey,str(i)*16)
            store.execute("INSERT INTO pulse_accounts VALUES (?,?,?)",(tenant(),str(i),json.dumps(record)))
        for partner in (tenant(),"different"):
            store.execute("INSERT INTO pulse_accounts VALUES (?,?,?)",(partner,owner,json.dumps(legacy)))
    assert call("/versions/1",token) == journey
    assert len(call("/hr",ADMIN)["candidates"]) == 5
    with archive() as db:
        assert db.one(owner) == legacy
        account = json.loads(db.execute("SELECT state FROM pulse_accounts WHERE tenant=? AND owner=?",
                                        (tenant(),owner)).fetchone()[0])
        assert account == {k:v for k,v in legacy.items() if k not in ("id","versions","share")}
        assert db.execute("SELECT owner,profile_id FROM pulse_profile_links WHERE tenant=? AND owner=?",
                          (tenant(),owner)).fetchone() == (owner,legacy["id"])
        state, public = db.execute("SELECT state,projection FROM pulse_profiles WHERE tenant=? AND profile_id=?",
                                  (tenant(),legacy["id"])).fetchone()
        assert json.loads(state)["versions"] == legacy["versions"]
        assert owner not in state+public and "private" not in state+public
        assert "versions" not in public and "Наставник" not in public
        assert json.loads(db.execute("SELECT state FROM pulse_accounts WHERE tenant='different'").fetchone()[0]) == legacy
    with archive() as db:
        assert db.one(owner)==legacy
        assert db.execute("SELECT COUNT(*) FROM pulse_profiles").fetchone()[0]==5
    with monkeypatch.context() as partner:
        partner.setenv("PULSE_CABINET_PARTNER","different")
        call("/me",token,code=401)
        assert [x["id"] for x in call("/hr",ADMIN)["candidates"]] == [legacy["id"]]
    call("/me",token,method="DELETE")
    with archive() as db:
        for table in ("pulse_accounts","pulse_profiles","pulse_profile_links"):
            assert db.execute(f"SELECT count(*) FROM {table} WHERE tenant=?",(tenant(),)).fetchone()[0]==4
            assert db.execute(f"SELECT count(*) FROM {table} WHERE tenant='different'").fetchone()[0]==1


def test_invalid_legacy_entry_rolls_back_whole_conversion(journey):
    legacy = old_state(journey,"b123456789012345")
    with legacy_store() as db:
        db.execute("INSERT INTO pulse_accounts VALUES (?,?,?)",(tenant(),"first",json.dumps(legacy)))
        db.execute("INSERT INTO pulse_accounts VALUES (?,?,?)",(tenant(),"second","bad json"))
    with pytest.raises(json.JSONDecodeError):
        with archive():
            pytest.fail("never expose a partially migrated account")
    with legacy_store() as db:
        assert json.loads(db.execute("SELECT state FROM pulse_accounts WHERE owner='first'").fetchone()[0])==legacy
        assert db.execute("SELECT state FROM pulse_accounts WHERE owner='second'").fetchone()[0]=="bad json"
        db.execute("UPDATE pulse_accounts SET state=? WHERE owner='second'",
                   (json.dumps(dict(legacy,id="c123456789012345")),))
    with archive() as db:
        assert len(list(db.public()))==2


def test_only_projection_is_read_and_consent_never_copies_contact(journey, monkeypatch):
    key=create()
    save(key,journey)
    public_id=call("/preferences",key,{"share":True})["id"]
    invite=call("/hr/invite",ADMIN,{"candidate":public_id,"topic":"Собеседование"})["invites"][0]
    call("/reply",key,{"id":invite["id"],"answer":"accepted"})
    call("/contact",key,{"id":invite["id"],"consent":True,"sber_demo":True})
    with archive() as db:
        assert "@example.invalid" in db.execute("SELECT state FROM pulse_accounts").fetchone()[0]
        state,public=db.execute("SELECT state,projection FROM pulse_profiles").fetchone()
        assert all(text not in state+public for text in ("@example.invalid","demo_contact",owner_id(key)))
        assert json.loads(public)["invites"][0]["demo_allowed"] is True
    queried=[]
    execute=Store.execute
    def trace(self, statement, params=()):
        queried.append(statement)
        return execute(self,statement,params)
    with monkeypatch.context() as change:
        change.setattr(Store,"execute",trace)
        assert "@example.invalid" in str(call("/hr/search",ADMIN,{"text":"SQL"}))
        assert "@example.invalid" in str(call("/hr",ADMIN))
    assert not any("pulse_accounts" in q or "pulse_profile_links" in q for q in queried)
    assert all("SELECT projection FROM" in q for q in queried if "FROM pulse_profiles" in q)
    call("/preferences",key,{"share":False})
    with archive() as db:
        assert db.execute("SELECT projection FROM pulse_profiles").fetchone()==(None,)
        assert "@example.invalid" not in db.execute("SELECT state FROM pulse_accounts").fetchone()[0]
    call("/me",key,method="DELETE")
    with archive() as db:
        for table in ("pulse_accounts","pulse_profiles","pulse_profile_links"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]==0
