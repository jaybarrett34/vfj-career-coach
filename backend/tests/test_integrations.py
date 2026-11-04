"""Stripe webhook handling (no network)."""

import json
import time


def _signed(payload: dict, secret: str) -> tuple[bytes, str]:
    import hashlib
    import hmac
    body = json.dumps(payload).encode()
    ts = str(int(time.time()))
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return body, f"t={ts},v1={sig}"


def test_stripe_webhook_sets_pro_and_dedupes(client, monkeypatch):
    from app.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "billing_provider", "stripe")
    monkeypatch.setattr(s, "stripe_secret_key", "sk_test_dummy")
    monkeypatch.setattr(s, "stripe_price_id", "price_dummy")
    monkeypatch.setattr(s, "stripe_webhook_secret", "whsec_test_123")
    client.post("/api/auth/signup", json={"username": "payer", "password": "Str0ng-enough"})
    from sqlalchemy import select

    from app.db import session_scope
    from app.models import User
    with session_scope() as db:
        u = db.scalar(select(User).where(User.username == "payer"))
        u.stripe_customer_id = "cus_test_1"
    evt = {"id": "evt_1", "object": "event", "type": "customer.subscription.created",
           "data": {"object": {"id": "sub_1", "object": "subscription", "customer": "cus_test_1", "status": "active",
                               "current_period_end": int(time.time()) + 86400 * 30}}}
    body, sig = _signed(evt, "whsec_test_123")
    r = client.post("/api/webhooks/stripe", content=body, headers={"Stripe-Signature": sig, "Content-Type": "application/json"})
    assert r.status_code == 200, r.text
    assert client.get("/api/me").json()["tier"] == "pro"
    # duplicate delivery is ignored; bad signature is rejected
    assert client.post("/api/webhooks/stripe", content=body, headers={"Stripe-Signature": sig}).status_code == 200
    assert client.post("/api/webhooks/stripe", content=body, headers={"Stripe-Signature": "t=1,v1=bad"}).status_code == 400


def test_ai_search_and_rank(client):
    from tests.conftest import sse
    client.post("/api/auth/login", json={"username": "demo", "password": "123"})
    ev = sse(client.post("/api/jobs/discover?q=analyst"))
    q = [e for e in ev if e["type"] == "queries"][0]["queries"]
    assert q[0] == "analyst"  # the typed search always runs first, verbatim
    res = [e for e in ev if e["type"] == "result"][0]
    assert res["jobs"] and len(res["rankings"]) == len(res["jobs"])


def test_ai_search_is_pro_only(client):
    client.post("/api/auth/login", json={"username": "free", "password": "123"})
    assert client.post("/api/jobs/discover?q=analyst").status_code == 402



def test_stripe_full_lifecycle_via_webhooks(client, monkeypatch):
    """checkout.session.completed → subscription.created → invoice.paid → cancel scheduled → deleted."""
    from app.config import get_settings
    s = get_settings()
    for k, v in {"billing_provider": "stripe", "stripe_secret_key": "sk_test_dummy", "stripe_price_id": "price_dummy",
                 "stripe_webhook_secret": "whsec_test_123"}.items():
        monkeypatch.setattr(s, k, v)
    client.post("/api/auth/signup", json={"username": "lifecycle", "password": "Str0ng-enough"})
    from sqlalchemy import select

    from app.db import session_scope
    from app.models import User
    with session_scope() as db:
        user_id = db.scalar(select(User.id).where(User.username == "lifecycle"))
    now, end = int(time.time()), int(time.time()) + 86400 * 30
    seq = [
        ("checkout.session.completed", {"object": "checkout.session", "client_reference_id": user_id, "customer": "cus_L1", "subscription": "sub_L1"}),
        ("customer.subscription.created", {"id": "sub_L1", "object": "subscription", "customer": "cus_L1", "status": "active", "current_period_end": end, "cancel_at_period_end": False}),
        ("invoice.paid", {"object": "invoice", "customer": "cus_L1", "amount_paid": 800, "created": now, "hosted_invoice_url": "https://invoice.stripe.com/i/test"}),
        ("customer.subscription.updated", {"id": "sub_L1", "object": "subscription", "customer": "cus_L1", "status": "active", "current_period_end": end, "cancel_at_period_end": True}),
    ]
    for i, (etype, obj) in enumerate(seq):
        body, sig = _signed({"id": f"evt_L{i}", "object": "event", "type": etype, "data": {"object": obj}}, "whsec_test_123")
        assert client.post("/api/webhooks/stripe", content=body, headers={"Stripe-Signature": sig}).status_code == 200
    o = client.get("/api/billing").json()
    assert o["tier"] == "pro" and o["cancelAt"] and o["canManage"]
    paid = [h for h in o["history"] if h["kind"] == "paid"][0]
    assert paid["amount"] == "$8.00" and paid["url"].startswith("https://invoice.stripe.com")
    body, sig = _signed({"id": "evt_R1", "object": "event", "type": "charge.refunded",
                         "data": {"object": {"object": "charge", "customer": "cus_L1", "amount_refunded": 800}}}, "whsec_test_123")
    client.post("/api/webhooks/stripe", content=body, headers={"Stripe-Signature": sig})
    refund = [h for h in client.get("/api/billing").json()["history"] if h["kind"] == "refunded"][0]
    assert refund["label"] == "Refund issued" and refund["amount"] == "$8.00"
    body, sig = _signed({"id": "evt_L9", "object": "event", "type": "customer.subscription.deleted",
                         "data": {"object": {"id": "sub_L1", "object": "subscription", "customer": "cus_L1", "status": "canceled", "current_period_end": end}}}, "whsec_test_123")
    client.post("/api/webhooks/stripe", content=body, headers={"Stripe-Signature": sig})
    assert client.get("/api/billing").json()["tier"] == "free"
