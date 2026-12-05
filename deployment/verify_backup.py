#!/usr/bin/env python3
"""Verify a CAREWATCH SQLite backup is structurally sound and queryable."""
import sqlite3, sys, os, json
if len(sys.argv)!=2: raise SystemExit("Usage: python deployment/verify_backup.py <backup.db>")
path=sys.argv[1]
if not os.path.isfile(path): raise SystemExit(f"Backup not found: {path}")
with sqlite3.connect(f"file:{os.path.abspath(path)}?mode=ro",uri=True) as db:
    check=db.execute("PRAGMA integrity_check").fetchone()[0]
    if check!="ok": raise SystemExit(f"SQLite integrity_check failed: {check}")
    tables=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    counts={}
    for table in tables:
        safe=table.replace('"','""')
        counts[table]=db.execute(f'SELECT COUNT(*) FROM "{safe}"').fetchone()[0]
print(json.dumps({"status":"verified","integrity_check":check,"tables":counts},indent=2))
