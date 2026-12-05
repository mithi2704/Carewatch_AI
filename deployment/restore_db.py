#!/usr/bin/env python3
"""Restore a verified SQLite backup to DB_PATH. Stop CAREWATCH before running."""
import os, sqlite3, sys, tempfile, shutil
if len(sys.argv)!=2: raise SystemExit("Usage: python deployment/restore_db.py <verified-backup.db>")
source=os.path.abspath(sys.argv[1]); target=os.path.abspath(os.environ.get("DB_PATH","backend/carewatch.db"))
if not os.path.isfile(source): raise SystemExit("Backup file not found")
with sqlite3.connect(f"file:{source}?mode=ro",uri=True) as check:
    if check.execute("PRAGMA integrity_check").fetchone()[0]!="ok": raise SystemExit("Backup integrity check failed")
os.makedirs(os.path.dirname(target),exist_ok=True)
fd,tmp=tempfile.mkstemp(prefix="carewatch-restore-",suffix=".db",dir=os.path.dirname(target)); os.close(fd)
try:
    with sqlite3.connect(source) as src, sqlite3.connect(tmp) as dst: src.backup(dst)
    with sqlite3.connect(tmp) as check:
        if check.execute("PRAGMA integrity_check").fetchone()[0]!="ok": raise SystemExit("Restored copy failed integrity check")
    if os.path.exists(target):
        backup=target+".pre-restore"
        if os.path.exists(backup): raise SystemExit(f"Safety backup already exists: {backup}; move it before retrying")
        shutil.copy2(target,backup)
    os.replace(tmp,target)
    print(f"Restored database to {target}. Previous DB backup: {target+'.pre-restore' if os.path.exists(target+'.pre-restore') else 'none'}")
finally:
    if os.path.exists(tmp): os.remove(tmp)
