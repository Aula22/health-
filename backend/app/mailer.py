"""Sending the two kinds of e-mail the site needs: "verify your address" and "reset your password".

Nothing is sent unless GA_SMTP_HOST and GA_SMTP_FROM are set. Message bodies carry a one-time link whose secret sits
after the # (so it is never sent to a server in a URL, a log or a Referer header).
"""
from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

from .config import Settings

log = logging.getLogger("ga.mail")


def link(settings: Settings, page: str, token: str) -> str:
    base = settings.public_base_url.rstrip("/")
    return f"{base}/{page}#token={token}"


def send(settings: Settings, to: str, subject: str, body: str) -> bool:
    """True if the message was handed to the mail server. Never raises; logs no address and no token."""
    if not settings.email_enabled:
        return False
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = settings.smtp_from, to, subject
    message.set_content(body)
    try:
        if settings.smtp_security == "ssl":
            server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
        with server:
            if settings.smtp_security == "starttls":
                server.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(message)
        return True
    except (OSError, smtplib.SMTPException) as error:
        log.warning("e-mail could not be sent (%s)", type(error).__name__)
        return False


def send_verification(settings: Settings, to: str, token: str) -> bool:
    return send(settings, to, "Confirm your email address for Global Awareness",
                "Someone (hopefully you) created a Global Awareness account with this address.\n\n"
                f"Confirm it here:\n{link(settings, 'verify.html', token)}\n\n"
                "The link works once and expires in 24 hours. If this was not you, ignore this message: "
                "the account stays unusable until the address is confirmed.\n")


def send_reset(settings: Settings, to: str, token: str) -> bool:
    return send(settings, to, "Reset your Global Awareness password",
                "Someone asked to reset the password of the Global Awareness account for this address.\n\n"
                f"Choose a new password here:\n{link(settings, 'reset.html', token)}\n\n"
                "The link works once and expires in one hour. If you did not ask for this, ignore this message "
                "and your password stays as it is.\n")
