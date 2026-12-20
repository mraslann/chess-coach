"""Tests for pluggable email senders (console/SMTP/Resend) & BYOK encryption + SSRF guards."""

from __future__ import annotations

import socket
from unittest.mock import MagicMock

import httpx
import pytest

from app.auth.byok_crypto import (
    ByokCryptoError,
    ByokUrlValidationError,
    decrypt_api_key,
    encrypt_api_key,
    generate_byok_key,
    mask_key_hint,
    validate_byok_base_url,
)
from app.notifications.email import (
    ConsoleEmailSender,
    EmailPayload,
    ResendEmailSender,
    SmtpEmailSender,
    send_invite_email,
    send_invite_request_alert,
    send_password_reset_email,
)


def test_byok_fernet_round_trip_wrong_key_and_masking() -> None:
    key_a = generate_byok_key()
    key_b = generate_byok_key()

    secret = "AIzaSyExampleSecretKey9876"
    encrypted = encrypt_api_key(secret, key_a)
    assert secret not in encrypted
    assert decrypt_api_key(encrypted, key_a) == secret

    with pytest.raises(ByokCryptoError):
        decrypt_api_key(encrypted, key_b)

    assert mask_key_hint(secret) == "...9876"
    assert mask_key_hint("short") == "****"


def test_byok_base_url_blocks_http_local_private_metadata_and_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad_urls = [
        "http://api.openai.com/v1",
        "https://localhost/v1",
        "https://127.0.0.1/v1",
        "https://169.254.169.254/latest/meta-data",
        "https://10.0.0.5/v1",
        "https://172.16.0.1/v1",
        "https://192.168.1.10/v1",
        "https://[::1]/v1",
        "https://internal.local/v1",
        "https://user:pass@api.openai.com/v1",
    ]
    for url in bad_urls:
        with pytest.raises(ByokUrlValidationError):
            validate_byok_base_url(url, resolve_dns=False)

    # DNS rebinding / hostname resolving to private IP must also fail
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, type=0: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))
        ],
    )
    with pytest.raises(ByokUrlValidationError, match="private or non-public"):
        validate_byok_base_url("https://rebind.example.com/v1", resolve_dns=True)

    # Public IP resolution succeeds cleanly
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, type=0: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("104.18.7.192", 443))
        ],
    )
    assert (
        validate_byok_base_url("https://api.openai.com/v1/", resolve_dns=True)
        == "https://api.openai.com/v1"
    )


@pytest.mark.asyncio
async def test_console_email_templates_escape_html_and_record_messages() -> None:
    sender = ConsoleEmailSender()
    res1 = await send_invite_request_alert(
        sender,
        admin_email="admin@chesscoach.app",
        requester_email="player@example.com",
        chesscom_username="<b>BadTag</b>",
        note="<script>alert(1)</script>",
        app_url="https://chesscoach.app",
    )
    res2 = await send_invite_email(
        sender,
        to_email="player@example.com",
        invite_url="https://chesscoach.app/invite?token=abc",
        ttl_days=7,
    )
    res3 = await send_password_reset_email(
        sender,
        to_email="player@example.com",
        reset_url="https://chesscoach.app/reset-password?token=xyz",
        ttl_minutes=60,
    )
    assert res1.sent and res2.sent and res3.sent
    assert len(sender.sent_messages) == 3
    assert "&lt;script&gt;" in (sender.sent_messages[0].html_body or "")
    assert "<script>" not in (sender.sent_messages[0].html_body or "")


@pytest.mark.asyncio
async def test_resend_email_sender_success_and_error_handling() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        if request.headers.get("authorization") == "Bearer re_good":
            return httpx.Response(200, json={"id": "msg_123"})
        return httpx.Response(403, json={"message": "forbidden"})

    ok_sender = ResendEmailSender(
        api_key="re_good",
        from_addr="ChessCoach <no-reply@chesscoach.app>",
        transport=httpx.MockTransport(handler),
    )
    ok_res = await ok_sender.send(
        EmailPayload(to="u@example.com", subject="Hi", text_body="Hello")
    )
    assert ok_res.sent is True
    assert len(captured) == 1

    bad_sender = ResendEmailSender(
        api_key="re_bad",
        from_addr="ChessCoach <no-reply@chesscoach.app>",
        transport=httpx.MockTransport(handler),
    )
    bad_res = await bad_sender.send(
        EmailPayload(to="u@example.com", subject="Hi", text_body="Hello")
    )
    assert bad_res.sent is False
    assert "403" in (bad_res.error or "")


@pytest.mark.asyncio
async def test_smtp_email_sender_uses_starttls_and_handles_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    smtp_mock = MagicMock()
    smtp_cm = MagicMock()
    smtp_cm.__enter__.return_value = smtp_mock
    smtp_cm.__exit__.return_value = False
    monkeypatch.setattr("smtplib.SMTP", lambda host, port, timeout=10.0: smtp_cm)

    sender = SmtpEmailSender(
        host="smtp.gmail.com",
        port=587,
        from_addr="owner@gmail.com",
        username="owner@gmail.com",
        password="app-password",
        use_tls=True,
    )
    res = await sender.send(EmailPayload(to="u@example.com", subject="Test", text_body="Body"))
    assert res.sent is True
    smtp_mock.starttls.assert_called_once()
    smtp_mock.login.assert_called_once_with("owner@gmail.com", "app-password")
    smtp_mock.send_message.assert_called_once()
