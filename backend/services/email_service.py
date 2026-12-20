"""Transactional email abstraction, bilingual OTP templates, and delivery backends."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from email.message import EmailMessage as MimeEmailMessage
import html
import logging
import smtplib
import threading
from typing import Literal, Protocol

from fastapi import status
import httpx

from backend.core.config import Settings
from backend.core.errors import AppError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RenderedEmail:
    """Rendered transactional email ready for transport."""

    to_email: str
    subject: str
    text_body: str
    html_body: str


class EmailBackend(Protocol):
    """Transport abstraction for sending rendered transactional emails."""

    async def send(self, message: RenderedEmail) -> None: ...


class MemoryEmailBackend:
    """In-memory email capture backend for deterministic tests (never active in production)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sent: list[RenderedEmail] = []

    async def send(self, message: RenderedEmail) -> None:
        with self._lock:
            self._sent.append(message)

    def clear(self) -> None:
        with self._lock:
            self._sent.clear()

    def messages(self) -> list[RenderedEmail]:
        with self._lock:
            return list(self._sent)


class SmtpEmailBackend:
    """SMTP email transport using Python standard library over a worker thread."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _send_sync(self, message: RenderedEmail) -> None:
        host = (self._settings.smtp_host or "").strip()
        if not host:
            raise AppError(
                code="EMAIL_DELIVERY_UNAVAILABLE",
                message="Email delivery is not configured.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        mime = MimeEmailMessage()
        mime["Subject"] = message.subject
        mime["From"] = f"{self._settings.email_from_name} <{self._settings.email_from_address}>"
        mime["To"] = message.to_email
        mime.set_content(message.text_body)
        mime.add_alternative(message.html_body, subtype="html")

        with smtplib.SMTP(host, self._settings.smtp_port, timeout=15) as client:
            client.ehlo()
            if self._settings.smtp_use_tls:
                client.starttls()
                client.ehlo()
            if self._settings.smtp_username and self._settings.smtp_password:
                client.login(
                    self._settings.smtp_username,
                    self._settings.smtp_password.get_secret_value(),
                )
            client.send_message(mime)

    async def send(self, message: RenderedEmail) -> None:
        try:
            await asyncio.to_thread(self._send_sync, message)
        except AppError:
            raise
        except Exception as exc:
            logger.warning("SMTP delivery failed: %s", type(exc).__name__)
            raise AppError(
                code="EMAIL_DELIVERY_UNAVAILABLE",
                message="Unable to deliver the verification email right now. Try again shortly.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc


class ResendEmailBackend:
    """HTTPS Resend API transport."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def send(self, message: RenderedEmail) -> None:
        api_key = (
            self._settings.resend_api_key.get_secret_value().strip()
            if self._settings.resend_api_key
            else ""
        )
        if not api_key:
            raise AppError(
                code="EMAIL_DELIVERY_UNAVAILABLE",
                message="Email delivery is not configured.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    "https://api.resend.com/emails",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "from": f"{self._settings.email_from_name} <{self._settings.email_from_address}>",
                        "to": [message.to_email],
                        "subject": message.subject,
                        "text": message.text_body,
                        "html": message.html_body,
                    },
                )
                if resp.status_code >= 400:
                    logger.warning("Resend API returned HTTP %s", resp.status_code)
                    raise AppError(
                        code="EMAIL_DELIVERY_UNAVAILABLE",
                        message="Unable to deliver the verification email right now. Try again shortly.",
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    )
        except AppError:
            raise
        except Exception as exc:
            logger.warning("Resend delivery failed: %s", type(exc).__name__)
            raise AppError(
                code="EMAIL_DELIVERY_UNAVAILABLE",
                message="Unable to deliver the verification email right now. Try again shortly.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc


def render_2fa_code_email(
    *,
    to_email: str,
    recipient_name: str,
    code: str,
    purpose: Literal["login", "enable", "disable"],
    expires_minutes: int,
    language: str,
) -> RenderedEmail:
    """Render an EN/HI 2-Step Verification OTP email with clear security warnings."""
    safe_name = html.escape(recipient_name.strip() or "Learner")
    safe_code = html.escape(code)

    if language == "hi":
        purpose_map = {
            "login": ("AxiomArc साइन-इन सत्यापन कोड", "आपके AxiomArc खाते में साइन इन करने के लिए"),
            "enable": ("दो-चरणीय सत्यापन सक्षम करें", "आपके AxiomArc खाते में ईमेल 2-चरणीय सत्यापन सक्षम करने के लिए"),
            "disable": ("दो-चरणीय सत्यापन बंद करें", "आपके AxiomArc खाते में ईमेल 2-चरणीय सत्यापन बंद करने के लिए"),
        }
        subject_prefix, action_phrase = purpose_map[purpose]
        subject = f"{subject_prefix}: {code}"
        text_body = (
            f"नमस्ते {recipient_name.strip() or 'उपयोगकर्ता'},\n\n"
            f"{action_phrase} आपका सत्यापन कोड है:\n\n"
            f"  {code}\n\n"
            f"यह कोड {expires_minutes} मिनट में समाप्त हो जाएगा।\n"
            "यदि आपने यह अनुरोध नहीं किया है, तो इस ईमेल को अनदेखा करें और अपना पासवर्ड तुरंत बदलें।\n"
            "सुरक्षा सूचना: यह कोड किसी के साथ साझा न करें।\n"
        )
        heading = "ईमेल सत्यापन कोड"
        intro = f"{action_phrase}, नीचे दिया गया 6-अंकीय कोड दर्ज करें:"
        expiry_line = f"यह कोड <strong>{expires_minutes} मिनट</strong> में समाप्त हो जाएगा।"
        warning = "यदि आपने यह अनुरोध नहीं किया है, तो इस ईमेल को अनदेखा करें। किसी के साथ यह कोड साझा न करें।"
    else:
        purpose_map = {
            "login": ("AxiomArc sign-in verification code", "sign in to your AxiomArc account"),
            "enable": ("Confirm AxiomArc 2-step verification", "enable email 2-step verification on your AxiomArc account"),
            "disable": ("Disable AxiomArc 2-step verification", "turn off email 2-step verification on your AxiomArc account"),
        }
        subject_prefix, action_phrase = purpose_map[purpose]
        subject = f"{subject_prefix}: {code}"
        text_body = (
            f"Hello {recipient_name.strip() or 'Learner'},\n\n"
            f"Use this verification code to {action_phrase}:\n\n"
            f"  {code}\n\n"
            f"This code expires in {expires_minutes} minutes.\n"
            "If you did not request this code, you can ignore this email and consider updating your password.\n"
            "Security notice: Never share this code with anyone.\n"
        )
        heading = "Email verification code"
        intro = f"Use this 6-digit code to {html.escape(action_phrase)}:"
        expiry_line = f"This code expires in <strong>{expires_minutes} minutes</strong>."
        warning = "If you did not request this, safely ignore this message. Never share your verification code with anyone."

    html_body = (
        "<!doctype html><html><body style=\"font-family:Inter,Segoe UI,Arial,sans-serif;background:#f4f7fb;color:#0f172a;padding:24px;\">"
        "<div style=\"max-width:480px;margin:0 auto;background:#ffffff;border-radius:16px;padding:28px;border:1px solid #e2e8f0;\">"
        f"<p style=\"margin:0 0 8px;font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#1d4ed8;font-weight:700;\">AxiomArc Security</p>"
        f"<h1 style=\"margin:0 0 12px;font-size:20px;color:#0f172a;\">{heading}</h1>"
        f"<p style=\"margin:0 0 16px;font-size:14px;line-height:1.5;color:#334155;\">Hi {safe_name},</p>"
        f"<p style=\"margin:0 0 18px;font-size:14px;line-height:1.5;color:#334155;\">{intro}</p>"
        f"<div style=\"margin:0 0 18px;padding:16px;border-radius:12px;background:#eef2ff;text-align:center;font-size:28px;font-weight:700;letter-spacing:8px;color:#1e3a8a;font-family:monospace;\">{safe_code}</div>"
        f"<p style=\"margin:0 0 12px;font-size:13px;color:#475569;\">{expiry_line}</p>"
        f"<p style=\"margin:0;font-size:12px;line-height:1.5;color:#64748b;\">{warning}</p>"
        "</div></body></html>"
    )
    return RenderedEmail(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )


class EmailService:
    """High-level email service selecting the configured backend honestly."""

    def __init__(self, settings: Settings, backend: EmailBackend | None = None) -> None:
        self._settings = settings
        if backend is not None:
            self._backend = backend
        elif settings.email_provider == "memory" and settings.app_env != "production":
            self._backend = MemoryEmailBackend()
        elif settings.email_provider == "smtp":
            self._backend = SmtpEmailBackend(settings)
        elif settings.email_provider == "resend":
            self._backend = ResendEmailBackend(settings)
        else:
            self._backend = None

    def is_configured(self) -> bool:
        return self._backend is not None

    @property
    def backend(self) -> EmailBackend | None:
        return self._backend

    async def send_2fa_code(
        self,
        *,
        to_email: str,
        recipient_name: str,
        code: str,
        purpose: Literal["login", "enable", "disable"],
        expires_minutes: int,
        language: str,
    ) -> None:
        if self._backend is None:
            raise AppError(
                code="EMAIL_DELIVERY_UNAVAILABLE",
                message="Email delivery is not configured on this server.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        rendered = render_2fa_code_email(
            to_email=to_email,
            recipient_name=recipient_name,
            code=code,
            purpose=purpose,
            expires_minutes=expires_minutes,
            language=language,
        )
        await self._backend.send(rendered)
