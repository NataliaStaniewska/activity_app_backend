"""Transactional account mail. The default configuration sends nothing externally."""

import logging
import os
import smtplib
from email.message import EmailMessage
from urllib.parse import urlsplit

import httpx

logger = logging.getLogger(__name__)


def link_origin() -> str:
    origin = os.environ.get("ACCOUNT_LINK_ORIGIN", "http://127.0.0.1:8000").rstrip("/")
    url = urlsplit(origin)
    if (
        not url.hostname or url.username is not None or url.path or url.query or url.fragment
        or (url.scheme != "https" and not (
            url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}
            and os.environ.get("MAIL_PROVIDER", "mailpit") == "mailpit"
        ))
    ):
        raise ValueError("Invalid ACCOUNT_LINK_ORIGIN")
    return origin


def send_mail(recipient: str, subject: str, body: str) -> None:
    provider = os.environ.get("MAIL_PROVIDER", "mailpit")
    sender = os.environ.get("MAIL_FROM", "Activity App <no-reply@activity-app.test>")
    if provider == "mailpit":
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = sender, recipient, subject
        message.set_content(body)
        with smtplib.SMTP(
            os.environ.get("MAILPIT_SMTP_HOST", "127.0.0.1"),
            int(os.environ.get("MAILPIT_SMTP_PORT", "1025")),
            timeout=5,
        ) as smtp:
            smtp.send_message(message)
    elif provider == "resend":
        key = os.environ.get("RESEND_API_KEY")
        if not key or "MAIL_FROM" not in os.environ or "ACCOUNT_LINK_ORIGIN" not in os.environ:
            raise ValueError("Resend configuration is incomplete")
        response = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {key}"},
            json={"from": sender, "to": [recipient], "subject": subject, "text": body},
            timeout=5,
            follow_redirects=False,
        )
        response.raise_for_status()
    else:
        raise ValueError("Unknown MAIL_PROVIDER")


def deliver_account_link(recipient: str, subject: str, action: str, token: str) -> None:
    try:
        # Fragments stay out of HTTP request URLs and proxy access logs.
        link = f"{link_origin()}/auth/email/action/{action}#{token}"
        body = f"{subject}\n\n{link}\n\nLink jest ważny 30 minut."
        if action == "verify":
            body += "\nJeśli to nie Ty rozpoczęłaś lub rozpocząłeś rejestrację w Activity App, zignoruj tę wiadomość."
        send_mail(recipient, subject, body)
    except (OSError, ValueError, httpx.HTTPError):
        logger.warning("Account email delivery failed", extra={"account_action": action})
