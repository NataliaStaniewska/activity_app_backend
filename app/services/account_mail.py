"""Transactional account mail. The default configuration sends nothing externally."""

from html import escape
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


def send_mail(recipient: str, subject: str, body: str, html: str | None = None) -> None:
    provider = os.environ.get("MAIL_PROVIDER", "mailpit")
    sender = os.environ.get("MAIL_FROM", "Activity App <no-reply@activity-app.test>")
    if provider == "mailpit":
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = sender, recipient, subject
        message.set_content(body)
        if html:
            message.add_alternative(html, subtype="html")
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
            json={"from": sender, "to": [recipient], "subject": subject, "text": body,
                  **({"html": html} if html else {})},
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
        if action in {"verify", "verify-existing"}:
            instruction = "Otwórz link i potwierdź adres e-mail. Następnie wróć do aplikacji."
            note = "Jeśli to nie Ty prosisz o potwierdzenie adresu, zignoruj tę wiadomość."
            body = f"Activity App · {subject}\n\n{instruction}\n\n{link}\n\nLink jest ważny 30 minut.\n{note}"
            html = (
                '<div lang="pl" style="background:#fff8f8;padding:24px 12px;font:16px/1.55 Arial;color:#604a50">'
                '<div style="background:white;max-width:480px;margin:auto;padding:28px;border-radius:20px">'
                '<strong style="color:#a44968">Activity App</strong>'
                f'<h1 style="font-size:24px;line-height:1.25">{escape(subject)}</h1>'
                f'<p>{instruction}</p><p style="margin:28px 0">'
                f'<a href="{escape(link)}" style="background:#a44968;color:white;padding:14px 20px;'
                'text-decoration:none;border-radius:14px;display:inline-block">Potwierdź adres e-mail</a></p>'
                '<p>Link jest ważny <strong>30 minut</strong>.</p>'
                f'<p style="font-size:14px">{note}</p></div></div>'
            )
            send_mail(recipient, subject, body, html)
        else:
            send_mail(recipient, subject, body)
    except (OSError, ValueError, httpx.HTTPError):
        logger.warning("Account email delivery failed", extra={"account_action": action})
