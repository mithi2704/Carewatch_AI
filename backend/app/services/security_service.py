"""SQLite-backed account and session service for CAREWATCH AI.

Passwords are stored as salted PBKDF2-HMAC-SHA256 hashes. Raw session tokens are
returned once to clients; only SHA-256 digests are persisted.
"""
import hashlib, hmac, os, secrets, sqlite3, threading, time, re, json
from cryptography.fernet import Fernet, InvalidToken
from app.services.totp_service import new_secret, verify_code, provisioning_uri

ROLES = {"admin", "family", "caregiver", "service"}
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

class SecurityStore:
    def __init__(self, db_path: str, session_hours: float = 8, mfa_encryption_key: str = ""):
        self.path = db_path
        self.session_seconds = max(1, int(session_hours * 3600))
        self.fernet = Fernet(mfa_encryption_key.encode()) if mfa_encryption_key else None
        self.lock = threading.RLock()
        parent = os.path.dirname(os.path.abspath(db_path))
        os.makedirs(parent, exist_ok=True)
        self.db = sqlite3.connect(db_path, check_same_thread=False, timeout=15)
        self.db.row_factory = sqlite3.Row
        with self.lock:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA busy_timeout=15000")
            self.db.execute("""CREATE TABLE IF NOT EXISTS users(
                id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL,
                role TEXT NOT NULL, password_hash TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
                created_at REAL NOT NULL, updated_at REAL NOT NULL)""")
            self.db.execute("""CREATE TABLE IF NOT EXISTS sessions(
                token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, created_at REAL NOT NULL,
                expires_at REAL NOT NULL, revoked_at REAL,
                FOREIGN KEY(user_id) REFERENCES users(id))""")
            self.db.execute("""CREATE TABLE IF NOT EXISTS security_audit(
                id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, actor TEXT,
                action TEXT NOT NULL, subject TEXT, detail TEXT)""")
            self.db.execute("""CREATE TABLE IF NOT EXISTS user_mfa(
                user_id TEXT PRIMARY KEY, secret_cipher BLOB NOT NULL, enabled INTEGER NOT NULL DEFAULT 0,
                recovery_hashes TEXT NOT NULL DEFAULT '[]', created_at REAL NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id))""")
            self.db.execute("""CREATE TABLE IF NOT EXISTS consent_records(
                id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, subject TEXT NOT NULL,
                purpose TEXT NOT NULL, granted INTEGER NOT NULL, recorded_by TEXT NOT NULL,
                note TEXT)""")
            self.db.execute("CREATE TABLE IF NOT EXISTS auth_tokens(token_hash TEXT PRIMARY KEY,user_id TEXT NOT NULL,purpose TEXT NOT NULL,created_at REAL NOT NULL,expires_at REAL NOT NULL,used_at REAL)")
            self.db.execute("CREATE TABLE IF NOT EXISTS email_verification(user_id TEXT PRIMARY KEY, verified_at REAL)")
            self.db.commit()

    @staticmethod
    def _password_hash(password: str, salt: bytes | None = None) -> str:
        salt = salt or secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
        return "pbkdf2_sha256$310000$%s$%s" % (salt.hex(), digest.hex())

    @staticmethod
    def _verify(password: str, encoded: str) -> bool:
        try:
            scheme, rounds, salt_hex, digest_hex = encoded.split("$")
            if scheme != "pbkdf2_sha256": return False
            candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds)).hex()
            return hmac.compare_digest(candidate, digest_hex)
        except Exception:
            return False

    def user_count(self):
        with self.lock: return self.db.execute("SELECT count(*) FROM users").fetchone()[0]

    def create_user(self, email, display_name, role, password):
        email = str(email).strip().lower()
        display_name = str(display_name).strip()
        if not _EMAIL.match(email): raise ValueError("A valid email address is required")
        if role not in ROLES - {"service"}: raise ValueError("Invalid human user role")
        if len(display_name) < 1 or len(display_name) > 100: raise ValueError("Display name must be 1–100 characters")
        if len(password) < 12 or len(password) > 256: raise ValueError("Password must be 12–256 characters")
        now = time.time(); uid = "usr_" + secrets.token_urlsafe(12)
        with self.lock:
            self.db.execute("INSERT INTO users VALUES(?,?,?,?,?,?,?,?)",
                (uid,email,display_name,role,self._password_hash(password),1,now,now))
            self.db.commit()
        return self.public_user(uid)

    def bootstrap_admin(self, email, password):
        if not email or not password or self.user_count(): return False
        created=self.create_user(email, "CAREWATCH Administrator", "admin", password)
        self.mark_email_verified(created["id"])
        self.audit("system", "bootstrap_admin_created", email, "Initial administrator provisioned from environment")
        return True

    def authenticate(self, email, password):
        email = str(email).strip().lower()
        with self.lock:
            row = self.db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        # Perform a fixed-cost hash on unknown accounts to reduce user enumeration timing.
        if not row:
            self._verify(password, self._password_hash("not-the-password"))
            return None
        if not row["enabled"] or not self._verify(password, row["password_hash"]): return None
        return dict(id=row["id"], email=row["email"], display_name=row["display_name"], role=row["role"])

    def is_email_verified(self, user_id):
        with self.lock:
            row=self.db.execute("SELECT verified_at FROM email_verification WHERE user_id=?",(user_id,)).fetchone()
        return bool(row and row[0])

    def mark_email_verified(self, user_id):
        with self.lock:
            self.db.execute("INSERT INTO email_verification(user_id,verified_at) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET verified_at=excluded.verified_at",(user_id,time.time()))
            self.db.commit()

    def issue_auth_token(self, user_id, purpose, ttl_seconds=3600):
        raw=secrets.token_urlsafe(40); digest=hashlib.sha256(raw.encode()).hexdigest(); now=time.time()
        with self.lock:
            self.db.execute("UPDATE auth_tokens SET used_at=? WHERE user_id=? AND purpose=? AND used_at IS NULL",(now,user_id,purpose))
            self.db.execute("INSERT INTO auth_tokens(token_hash,user_id,purpose,created_at,expires_at,used_at) VALUES(?,?,?,?,?,NULL)",(digest,user_id,purpose,now,now+ttl_seconds))
            self.db.commit()
        return raw

    def consume_auth_token(self, raw, purpose):
        digest=hashlib.sha256(str(raw).encode()).hexdigest(); now=time.time()
        with self.lock:
            row=self.db.execute("SELECT user_id FROM auth_tokens WHERE token_hash=? AND purpose=? AND used_at IS NULL AND expires_at>?",(digest,purpose,now)).fetchone()
            if not row: return None
            self.db.execute("UPDATE auth_tokens SET used_at=? WHERE token_hash=?",(now,digest)); self.db.commit()
            return row[0]

    def reset_password_with_token(self, raw, new_password):
        if len(new_password)<12 or len(new_password)>256: raise ValueError("Password must be 12–256 characters")
        digest=hashlib.sha256(str(raw).encode()).hexdigest(); now=time.time()
        with self.lock:
            row=self.db.execute("SELECT user_id FROM auth_tokens WHERE token_hash=? AND purpose='password_reset' AND used_at IS NULL AND expires_at>?",(digest,now)).fetchone()
            if not row: return False
            uid=row[0]
            self.db.execute("UPDATE users SET password_hash=?,updated_at=? WHERE id=?",(self._password_hash(new_password),now,uid))
            self.db.execute("UPDATE sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",(now,uid))
            self.db.execute("UPDATE auth_tokens SET used_at=? WHERE token_hash=?",(now,digest))
            self.db.commit()
        return True

    def create_session(self, user_id):
        token = secrets.token_urlsafe(48); now = time.time()
        with self.lock:
            self.db.execute("INSERT INTO sessions VALUES(?,?,?,?,NULL)",
                (hashlib.sha256(token.encode()).hexdigest(),user_id,now,now+self.session_seconds))
            self.db.commit()
        return token

    def session_user(self, token):
        digest = hashlib.sha256(token.encode()).hexdigest()
        now = time.time()
        with self.lock:
            row = self.db.execute("""SELECT u.id,u.email,u.display_name,u.role,u.enabled
                FROM sessions s JOIN users u ON u.id=s.user_id
                WHERE s.token_hash=? AND s.revoked_at IS NULL AND s.expires_at>?""", (digest,now)).fetchone()
        if not row or not row["enabled"]: return None
        return dict(id=row["id"], email=row["email"], display_name=row["display_name"], role=row["role"])

    def revoke_session(self, token):
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.lock:
            self.db.execute("UPDATE sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL", (time.time(),digest))
            self.db.commit()

    def user_by_email(self, email):
        with self.lock:
            row=self.db.execute("SELECT id,email,display_name,role FROM users WHERE email=?",(str(email).strip().lower(),)).fetchone()
        return dict(row) if row else None

    def public_user(self, user_id):
        with self.lock:
            row = self.db.execute("SELECT id,email,display_name,role,enabled,created_at FROM users WHERE id=?", (user_id,)).fetchone()
        return dict(row) if row else None

    def list_users(self):
        with self.lock:
            rows = self.db.execute("SELECT id,email,display_name,role,enabled,created_at FROM users ORDER BY created_at").fetchall()
        return [dict(x) for x in rows]

    def set_enabled(self, user_id, enabled):
        with self.lock:
            cur = self.db.execute("UPDATE users SET enabled=?,updated_at=? WHERE id=?", (int(bool(enabled)),time.time(),user_id))
            if not enabled:
                self.db.execute("UPDATE sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (time.time(),user_id))
            self.db.commit()
        return cur.rowcount > 0

    def audit(self, actor, action, subject=None, detail=""):
        with self.lock:
            self.db.execute("INSERT INTO security_audit(ts,actor,action,subject,detail) VALUES(?,?,?,?,?)",
                (time.time(),str(actor),str(action),str(subject or ""),str(detail)[:1000]))
            self.db.commit()

    def audit_rows(self, limit=200):
        with self.lock:
            rows=self.db.execute("SELECT ts,actor,action,subject,detail FROM security_audit ORDER BY id DESC LIMIT ?",(max(1,min(limit,1000)),)).fetchall()
        return [dict(x) for x in rows]

    def record_consent(self, subject, purpose, granted, recorded_by, note=""):
        if not subject.strip() or not purpose.strip(): raise ValueError("subject and purpose are required")
        with self.lock:
            self.db.execute("INSERT INTO consent_records(ts,subject,purpose,granted,recorded_by,note) VALUES(?,?,?,?,?,?)",
                (time.time(),subject.strip(),purpose.strip(),int(bool(granted)),recorded_by,str(note)[:1000]))
            self.db.commit()

    def consents(self, limit=200):
        with self.lock:
            rows=self.db.execute("SELECT ts,subject,purpose,granted,recorded_by,note FROM consent_records ORDER BY id DESC LIMIT ?",(max(1,min(limit,1000)),)).fetchall()
        return [dict(x) for x in rows]

    def change_password(self, user_id, old_password, new_password):
        if len(new_password) < 12 or len(new_password) > 256:
            raise ValueError("New password must be 12–256 characters")
        with self.lock:
            row=self.db.execute("SELECT password_hash FROM users WHERE id=? AND enabled=1",(user_id,)).fetchone()
            if not row or not self._verify(old_password,row["password_hash"]): return False
            self.db.execute("UPDATE users SET password_hash=?,updated_at=? WHERE id=?",
                            (self._password_hash(new_password),time.time(),user_id))
            self.db.execute("UPDATE sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                            (time.time(),user_id))
            self.db.commit()
        return True

    def mfa_status(self, user_id):
        with self.lock:
            row = self.db.execute("SELECT enabled FROM user_mfa WHERE user_id=?", (user_id,)).fetchone()
        return bool(row and row["enabled"])

    def _mfa_secret(self, user_id):
        if not self.fernet:
            raise ValueError("MFA_ENCRYPTION_KEY must be configured before enabling MFA")
        with self.lock:
            row = self.db.execute("SELECT secret_cipher FROM user_mfa WHERE user_id=?", (user_id,)).fetchone()
        if not row: return None
        try: return self.fernet.decrypt(row["secret_cipher"]).decode()
        except InvalidToken: raise RuntimeError("Stored MFA secret cannot be decrypted; verify MFA_ENCRYPTION_KEY")

    def begin_mfa(self, user_id):
        if not self.fernet: raise ValueError("MFA_ENCRYPTION_KEY must be configured before enabling MFA")
        secret = new_secret()
        cipher = self.fernet.encrypt(secret.encode())
        with self.lock:
            self.db.execute("INSERT INTO user_mfa(user_id,secret_cipher,enabled,recovery_hashes,created_at) VALUES(?,?,0,'[]',?) "
                            "ON CONFLICT(user_id) DO UPDATE SET secret_cipher=excluded.secret_cipher,enabled=0,recovery_hashes='[]',created_at=excluded.created_at",
                            (user_id, cipher, time.time()))
            self.db.commit()
        user = self.public_user(user_id)
        return {"secret": secret, "otpauth_uri": provisioning_uri(secret, user["email"])}

    def confirm_mfa(self, user_id, code):
        secret = self._mfa_secret(user_id)
        if not secret or not verify_code(secret, str(code)): return None
        recovery = [secrets.token_hex(5).upper() for _ in range(8)]
        hashes = [hashlib.sha256(x.encode()).hexdigest() for x in recovery]
        with self.lock:
            self.db.execute("UPDATE user_mfa SET enabled=1,recovery_hashes=? WHERE user_id=?", (json.dumps(hashes),user_id))
            self.db.execute("UPDATE sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (time.time(),user_id))
            self.db.commit()
        return recovery

    def verify_mfa(self, user_id, code):
        secret = self._mfa_secret(user_id)
        if not secret: return False
        if verify_code(secret, str(code)): return True
        digest = hashlib.sha256(str(code).upper().encode()).hexdigest()
        with self.lock:
            row = self.db.execute("SELECT recovery_hashes,enabled FROM user_mfa WHERE user_id=?",(user_id,)).fetchone()
            if not row or not row["enabled"]: return False
            hashes = json.loads(row["recovery_hashes"] or "[]")
            match = next((x for x in hashes if hmac.compare_digest(x,digest)),None)
            if not match: return False
            hashes.remove(match)
            self.db.execute("UPDATE user_mfa SET recovery_hashes=? WHERE user_id=?",(json.dumps(hashes),user_id))
            self.db.commit()
            return True

    def disable_mfa(self, user_id, code):
        if not self.mfa_status(user_id) or not self.verify_mfa(user_id, code): return False
        with self.lock:
            self.db.execute("DELETE FROM user_mfa WHERE user_id=?",(user_id,))
            self.db.execute("UPDATE sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (time.time(),user_id))
            self.db.commit()
        return True

    def would_remove_last_admin(self, user_id):
        with self.lock:
            row=self.db.execute("SELECT role,enabled FROM users WHERE id=?",(user_id,)).fetchone()
            if not row or row["role"]!="admin" or not row["enabled"]: return False
            count=self.db.execute("SELECT count(*) FROM users WHERE role='admin' AND enabled=1").fetchone()[0]
            return count <= 1
