import sqlite3, json, threading, os

class Repo:
    """Thread-safe SQLite JSON repository with durable key/value state snapshots."""
    def __init__(self, path):
        parent=os.path.dirname(os.path.abspath(path))
        os.makedirs(parent, exist_ok=True)
        self.c=sqlite3.connect(path, check_same_thread=False, timeout=15)
        self.l=threading.RLock()
        with self.l:
            self.c.execute("PRAGMA journal_mode=WAL")
            self.c.execute("PRAGMA busy_timeout=15000")
            self.c.execute("create table if not exists rec(kind text,id text,body text,primary key(kind,id))")
            self.c.execute("create table if not exists app_state(key text primary key, body text not null)")
            self.c.commit()
    def put(self, kind, id, obj):
        with self.l:
            self.c.execute("insert or replace into rec values(?,?,?)", (kind, str(id), json.dumps(obj, default=str)))
            self.c.commit()
    def all(self, kind, limit=200):
        with self.l:
            rows=self.c.execute("select body from rec where kind=? order by rowid desc limit ?", (kind, limit)).fetchall()
            return [json.loads(r[0]) for r in rows]
    def get_state(self, key, default=None):
        with self.l:
            row=self.c.execute("select body from app_state where key=?", (key,)).fetchone()
            return json.loads(row[0]) if row else default
    def put_state(self, key, value):
        with self.l:
            self.c.execute("insert or replace into app_state values(?,?)", (key,json.dumps(value,default=str)))
            self.c.commit()

    def purge_older_than(self, kinds, cutoff_ts):
        """Delete only explicitly selected time-stamped telemetry records."""
        removed = 0
        with self.l:
            rows = self.c.execute("select kind,id,body from rec where kind in (%s)" %
                ",".join("?" for _ in kinds), tuple(kinds)).fetchall()
            for kind, rid, body in rows:
                try:
                    obj=json.loads(body)
                    ts=float(obj.get("ts", obj.get("timestamp", 0)) or 0)
                except Exception:
                    ts=0
                if ts and ts < cutoff_ts:
                    self.c.execute("delete from rec where kind=? and id=?", (kind,rid))
                    removed += 1
            self.c.commit()
        return removed
