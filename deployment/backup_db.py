#!/usr/bin/env python3
"""Consistent SQLite backup using the SQLite online backup API."""
import os, sqlite3, sys, time
src=os.environ.get("DB_PATH","/data/carewatch.db")
dest=sys.argv[1] if len(sys.argv)>1 else f"carewatch-backup-{time.strftime('%Y%m%d-%H%M%S')}.db"
if not os.path.isfile(src):
    raise SystemExit(f"Database file not found: {src}")
with sqlite3.connect(src) as source, sqlite3.connect(dest) as target:
    source.backup(target)
print(f"Backup written: {dest}")
