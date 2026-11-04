"""Transactional email: Resend when configured, otherwise logged to the console (dev)."""

import html
import logging

import httpx

from app.config import get_settings

log = logging.getLogger("vfj.email")


def send(to: str, subject: str, text: str, link: str | None = None) -> None:
    s = get_settings()
    if not s.resend_api_key:
        log.warning("EMAIL (dev, not sent) to=%s subject=%s link=%s", to, subject, link)
        return
    body = f"<p>{html.escape(text)}</p>" + (f'<p><a href="{html.escape(link)}">{html.escape(link)}</a></p>' if link else "")
    r = httpx.post("https://api.resend.com/emails", timeout=10,
                   headers={"Authorization": f"Bearer {s.resend_api_key}"},
                   json={"from": s.email_from, "to": [to], "subject": subject, "html": body,
                         "text": f"{text}\n\n{link or ''}"})
    if r.status_code >= 300:
        log.error("resend failed %s", r.status_code)
