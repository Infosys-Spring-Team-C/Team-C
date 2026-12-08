"""Unit tests for the e-mail delivery service (Module 3, SRS D-05)."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from backend.config import get_settings
from backend.services import mailer


def _settings(**overrides):
    return replace(get_settings(), **overrides)


def test_disabled_mode_is_not_configured_and_leaks_no_secret():
    settings = _settings(
        email_delivery_mode="disabled", smtp_password="super-secret-value"
    )
    status = mailer.delivery_status(settings)
    assert status["configured"] is False
    assert "super-secret-value" not in str(status)

    with pytest.raises(mailer.EmailDeliveryError):
        mailer.send_email(settings, to="dana@acme.test", subject="Hi", body="Hello")


def test_file_mode_writes_a_valid_rfc822_message(tmp_path):
    settings = _settings(
        email_delivery_mode="file",
        email_outbox_dir=str(tmp_path),
        smtp_from="sales@example.test",
        smtp_from_name="SalesGenie AI",
    )
    assert mailer.delivery_status(settings)["configured"] is True

    result = mailer.send_email(
        settings,
        to="dana@acme.test",
        subject="Hello there",
        body="Line one.\nLine two.",
    )

    assert result["mode"] == "file"
    assert result["provider"] == "file-outbox"
    assert result["recipient"] == "dana@acme.test"
    assert result["message_id"].startswith("<")

    path = Path(result["location"])
    assert path.exists() and path.suffix == ".eml"
    raw = path.read_bytes()
    assert b"Subject: Hello there" in raw
    assert b"To: dana@acme.test" in raw
    assert b"From: SalesGenie AI <sales@example.test>" in raw
    assert b"Message-ID:" in raw
    assert b"Line one." in raw


@pytest.mark.parametrize("to", ["", "not-an-email", "a@b"])
def test_invalid_recipient_is_rejected(tmp_path, to):
    settings = _settings(email_delivery_mode="file", email_outbox_dir=str(tmp_path))
    with pytest.raises(mailer.EmailDeliveryError):
        mailer.send_email(settings, to=to, subject="Hi", body="Hello")


def test_empty_subject_or_body_is_rejected(tmp_path):
    settings = _settings(email_delivery_mode="file", email_outbox_dir=str(tmp_path))
    with pytest.raises(mailer.EmailDeliveryError):
        mailer.send_email(settings, to="dana@acme.test", subject=" ", body="Hello")
    with pytest.raises(mailer.EmailDeliveryError):
        mailer.send_email(settings, to="dana@acme.test", subject="Hi", body="   ")


def test_smtp_connection_failure_is_reported_as_delivery_error():
    settings = _settings(
        email_delivery_mode="smtp",
        smtp_host="127.0.0.1",
        smtp_port=1,
        smtp_from="sales@example.test",
        smtp_use_tls=False,
        smtp_use_ssl=False,
        smtp_timeout_seconds=1.0,
    )
    assert mailer.delivery_status(settings)["configured"] is True
    with pytest.raises(mailer.EmailDeliveryError):
        mailer.send_email(
            settings, to="dana@acme.test", subject="Hi", body="Hello"
        )


def test_smtp_mode_without_host_is_not_configured():
    settings = _settings(
        email_delivery_mode="smtp", smtp_host="", smtp_from="sales@example.test"
    )
    status = mailer.delivery_status(settings)
    assert status["configured"] is False
    assert "SMTP_HOST" in status["reason"]
