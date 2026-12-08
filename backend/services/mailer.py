"""E-mail delivery for outreach campaigns (Module 3, SRS D-05).

The original build deliberately refused to send (``501``) because no delivery
provider was configured.  This module adds the real delivery path.

Delivery modes (``EMAIL_DELIVERY_MODE``):

* ``disabled`` - the honest "not configured" path; every send is refused with a
  clear message and nothing is transmitted.
* ``smtp``     - real delivery through an SMTP relay (STARTTLS or implicit TLS),
  with optional authentication.  This is the production path.
* ``file``     - writes the RFC-822 message to ``EMAIL_OUTBOX_DIR`` as a
  ``.eml`` file.  This exercises the complete send path (MIME headers, body,
  message id, recording) without external credentials, for local verification.

The module never logs or returns the SMTP password.
"""
from __future__ import annotations

import smtplib
import ssl
import uuid
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path
from typing import Any

import re

from backend.config import Settings

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class EmailDeliveryError(Exception):
    """Raised when a message cannot be delivered. Carries a user-safe reason."""


def _from_address(settings: Settings) -> str:
    explicit = (settings.smtp_from or settings.smtp_username or "").strip()
    if explicit:
        return explicit
    # The file outbox is an offline verification transport with no relay; use a
    # well-formed placeholder so the written message is valid RFC-822.
    if settings.email_delivery_mode == "file":
        return "no-reply@salesgenie.local"
    return ""


def is_configured(settings: Settings) -> bool:
    """True when the selected mode has everything it needs to deliver."""
    mode = settings.email_delivery_mode
    if mode == "file":
        return True
    if mode == "smtp":
        return bool(settings.smtp_host.strip() and _from_address(settings))
    return False


def delivery_status(settings: Settings) -> dict[str, Any]:
    """Describe the delivery configuration without exposing secrets."""
    mode = settings.email_delivery_mode
    configured = is_configured(settings)
    if mode == "smtp" and not configured:
        reason = "SMTP_HOST and SMTP_FROM (or SMTP_USERNAME) are required for SMTP mode."
    elif mode == "disabled":
        reason = (
            "E-mail delivery is disabled. Set EMAIL_DELIVERY_MODE=smtp with SMTP_* "
            "settings to enable real delivery."
        )
    else:
        reason = ""
    return {
        "mode": mode,
        "configured": configured,
        "from_address": _from_address(settings),
        "smtp_host": settings.smtp_host,
        "smtp_port": settings.smtp_port,
        "use_tls": settings.smtp_use_tls,
        "use_ssl": settings.smtp_use_ssl,
        "reason": reason,
    }


def _build_message(
    settings: Settings, to: str, subject: str, body: str, reply_to: str | None
) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = formataddr(
        (settings.smtp_from_name or "SalesGenie AI", _from_address(settings))
    )
    message["To"] = to
    if reply_to:
        message["Reply-To"] = reply_to
    message["Date"] = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S %z")
    message["Message-ID"] = make_msgid(domain="salesgenie.local")
    message.set_content(body)
    return message


def _deliver_smtp(settings: Settings, message: EmailMessage) -> None:
    host = settings.smtp_host.strip()
    if not host:
        raise EmailDeliveryError("SMTP_HOST is not set.")
    password = settings.smtp_password
    try:
        if settings.smtp_use_ssl:
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(
                host, settings.smtp_port, timeout=settings.smtp_timeout_seconds,
                context=context,
            ) as server:
                server.ehlo()
                if settings.smtp_username:
                    server.login(settings.smtp_username, password)
                server.send_message(message)
        else:
            with smtplib.SMTP(
                host, settings.smtp_port, timeout=settings.smtp_timeout_seconds
            ) as server:
                server.ehlo()
                if settings.smtp_use_tls:
                    context = ssl.create_default_context()
                    server.starttls(context=context)
                    server.ehlo()
                if settings.smtp_username:
                    server.login(settings.smtp_username, password)
                server.send_message(message)
    except smtplib.SMTPAuthenticationError as exc:
        raise EmailDeliveryError(
            "The SMTP server rejected the credentials. Check SMTP_USERNAME and SMTP_PASSWORD."
        ) from exc
    except (smtplib.SMTPException, OSError) as exc:
        raise EmailDeliveryError(f"SMTP delivery failed: {exc}") from exc


def _deliver_file(settings: Settings, message: EmailMessage) -> str:
    outbox = Path(settings.email_outbox_dir).expanduser()
    try:
        outbox.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        path = outbox / f"{stamp}-{uuid.uuid4().hex[:8]}.eml"
        path.write_bytes(message.as_bytes())
    except OSError as exc:
        raise EmailDeliveryError(f"Could not write the message to the outbox: {exc}") from exc
    return str(path)


def send_email(
    settings: Settings,
    *,
    to: str,
    subject: str,
    body: str,
    reply_to: str | None = None,
) -> dict[str, Any]:
    """Deliver one message and return a user-safe delivery record.

    Raises :class:`EmailDeliveryError` when the address is invalid, delivery is
    disabled, or the relay rejects the message.
    """
    recipient = (to or "").strip()
    if not _EMAIL_RE.match(recipient):
        raise EmailDeliveryError(f"'{recipient}' is not a valid e-mail address.")
    if not (subject or "").strip():
        raise EmailDeliveryError("The message subject cannot be empty.")
    if not (body or "").strip():
        raise EmailDeliveryError("The message body cannot be empty.")
    if not is_configured(settings):
        raise EmailDeliveryError(delivery_status(settings)["reason"])

    message = _build_message(settings, recipient, subject, body, reply_to)
    message_id = str(message["Message-ID"])

    if settings.email_delivery_mode == "file":
        location = _deliver_file(settings, message)
        return {
            "mode": "file",
            "provider": "file-outbox",
            "message_id": message_id,
            "recipient": recipient,
            "location": location,
            "sent_at": datetime.now(timezone.utc).isoformat(),
        }

    _deliver_smtp(settings, message)
    return {
        "mode": "smtp",
        "provider": "smtp",
        "message_id": message_id,
        "recipient": recipient,
        "location": settings.smtp_host,
        "sent_at": datetime.now(timezone.utc).isoformat(),
    }
