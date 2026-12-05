"""Single-household-per-deployment boundary.

Each household must receive its own database, secrets and deployment. The marker
prevents an operator from accidentally starting a differently named household
against an existing database. This is intentionally not a shared multi-tenant DB.
"""
import os, sqlite3


def enforce_household_database(db_path: str, environment: str = "development") -> str:
    household_id = os.getenv("HOUSEHOLD_ID", "local-development").strip()
    if environment == "production" and (not household_id or household_id == "local-development"):
        raise RuntimeError("Set a unique HOUSEHOLD_ID for this household deployment")
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    with sqlite3.connect(db_path, timeout=15) as db:
        db.execute("CREATE TABLE IF NOT EXISTS deployment_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        row = db.execute("SELECT value FROM deployment_metadata WHERE key='household_id'").fetchone()
        if row and row[0] != household_id:
            raise RuntimeError("Database belongs to a different HOUSEHOLD_ID; use a separate database and deployment")
        db.execute("INSERT OR IGNORE INTO deployment_metadata(key,value) VALUES('household_id',?)", (household_id,))
        db.commit()
    return household_id
