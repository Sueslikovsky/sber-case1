"""Short personal archives. Each deployment binds its own partner on the server."""
from contextlib import contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3


HOME = Path(__file__).resolve().parent / ".runtime"
COLUMNS = """CREATE TABLE IF NOT EXISTS pulse_accounts (
    tenant TEXT NOT NULL, owner TEXT NOT NULL, state TEXT NOT NULL,
    PRIMARY KEY (tenant,owner))"""
PROFILES = """CREATE TABLE IF NOT EXISTS pulse_profiles (
    tenant TEXT NOT NULL, profile_id TEXT NOT NULL, state TEXT NOT NULL,
    projection TEXT, PRIMARY KEY (tenant,profile_id))"""
LINKS = """CREATE TABLE IF NOT EXISTS pulse_profile_links (
    tenant TEXT NOT NULL, owner TEXT NOT NULL, profile_id TEXT NOT NULL,
    PRIMARY KEY (tenant,owner), UNIQUE (tenant,profile_id),
    FOREIGN KEY (tenant,owner) REFERENCES pulse_accounts(tenant,owner) ON DELETE CASCADE,
    FOREIGN KEY (tenant,profile_id) REFERENCES pulse_profiles(tenant,profile_id) ON DELETE CASCADE)"""
MIGRATIONS = """CREATE TABLE IF NOT EXISTS pulse_profile_schema (
    tenant TEXT PRIMARY KEY, version INTEGER NOT NULL)"""
PROFILE_KEYS = frozenset(("versions", "share", "work_format", "shortlisted"))


def _postgres(dsn):
    """Keep passwords out of DSNs passed to the server on the command line."""
    import psycopg
    from psycopg.conninfo import conninfo_to_dict
    options = {"connect_timeout": 5}
    password = os.getenv("PULSE_DB_PASSWORD")
    if password and "password" not in conninfo_to_dict(dsn) and not os.getenv("PGPASSWORD"):
        options["password"] = password
    return psycopg.connect(dsn, **options)


def init_hr():
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = HOME / "hr.key"
    try:
        fd = os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        print("Ключ уже создан. Существующий файл оставлен без изменений.")
        return
    with os.fdopen(fd, "w", encoding="ascii") as output:
        output.write(secrets.token_urlsafe(32))
    print("Ключ для входа организатора сохранён в backend/.runtime/hr.key")


def hr_allowed(token: str) -> bool:
    expected = os.getenv("PULSE_HR_TOKEN")
    if expected is None:
        try:
            expected = (HOME / "hr.key").read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            return False
    return len(expected) >= 24 and hmac.compare_digest(token.encode(), expected.encode())


def tenant():
    return os.getenv("PULSE_CABINET_PARTNER", "campus")


def owner_id(token):
    return hashlib.sha256((tenant() + "\n" + token).encode()).hexdigest()


def chosen(j):
    return next((t for t in j["plan"]["tracks"] if t["id"] == j.get("selected")), None)


def latest(a):
    return a["versions"][0]["journey"] if a["versions"] else None


def summary(j):
    track = chosen(j)
    if not track:
        return {"role": "Сравнение направлений", "done": 0, "total": 0}
    return {"role": track["title"], "done": len(j["done"].get(track["id"], [])), "total": len(track["steps"])}


def profile(a):
    # Never disclose the archive key, messages, evidence or raw interview to a recruiter.
    j = latest(a)
    if (not a["share"] or (a.get("minor") and not a.get("guardian"))
            or not j or not (track := chosen(j))):
        return None
    answers=j["played"].get(track["id"],[])
    solved={scene["skill"] for scene,answer in zip(track["scene"],answers)
            if scene.get("skill") and scene["choices"][answer]["correct"]}
    practiced=[s["name"] for s in track["skills"] if s["name"] in solved]
    studying=[s["name"] for s in track["skills"] if s["name"] not in solved]
    # Share geometry only. Empty/stale axes have no impact on candidate matching.
    portrait=j["plan"].get("portrait",{})
    axes=[{"id":x["id"],"value":x["value"]} for x in portrait.get("axes",[])]
    seed=portrait.get("artSeed")
    art={"artSeed":seed} if isinstance(seed,str) and re.fullmatch(r"[a-f0-9]{24}",seed) else {}
    return {"id": a["id"], **summary(j),
            "work_format":a.get("work_format",""),
            "role_id":track["id"],"skills":practiced, "studying":studying,
            "axes":axes, **art, "shortlisted":a.get("shortlisted",False),
            "progress": [{"when": v["when"], **summary(v["journey"])} for v in a["versions"][:5]
                         if chosen(v["journey"])],
            "visits": sum(b["status"] == "visited" for b in a["events"]),
            "applications": [pick(x, ("id","kind","url","title","deadline","submission","status","when"))
                             for x in a.get("applications", []) if x["status"] != "cancelled"],
            "invites": [public_invite(invite) for invite in a["invites"]]}


def pick(obj, keys):
    return {k: obj[k] for k in keys if k in obj}


def demo_address(invitation_id):
    return "demo-" + invitation_id[:8] + "@example.invalid"


def public_invite(invite):
    allowed = pick(invite, ("id", "topic", "when", "status", "offer", "title", "url"))
    if invite["status"] == "accepted" and invite.get("demo_contact") == demo_address(invite["id"]):
        allowed["demo_contact"] = demo_address(invite["id"])
    return allowed


def dump(obj):
    return json.dumps(obj, ensure_ascii=False)


def split_state(account):
    # Unknown fields stay private. The bridge is the only persistent owner ↔ profile mapping.
    private = {k:v for k,v in account.items() if k != "id" and k not in PROFILE_KEYS}
    learning = pick(account, PROFILE_KEYS)
    card = profile(account)
    if card:
        for invite in card["invites"]:
            # Consent marker only. No contact string, even a synthetic one, in pulse_profiles.
            if invite.pop("demo_contact", None):
                invite["demo_allowed"] = True
    return dump(private), dump(learning), dump(card) if card else None


class Store:
    def __init__(self, conn, postgres):
        self.conn = conn
        self.postgres = postgres

    def execute(self, query, params=()):
        if self.postgres:
            query = query.replace("?", "%s")
        return self.conn.execute(query, params)

    def _ready(self):
        if self.postgres:
            exists = self.execute("SELECT to_regclass('pulse_profile_schema')").fetchone()[0]
        else:
            exists = self.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pulse_profile_schema'").fetchone()
        if not exists:
            return False
        row = self.execute("SELECT version FROM pulse_profile_schema WHERE tenant=?", (tenant(),)).fetchone()
        if row and row[0] != 1:
            raise RuntimeError("Неизвестная версия хранилища профилей.")
        return bool(row)

    def prepare(self):
        if self._ready():
            return
        if self.postgres:
            # Covers all workers, including the first simultaneous request after an upgrade.
            self.execute("SELECT pg_advisory_xact_lock(83891244)")
            if self._ready():
                return
        for ddl in (COLUMNS, PROFILES, LINKS, MIGRATIONS):
            self.execute(ddl)
        # Claim this tenant atomically. Another worker may just have installed the schema.
        # The marker is only visible after the entire migration commits, including all links.
        claimed = self.execute("""INSERT INTO pulse_profile_schema (tenant,version) VALUES (?,1)
            ON CONFLICT (tenant) DO NOTHING""", (tenant(),))
        if claimed.rowcount != 1:
            row = self.execute("SELECT version FROM pulse_profile_schema WHERE tenant=?", (tenant(),)).fetchone()
            if not row or row[0] != 1:
                raise RuntimeError("Не удалось определить версию хранилища профилей.")
            return
        # Each partner upgrades independently. DDL, archive conversion and marker commit together.
        rows = self.execute("""SELECT a.owner,a.state FROM pulse_accounts a
            WHERE a.tenant=? AND NOT EXISTS (
                SELECT 1 FROM pulse_profile_links l WHERE l.tenant=a.tenant AND l.owner=a.owner)""", (tenant(),))
        for owner, raw in rows:
            state = json.loads(raw)
            private, learning, projection = split_state(state)
            self._insert_profile(owner, state["id"], learning, projection)
            self.execute("UPDATE pulse_accounts SET state=? WHERE tenant=? AND owner=?", (private,tenant(),owner))

    def one(self, owner):
        query = """SELECT a.state,l.profile_id,p.state FROM pulse_accounts a
            JOIN pulse_profile_links l ON l.tenant=a.tenant AND l.owner=a.owner
            JOIN pulse_profiles p ON p.tenant=l.tenant AND p.profile_id=l.profile_id
            WHERE a.tenant=? AND a.owner=?"""
        row = self.execute(query + (" FOR UPDATE" if self.postgres else ""), (tenant(),owner)).fetchone()
        if not row:
            return None
        return {**json.loads(row[0]), "id":row[1], **json.loads(row[2])}

    def public(self):
        # No access to account data, private links or even the complete signed learning archive.
        rows = self.execute("SELECT projection FROM pulse_profiles WHERE tenant=? AND projection IS NOT NULL",
                            (tenant(),))
        for (raw,) in rows:
            card = json.loads(raw)
            for invite in card["invites"]:
                if invite.pop("demo_allowed",False) and invite["status"]=="accepted":
                    invite["demo_contact"] = demo_address(invite["id"])
            yield card

    def by_ref(self, ref):
        # Candidate lookup uses the unique bridge. A QR digest is private to the owner's bookings.
        if len(ref) == 16:
            rows = self.execute("SELECT owner FROM pulse_profile_links WHERE tenant=? AND profile_id=?",
                                (tenant(),ref))
        else:
            rows = self.execute("SELECT owner FROM pulse_accounts WHERE tenant=? AND state LIKE ?",
                                (tenant(), '%"' + ref + '"%'))
        for (owner,) in rows.fetchall():
            account = self.one(owner)
            if account is not None:
                yield owner, account

    def _insert_profile(self, owner, profile_id, learning, projection):
        self.execute("INSERT INTO pulse_profiles (tenant,profile_id,state,projection) VALUES (?,?,?,?)",
                     (tenant(),profile_id,learning,projection))
        self.execute("INSERT INTO pulse_profile_links (tenant,owner,profile_id) VALUES (?,?,?)",
                     (tenant(),owner,profile_id))

    def add(self, owner, state):
        private, learning, projection = split_state(state)
        self.execute("INSERT INTO pulse_accounts (tenant,owner,state) VALUES (?,?,?)",
                     (tenant(),owner,private))
        self._insert_profile(owner,state["id"],learning,projection)

    def put(self, owner, state):
        private, learning, projection = split_state(state)
        updated = self.execute("""UPDATE pulse_profiles SET state=?,projection=?
            WHERE tenant=? AND profile_id=? AND EXISTS (
                SELECT 1 FROM pulse_profile_links WHERE tenant=? AND owner=? AND profile_id=?)""",
            (learning,projection,tenant(),state["id"],tenant(),owner,state["id"]))
        if updated.rowcount != 1:
            raise ValueError("Кабинет не связан с этим профилем.")
        self.execute("UPDATE pulse_accounts SET state=? WHERE tenant=? AND owner=?", (private,tenant(),owner))

    def remove(self, owner):
        # Deleting the profile cascades to the private bridge, then delete the account.
        self.execute("""DELETE FROM pulse_profiles WHERE tenant=? AND profile_id=(
            SELECT profile_id FROM pulse_profile_links WHERE tenant=? AND owner=?)""",
            (tenant(),tenant(),owner))
        self.execute("DELETE FROM pulse_accounts WHERE tenant=? AND owner=?", (tenant(),owner))


@contextmanager
def archive():
    # Single short transaction per command: ticket reuse and concurrent saves are serialized.
    dsn = os.getenv("PULSE_CABINET_POSTGRES")
    if dsn:
        conn = _postgres(dsn)
    else:
        db = Path(os.getenv("PULSE_CABINET_DB", str(HOME / "cabinet.sqlite3")))
        db.parent.mkdir(exist_ok=True, mode=0o700, parents=True)
        conn = sqlite3.connect(db, timeout=8)
    try:
        if not dsn:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA secure_delete=ON")
            conn.execute("BEGIN IMMEDIATE")
        db = Store(conn, bool(dsn))
        db.prepare()
        yield db
        conn.commit()
    finally:
        conn.close()
