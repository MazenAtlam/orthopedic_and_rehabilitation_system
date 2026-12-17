"""Outgoing account email (C9 verification, C10 password reset).

Every message is written to ``MAIL_OUTBOX_DIR`` as an ``.eml`` file and kept in
a short in-memory list that the development mailbox endpoint shows. When
``SMTP_HOST`` is set, the message is also delivered over SMTP (STARTTLS by
default). SMTP credentials come only from the environment.
"""

from __future__ import annotations

import html
import logging
import smtplib
import ssl
from collections import deque
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path
from typing import Any

from flask import current_app

log = logging.getLogger(__name__)

_OUTBOX_KEY = "hcis_mail_outbox"
_OUTBOX_SIZE = 50


def _outbox() -> deque[dict[str, Any]]:
    store = current_app.extensions.get(_OUTBOX_KEY)
    if store is None:
        store = deque(maxlen=_OUTBOX_SIZE)
        current_app.extensions[_OUTBOX_KEY] = store
    return store


def recent_messages() -> list[dict[str, Any]]:
    """Newest first, for the development mailbox and the tests."""
    return list(reversed(_outbox()))


def button_email(
    *, heading: str, intro: str, button_label: str, link: str, footer: str
) -> tuple[str, str]:
    """Build matching HTML and plain-text bodies with one call-to-action button."""
    safe_link = html.escape(link, quote=True)
    body_html = f"""<!DOCTYPE html>
<html><body style="margin:0;padding:24px;background:#f1f5f9;font-family:Segoe
  UI,Arial,sans-serif;color:#0f172a">
  <table role="presentation" width="100%" style="max-width:520px;margin:0
    auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:12px">
    <tr><td style="padding:28px 32px">
      <p style="margin:0 0
        4px;font-size:12px;letter-spacing:.08em;
        text-transform:uppercase;color:#2563eb">OrthoRehab
        HCIS</p>
      <h1 style="margin:0 0 16px;font-size:20px">{html.escape(heading)}</h1>
      <p style="margin:0 0 24px;font-size:14px;line-height:1.6">{html.escape(intro)}</p>
      <a href="{safe_link}"
        style="display:inline-block;background:#2563eb;color:#ffffff;
        text-decoration:none;font-weight:600;font-size:14px;padding:12px
        22px;border-radius:8px">{html.escape(button_label)}</a>
      <p style="margin:24px 0
        0;font-size:12px;line-height:1.6;color:#64748b">{html.escape(footer)}</p>
      <p style="margin:12px 0
        0;font-size:11px;color:#94a3b8;word-break:break-all">If the button does not
        work, open this link: {safe_link}</p>
    </td></tr>
  </table>
</body></html>"""
    body_text = f"{heading}\n\n{intro}\n\n{button_label}: {link}\n\n{footer}\n"
    return body_html, body_text


def send_mail(
    *, to: str, subject: str, body_html: str, body_text: str, kind: str
) -> None:
    """Record the message in the outbox and, if configured, send it via SMTP.

    Delivery problems are logged and never raised: the API answers the same
    way whether or not the mail server accepted the message.
    """
    config = current_app.config
    message = EmailMessage()
    message["From"] = config["MAIL_FROM"]
    message["To"] = to
    message["Subject"] = subject
    message["Message-ID"] = make_msgid(domain="hcis.local")
    message.set_content(body_text)
    message.add_alternative(body_html, subtype="html")

    sent_at = datetime.now(timezone.utc)
    entry: dict[str, Any] = {
        "id": message["Message-ID"].strip("<>"),
        "kind": kind,
        "to": to,
        "subject": subject,
        "html": body_html,
        "text": body_text,
        "sent_at": sent_at.isoformat(),
        "delivered_via": "outbox",
    }

    outbox_dir = config.get("MAIL_OUTBOX_DIR")
    if outbox_dir:
        try:
            folder = Path(outbox_dir)
            folder.mkdir(parents=True, exist_ok=True)
            stamp = sent_at.strftime("%Y%m%dT%H%M%S%f")
            (folder / f"{stamp}-{kind}.eml").write_bytes(bytes(message))
        except OSError:
            log.exception("Could not write the outbox copy of a %s email.", kind)

    host = config.get("SMTP_HOST")
    if host:
        try:
            port = int(config.get("SMTP_PORT") or 587)
            if config.get("SMTP_SSL"):
                server: smtplib.SMTP = smtplib.SMTP_SSL(
                    host, port, timeout=15, context=ssl.create_default_context()
                )
            else:
                server = smtplib.SMTP(host, port, timeout=15)
            with server:
                if not config.get("SMTP_SSL") and config.get("SMTP_STARTTLS", True):
                    server.starttls(context=ssl.create_default_context())
                if config.get("SMTP_USER"):
                    server.login(config["SMTP_USER"], config.get("SMTP_PASSWORD") or "")
                server.send_message(message)
            entry["delivered_via"] = "smtp"
        except (OSError, smtplib.SMTPException):
            log.exception(
                "SMTP delivery of a %s email failed; kept in the outbox.", kind
            )
            entry["delivered_via"] = "outbox (smtp failed)"

    _outbox().append(entry)
