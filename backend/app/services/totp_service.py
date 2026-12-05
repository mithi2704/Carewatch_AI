"""RFC 6238 TOTP helpers. Secrets are encrypted by SecurityStore at rest."""
import base64, hashlib, hmac, secrets, struct, time

ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"

def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")

def _key(secret: str) -> bytes:
    padded = secret.upper() + "=" * ((8 - len(secret) % 8) % 8)
    return base64.b32decode(padded, casefold=True)

def code_at(secret: str, timestamp: int | float, digits: int = 6) -> str:
    counter = int(timestamp // 30)
    digest = hmac.new(_key(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(binary % (10 ** digits)).zfill(digits)

def verify_code(secret: str, code: str, timestamp: int | float | None = None, window: int = 1) -> bool:
    if not isinstance(code, str) or len(code) != 6 or not code.isdigit():
        return False
    now = time.time() if timestamp is None else timestamp
    return any(hmac.compare_digest(code_at(secret, now + offset * 30), code)
               for offset in range(-window, window + 1))

def provisioning_uri(secret: str, email: str, issuer: str = "CAREWATCH AI") -> str:
    from urllib.parse import quote
    label = quote(f"{issuer}:{email}", safe="")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"
