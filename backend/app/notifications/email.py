"""Pluggable email delivery (console | smtp STARTTLS | Resend HTTPS) for Spec 011."""

from __future__ import annotations

import asyncio
import html
import logging
import smtplib
import ssl
from collections import deque
from dataclasses import dataclass
from email.message import EmailMessage as MimeEmailMessage
from typing import Protocol

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

_EMAIL_TIMEOUT_SEC = 10.0
_RESEND_API_URL = "https://api.resend.com/emails"


@dataclass(frozen=True)
class EmailPayload:
    to: str
    subject: str
    text_body: str
    html_body: str | None = None


@dataclass(frozen=True)
class EmailSendResult:
    sent: bool
    provider: str
    error: str | None = None


class EmailSender(Protocol):
    provider_name: str

    async def send(self, payload: EmailPayload) -> EmailSendResult: ...


class ConsoleEmailSender:
    """Dev/test sender that logs outbound emails cleanly and records recent sends in memory."""

    provider_name = "console"

    def __init__(self, *, max_history: int = 100) -> None:
        self._history: deque[EmailPayload] = deque(maxlen=max_history)

    @property
    def sent_messages(self) -> list[EmailPayload]:
        return list(self._history)

    async def send(self, payload: EmailPayload) -> EmailSendResult:
        self._history.append(payload)
        logger.info(
            "[ConsoleEmail] to=%s subject=%r\n%s",
            payload.to,
            payload.subject,
            payload.text_body,
        )
        return EmailSendResult(sent=True, provider=self.provider_name)


class SmtpEmailSender:
    """Standard-library SMTP + STARTTLS sender (works out of the box with Gmail App Passwords)."""

    provider_name = "smtp"

    def __init__(
        self,
        *,
        host: str,
        port: int,
        from_addr: str,
        username: str | None = None,
        password: str | None = None,
        use_tls: bool = True,
        timeout_sec: float = _EMAIL_TIMEOUT_SEC,
    ) -> None:
        self._host = host.strip()
        self._port = int(port)
        self._from_addr = from_addr.strip()
        self._username = (username or "").strip() or None
        self._password = password or None
        self._use_tls = use_tls
        self._timeout_sec = timeout_sec

    def _send_sync(self, payload: EmailPayload) -> None:
        msg = MimeEmailMessage()
        msg["From"] = self._from_addr
        msg["To"] = payload.to
        msg["Subject"] = payload.subject
        msg.set_content(payload.text_body)
        if payload.html_body:
            msg.add_alternative(payload.html_body, subtype="html")

        with smtplib.SMTP(self._host, self._port, timeout=self._timeout_sec) as server:
            server.ehlo()
            if self._use_tls:
                server.starttls(context=ssl.create_default_context())
                server.ehlo()
            if self._username and self._password:
                server.login(self._username, self._password)
            server.send_message(msg)

    async def send(self, payload: EmailPayload) -> EmailSendResult:
        if not self._host:
            return EmailSendResult(
                sent=False,
                provider=self.provider_name,
                error="SMTP_HOST is not configured.",
            )
        try:
            await asyncio.to_thread(self._send_sync, payload)
            return EmailSendResult(sent=True, provider=self.provider_name)
        except Exception as exc:
            logger.warning("SMTP email delivery failed for %s: %s", payload.to, exc)
            return EmailSendResult(
                sent=False,
                provider=self.provider_name,
                error="Email delivery failed via SMTP.",
            )


class ResendEmailSender:
    """HTTPS transactional email sender using the Resend REST API (zero extra dependencies)."""

    provider_name = "resend"

    def __init__(
        self,
        *,
        api_key: str,
        from_addr: str,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout_sec: float = _EMAIL_TIMEOUT_SEC,
    ) -> None:
        self._api_key = api_key.strip()
        self._from_addr = from_addr.strip()
        self._transport = transport
        self._timeout_sec = timeout_sec

    async def send(self, payload: EmailPayload) -> EmailSendResult:
        if not self._api_key:
            return EmailSendResult(
                sent=False,
                provider=self.provider_name,
                error="RESEND_API_KEY is not configured.",
            )
        body: dict[str, object] = {
            "from": self._from_addr,
            "to": [payload.to],
            "subject": payload.subject,
            "text": payload.text_body,
        }
        if payload.html_body:
            body["html"] = payload.html_body
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        try:
            async with httpx.AsyncClient(
                transport=self._transport,
                timeout=self._timeout_sec,
                follow_redirects=False,
            ) as client:
                resp = await client.post(_RESEND_API_URL, json=body, headers=headers)
            if 200 <= resp.status_code < 300:
                return EmailSendResult(sent=True, provider=self.provider_name)
            logger.warning("Resend returned HTTP %s for %s", resp.status_code, payload.to)
            return EmailSendResult(
                sent=False,
                provider=self.provider_name,
                error=f"Resend returned HTTP {resp.status_code}.",
            )
        except Exception as exc:
            logger.warning("Resend email delivery failed for %s: %s", payload.to, exc)
            return EmailSendResult(
                sent=False,
                provider=self.provider_name,
                error="Email delivery failed via Resend.",
            )


def build_email_sender(settings: Settings) -> EmailSender:
    """Construct the configured EmailSender from application settings."""
    if settings.email_provider == "smtp":
        return SmtpEmailSender(
            host=settings.smtp_host or "",
            port=settings.smtp_port,
            from_addr=settings.email_from,
            username=settings.smtp_username,
            password=settings.smtp_password,
            use_tls=settings.smtp_use_tls,
        )
    if settings.email_provider == "resend":
        return ResendEmailSender(
            api_key=settings.resend_api_key or "",
            from_addr=settings.email_from,
        )
    return ConsoleEmailSender()


def _wrap_html_card(title: str, body_html: str) -> str:
    return (
        "<!doctype html><html><body style=\"margin:0;padding:24px;background:#121110;"
        "color:#EFECE6;font-family:system-ui,-apple-system,sans-serif;\">"
        "<div style=\"max-width:520px;margin:0 auto;padding:24px;background:#1A1916;"
        "border:1px solid #2C2924;border-radius:6px;\">"
        f"<h2 style=\"margin:0 0 12px;color:#EFECE6;font-size:20px;\">{html.escape(title)}</h2>"
        f"{body_html}"
        "<p style=\"margin:24px 0 0;font-size:12px;color:#8E887E;\">"
        "Chess Study Room · Independent chess analysis &amp; training workbench."
        "</p></div></body></html>"
    )


async def send_invite_request_alert(
    sender: EmailSender,
    *,
    admin_email: str,
    requester_email: str,
    chesscom_username: str | None,
    note: str | None,
    app_url: str,
) -> EmailSendResult:
    handle_line = f"Chess.com username: {chesscom_username}" if chesscom_username else ""
    note_line = f"Note: {note}" if note else ""
    details_text = "\n".join(
        line for line in [f"Email: {requester_email}", handle_line, note_line] if line
    )
    text_body = (
        "Someone requested an invite to Chess Study Room:\n\n"
        f"{details_text}\n\n"
        f"Review and approve in your Admin Console: {app_url}\n"
    )
    extra_html = ""
    if chesscom_username:
        extra_html += (
            f"<p style=\"margin:6px 0;color:#D6D0C4;\"><strong>Chess.com:</strong> "
            f"{html.escape(chesscom_username)}</p>"
        )
    if note:
        extra_html += (
            f"<p style=\"margin:6px 0;color:#D6D0C4;\"><strong>Note:</strong> "
            f"{html.escape(note)}</p>"
        )
    body_html = (
        "<p style=\"margin:0 0 12px;color:#A8A196;\">New beta invite request:</p>"
        f"<p style=\"margin:6px 0;color:#EFECE6;\"><strong>Email:</strong> "
        f"{html.escape(requester_email)}</p>"
        f"{extra_html}"
        f"<p style=\"margin:18px 0 0;\"><a href=\"{html.escape(app_url, quote=True)}\" "
        "style=\"display:inline-block;padding:10px 16px;background:#C89B54;color:#121110;"
        "font-weight:700;text-decoration:none;border-radius:4px;\">"
        "Open Chess Study Room Admin</a></p>"
    )
    return await sender.send(
        EmailPayload(
            to=admin_email,
            subject=f"Chess Study Room invite request: {requester_email}",
            text_body=text_body,
            html_body=_wrap_html_card("New Chess Study Room Invite Request", body_html),
        )
    )


async def send_invite_email(
    sender: EmailSender,
    *,
    to_email: str,
    invite_url: str,
    ttl_days: int,
) -> EmailSendResult:
    text_body = (
        "You've been invited to join the Chess Study Room beta!\n\n"
        f"Create your account using this single-use link (valid for {ttl_days} days):\n"
        f"{invite_url}\n"
    )
    body_html = (
        "<p style=\"margin:0 0 14px;color:#D6D0C4;\">"
        "You&apos;ve been invited to join the Chess Study Room beta.</p>"
        f"<p style=\"margin:16px 0;\"><a href=\"{html.escape(invite_url, quote=True)}\" "
        "style=\"display:inline-block;padding:10px 18px;background:#C89B54;color:#121110;"
        "font-weight:700;text-decoration:none;border-radius:4px;\">Accept Invite</a></p>"
        f"<p style=\"margin:12px 0 0;font-size:12px;color:#8E887E;\">"
        f"This single-use link expires in {ttl_days} days.</p>"
    )
    return await sender.send(
        EmailPayload(
            to=to_email,
            subject="Your Chess Study Room invite is ready",
            text_body=text_body,
            html_body=_wrap_html_card("Welcome to Chess Study Room", body_html),
        )
    )


async def send_password_reset_email(
    sender: EmailSender,
    *,
    to_email: str,
    reset_url: str,
    ttl_minutes: int,
) -> EmailSendResult:
    text_body = (
        "A password reset was requested for your Chess Study Room account.\n\n"
        f"Set a new password using this single-use link (valid for {ttl_minutes} minutes):\n"
        f"{reset_url}\n\n"
        "If you did not request this, you can safely ignore this email.\n"
    )
    body_html = (
        "<p style=\"margin:0 0 14px;color:#D6D0C4;\">"
        "A password reset was requested for your Chess Study Room account.</p>"
        f"<p style=\"margin:16px 0;\"><a href=\"{html.escape(reset_url, quote=True)}\" "
        "style=\"display:inline-block;padding:10px 18px;background:#C89B54;color:#121110;"
        "font-weight:700;text-decoration:none;border-radius:4px;\">Reset Password</a></p>"
        f"<p style=\"margin:12px 0 0;font-size:12px;color:#8E887E;\">"
        f"This single-use link expires in {ttl_minutes} minutes. "
        "If you didn&apos;t request this, you can ignore this email.</p>"
    )
    return await sender.send(
        EmailPayload(
            to=to_email,
            subject="Reset your Chess Study Room password",
            text_body=text_body,
            html_body=_wrap_html_card("Reset Your Password", body_html),
        )
    )
