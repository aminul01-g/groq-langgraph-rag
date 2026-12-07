"""Outbound webhooks: HMAC-signed delivery with recorded attempts."""

from __future__ import annotations

import hashlib
import hmac
import json

import httpx
from sqlalchemy.orm import Session

from rag_studio.models import Webhook, WebhookDelivery
from rag_studio.security import decrypt_secret


def dispatch_event(
    db: Session, settings, *, workspace_id: str, event: str, payload: dict
) -> list[WebhookDelivery]:
    hooks = (
        db.query(Webhook)
        .filter(Webhook.workspace_id == workspace_id, Webhook.active.is_(True))
        .all()
    )
    deliveries: list[WebhookDelivery] = []
    for hook in hooks:
        events = hook.events or []
        if events and event not in events and "*" not in events:
            continue
        delivery = WebhookDelivery(
            webhook_id=hook.id, event=event, payload=payload, status="pending"
        )
        db.add(delivery)
        db.flush()
        deliver(db, settings, hook, delivery)
        deliveries.append(delivery)
    return deliveries


def deliver(db: Session, settings, hook: Webhook, delivery: WebhookDelivery) -> WebhookDelivery:
    body = json.dumps(
        {"event": delivery.event, "delivery_id": delivery.id, "data": delivery.payload},
        separators=(",", ":"),
    ).encode()
    headers = {"Content-Type": "application/json"}
    if hook.encrypted_secret:
        secret = decrypt_secret(hook.encrypted_secret, key=settings.encryption_key())
        headers["X-RAG-Studio-Signature"] = hmac.new(
            secret.encode(), body, hashlib.sha256
        ).hexdigest()
    delivery.attempts += 1
    try:
        with httpx.Client(timeout=10.0, follow_redirects=True) as client:
            resp = client.post(hook.url, content=body, headers=headers)
        delivery.response_code = resp.status_code
        delivery.status = "delivered" if 200 <= resp.status_code < 300 else "failed"
        delivery.error = None if delivery.status == "delivered" else f"HTTP {resp.status_code}"
    except Exception as exc:
        delivery.status = "failed"
        delivery.error = str(exc)[:500]
    db.flush()
    return delivery


def sign_preview(secret: str, payload: dict) -> str:
    body = json.dumps(payload, separators=(",", ":")).encode()
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
