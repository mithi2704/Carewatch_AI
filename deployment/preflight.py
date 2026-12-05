"""Production configuration preflight; does not connect to external providers."""
import os, sys
from urllib.parse import urlparse
try:
    from dotenv import load_dotenv
    load_dotenv(".env.production")
except ImportError:
    pass

errors=[]
def need(name, message=None):
    value=os.getenv(name,"").strip()
    if not value or value.startswith("REPLACE_"):
        errors.append(message or f"{name} must be configured")
    return value

def main():
    if os.getenv("ENVIRONMENT","").lower()!="production": errors.append("ENVIRONMENT must be production")
    if os.getenv("ALLOW_LEGACY_API_KEYS","true").lower()!="false": errors.append("ALLOW_LEGACY_API_KEYS must be false")
    pw=need("BOOTSTRAP_ADMIN_PASSWORD")
    if pw and len(pw)<16: errors.append("BOOTSTRAP_ADMIN_PASSWORD must be at least 16 characters")
    origins=need("CORS_ORIGINS")
    if origins and any(urlparse(x.strip()).scheme!="https" for x in origins.split(",")): errors.append("Every CORS_ORIGINS entry must use HTTPS")
    need("TRUSTED_HOSTS")
    household=need("HOUSEHOLD_ID", "HOUSEHOLD_ID must be a unique per-household deployment identifier")
    if household and household in ("local-development", "default", "test"): errors.append("HOUSEHOLD_ID must be unique and non-default")
    if os.getenv("REQUIRE_VERIFIED_EMAIL", "true").lower() != "true": errors.append("REQUIRE_VERIFIED_EMAIL must be true in production")
    if not os.getenv("SMTP_HOST") or not os.getenv("SMTP_FROM"): errors.append("SMTP_HOST and SMTP_FROM are required for verification and password recovery emails")
    if os.getenv("SMTP_USE_SSL", "false").lower() != "true" and os.getenv("SMTP_STARTTLS", "true").lower() != "true": errors.append("SMTP must use STARTTLS or implicit TLS in production")
    key=need("MFA_ENCRYPTION_KEY")
    if key:
        try:
            from cryptography.fernet import Fernet
            Fernet(key.encode())
        except Exception: errors.append("MFA_ENCRYPTION_KEY must be a valid Fernet key")
    hook=os.getenv("NOTIFICATION_WEBHOOK_URL","").strip()
    if hook and urlparse(hook).scheme!="https": errors.append("NOTIFICATION_WEBHOOK_URL must use HTTPS")
    sms_targets=os.getenv("NOTIFICATION_SMS_TO", "").strip()
    twilio=(os.getenv("TWILIO_ACCOUNT_SID"),os.getenv("TWILIO_AUTH_TOKEN"),os.getenv("TWILIO_FROM"))
    if sms_targets and not all(twilio): errors.append("SMS targets require TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_FROM")
    if errors:
        print("CAREWATCH AI production preflight: FAILED")
        for item in errors: print(" - "+item)
        return 1
    print("CAREWATCH AI production preflight: PASSED")
    print("This checks configuration only; it is not a security audit or provider connectivity test.")
    return 0

if __name__=="__main__": sys.exit(main())
