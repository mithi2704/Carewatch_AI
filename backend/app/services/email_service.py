"""SMTP delivery helper. No provider is contacted unless SMTP_HOST is configured."""
import os, smtplib
from email.message import EmailMessage


def send_email(to_address: str, subject: str, body: str) -> bool:
    host = os.getenv("SMTP_HOST", "").strip()
    sender = os.getenv("SMTP_FROM", "").strip()
    if not host or not sender:
        return False
    port = int(os.getenv("SMTP_PORT", "587"))
    username = os.getenv("SMTP_USERNAME", "")
    password = os.getenv("SMTP_PASSWORD", "")
    use_ssl = os.getenv("SMTP_USE_SSL", "false").lower() == "true"
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to_address
    msg["Subject"] = subject
    msg.set_content(body)
    if use_ssl:
        with smtplib.SMTP_SSL(host, port, timeout=12) as smtp:
            if username: smtp.login(username, password)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=12) as smtp:
            smtp.ehlo()
            if os.getenv("SMTP_STARTTLS", "true").lower() == "true": smtp.starttls(); smtp.ehlo()
            if username: smtp.login(username, password)
            smtp.send_message(msg)
    return True
