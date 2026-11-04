"""Billing behind one interface. Pro is ALWAYS read from users.tier, which only this module writes;
the demo ("stub") provider and Stripe share the same subscription lifecycle, so switching
BILLING_PROVIDER=stripe changes nothing else. Stripe is test-mode only (enforced in config).

Lifecycle (both providers)
  start ──► active ──(period end)──► renewed: period end += 1 calendar month (anchored to the start day)
                │
                ├─ cancel ──► active + cancel_at_period_end ──(period end)──► ended → user back to Free
                │                └─ resume (before period end) ──► active again
                └─ Stripe only: payment failure → past_due (still Pro); no webhook 7 days past the end → expired

`reconcile()` applies time-based transitions. It runs on every request from a Pro user (cheap: one query)
and for everyone in the daily cron, so plans flip at the right moment even if nobody visits.
All datetimes are naive UTC (see app.db.utcnow).
"""

from __future__ import annotations

import calendar
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import utcnow
from app.models import BillingEvent, StripeEvent, Subscription, User

log = logging.getLogger("vfj.billing")
ACTIVE = {"active", "trialing", "past_due"}
STRIPE_GRACE = timedelta(days=7)
EVENT_LABEL = {"refunded": "Refund issued", "disputed": "Payment disputed", "paid": "Payment received", "started": "Pro started", "renewed": "Renewed for another month", "cancel_scheduled": "Cancellation scheduled",
               "cancel_undone": "Cancellation undone", "ended": "Switched to Free", "payment_failed": "Payment failed",
               "expired": "Expired (no payment confirmation)"}


# ── calendar math ────────────────────────────────────────────────────────────


def add_months(dt: datetime, months: int) -> datetime:
    """Same day-of-month `months` later, clamped to the month's last day (Jan 31 + 1 → Feb 28/29)."""
    y, m = divmod(dt.month - 1 + months, 12)
    year, month = dt.year + y, m + 1
    return dt.replace(year=year, month=month, day=min(dt.day, calendar.monthrange(year, month)[1]))


def next_period_end(anchor: datetime, after: datetime) -> datetime:
    """First monthly boundary (anchored to `anchor`) strictly after `after`. Anchoring avoids day drift
    (Jan 31 → Feb 28 → Mar 31, not Mar 28)."""
    n = max(1, (after.year - anchor.year) * 12 + (after.month - anchor.month))
    end = add_months(anchor, n)
    while end <= after:
        n += 1
        end = add_months(anchor, n)
    return end


# ── core state ───────────────────────────────────────────────────────────────


def _event(db: Session, user: User, kind: str, provider: str, at: datetime | None = None,
           amount_cents: int | None = None, url: str | None = None) -> None:
    db.add(BillingEvent(user_id=user.id, kind=kind, provider=provider, at=at or utcnow(), amount_cents=amount_cents, url=url))


def _set_tier(user: User, pro: bool, provider: str) -> None:
    if user.tier_source == "admin":
        return  # seeded/admin Pro is not controlled by billing
    user.tier, user.tier_source = ("pro", provider) if pro else ("free", "none")


def current(db: Session, user: User) -> Subscription | None:
    return db.scalar(select(Subscription).where(Subscription.user_id == user.id, Subscription.status.in_(ACTIVE))
                     .order_by(Subscription.started_at.desc()).limit(1))


def apply_subscription(db: Session, user: User, *, sub_id: str, provider: str, status: str,
                       period_end: datetime | None, cancel_at_period_end: bool = False) -> None:
    """Upsert from an authoritative source (Stripe webhook). Older periods never overwrite newer ones."""
    sub = db.get(Subscription, sub_id)
    is_new = sub is None
    if sub is None:
        sub = Subscription(id=sub_id, user_id=user.id, provider=provider, status=status, started_at=utcnow())
        db.add(sub)
    if sub.current_period_end and period_end and period_end < sub.current_period_end and status in ACTIVE:
        return
    was_cancelling = sub.cancel_at_period_end
    sub.status, sub.current_period_end, sub.cancel_at_period_end = status, period_end, cancel_at_period_end
    if status in ACTIVE:
        if is_new:
            _event(db, user, "started", provider)
        elif cancel_at_period_end and not was_cancelling:
            _event(db, user, "cancel_scheduled", provider)
        elif was_cancelling and not cancel_at_period_end:
            _event(db, user, "cancel_undone", provider)
        if status == "past_due":
            _event(db, user, "payment_failed", provider)
        _set_tier(user, True, provider)
    else:
        sub.ended_at = sub.ended_at or utcnow()
        _event(db, user, "ended", provider)
        _set_tier(user, False, provider)


def reconcile(db: Session, user: User, now: datetime | None = None) -> None:
    """Apply time-based transitions for this user's live subscription (idempotent)."""
    now = now or utcnow()
    sub = current(db, user)
    if not sub or not sub.current_period_end or sub.current_period_end > now:
        return
    if sub.cancel_at_period_end:
        sub.status, sub.ended_at = "canceled", sub.current_period_end
        _event(db, user, "ended", sub.provider, at=sub.current_period_end)
        _set_tier(user, False, sub.provider)
    elif sub.provider == "stub":  # demo billing renews itself monthly, one event per elapsed period
        while sub.current_period_end <= now:
            _event(db, user, "renewed", "stub", at=sub.current_period_end)
            sub.current_period_end = next_period_end(sub.started_at, sub.current_period_end)
    elif now > sub.current_period_end + STRIPE_GRACE:  # Stripe renews via webhooks; none arrived → stop access
        sub.status, sub.ended_at = "expired", now
        _event(db, user, "expired", "stripe")
        _set_tier(user, False, "stripe")


def reconcile_all(db: Session, now: datetime | None = None) -> int:
    """Daily cron: reconcile every subscription whose period has ended."""
    now = now or utcnow()
    due = list(db.scalars(select(Subscription).where(Subscription.status.in_(ACTIVE), Subscription.current_period_end <= now)))
    for sub in due:
        user = db.get(User, sub.user_id)
        if user:
            reconcile(db, user, now)
    return len(due)


# ── actions ──────────────────────────────────────────────────────────────────


def _client():
    """A StripeClient instance (the module-level `stripe.api_key` pattern is deprecated)."""
    from stripe import StripeClient

    return StripeClient(get_settings().stripe_secret_key)


# Tags our Checkout Sessions in the Dashboard (API ≥ 2026-03-25.dahlia); suffix = 8 random letters.
INTEGRATION_ID = "vfj-pro-checkout-qmtzkrwa"


def _seeded(user: User) -> bool:
    names = {x.split(":")[0] for x in get_settings().seed_accounts.split(",") if x.count(":") == 2}
    return bool(user.username) and user.username in names


def checkout(db: Session, user: User) -> dict:
    s = get_settings()
    if user.kind != "user":
        raise HTTPException(401, "Create an account first.")
    if _seeded(user):  # shared demo logins keep a fixed plan so one visitor can't change it for everyone
        raise HTTPException(409, "Shared demo accounts have a fixed plan. Sign up for your own account to try billing.")
    if s.payments_disabled:  # checkout switched off: nothing can be charged
        raise HTTPException(503, "Payments are temporarily unavailable. You have not been charged. Please try again later.")
    sub = current(db, user)
    if sub and sub.cancel_at_period_end:  # upgrading while a cancel is pending = undo the cancel
        return resume(db, user)
    if sub:
        return {"mode": sub.provider, "tier": "pro"}
    if not s.stripe_on:
        now = utcnow()
        sub = Subscription(id=f"stub_{uuid.uuid4().hex[:12]}", user_id=user.id, provider="stub", status="active",
                           started_at=now, current_period_end=add_months(now, 1))
        db.add(sub)
        _event(db, user, "started", "stub", now)
        _set_tier(user, True, "stub")
        return {"mode": "stub", "tier": user.tier}
    client = _client()
    if not user.stripe_customer_id:
        user.stripe_customer_id = client.v1.customers.create(
            params={"metadata": {"user_id": user.id, "username": user.username or ""}}).id
        db.flush()
    # No payment_method_types: Stripe picks eligible methods dynamically from Dashboard settings.
    sess = client.v1.checkout.sessions.create(params={
        "mode": "subscription", "customer": user.stripe_customer_id, "client_reference_id": user.id,
        "line_items": [{"price": s.stripe_price_id, "quantity": 1}],
        "success_url": f"{s.app_origin}/?checkout=success&session_id={{CHECKOUT_SESSION_ID}}",
        "cancel_url": f"{s.app_origin}/?checkout=cancel",
        "allow_promotion_codes": True, "billing_address_collection": "auto",
        "integration_identifier": INTEGRATION_ID,
    })
    return {"mode": "stripe", "url": sess.url}


def cancel(db: Session, user: User) -> dict:
    """Cancel at period end: Pro stays until the paid month runs out, then the account drops to Free."""
    if _seeded(user):
        raise HTTPException(409, "Shared demo accounts have a fixed plan.")
    sub = current(db, user)
    if not sub:
        raise HTTPException(409, "There's no active subscription to cancel.")
    if not sub.cancel_at_period_end:
        if sub.provider == "stripe":
            _client().v1.subscriptions.update(sub.id, params={"cancel_at_period_end": True})
        sub.cancel_at_period_end, sub.canceled_at = True, utcnow()
        _event(db, user, "cancel_scheduled", sub.provider)
    return {"cancelAt": sub.current_period_end}


def resume(db: Session, user: User) -> dict:
    sub = current(db, user)
    if not sub or not sub.cancel_at_period_end:
        raise HTTPException(409, "Nothing to resume.")
    if sub.provider == "stripe":
        _client().v1.subscriptions.update(sub.id, params={"cancel_at_period_end": False})
    sub.cancel_at_period_end, sub.canceled_at = False, None
    _event(db, user, "cancel_undone", sub.provider)
    return {"mode": sub.provider, "tier": "pro", "renewsAt": sub.current_period_end}


def portal(db: Session, user: User) -> dict:
    """Stripe Customer Portal (payment methods, invoices)."""
    s = get_settings()
    if not s.stripe_on or not user.stripe_customer_id:
        raise HTTPException(409, "Use Cancel subscription on the Plan & billing page.")
    params = {"customer": user.stripe_customer_id, "return_url": f"{s.app_origin}/?billing=portal"}
    if s.stripe_portal_config_id:
        params["configuration"] = s.stripe_portal_config_id  # cancel-at-period-end + invoices + card update
    return {"mode": "stripe", "url": _client().v1.billing_portal.sessions.create(params=params).url}


def handle_webhook(db: Session, payload: bytes, signature: str) -> None:
    s = get_settings()
    if not s.stripe_on:
        raise HTTPException(404)
    try:
        _client().construct_event(payload, signature, s.stripe_webhook_secret)  # verifies the signature (5-min tolerance)
    except Exception as e:
        raise HTTPException(400, "Bad signature") from e
    event = json.loads(payload)  # plain dicts (newer SDK objects aren't dict-like)
    if db.get(StripeEvent, event["id"]):
        return  # duplicate delivery
    db.add(StripeEvent(id=event["id"], type=event["type"]))
    obj, etype = event["data"]["object"], event["type"]
    if etype == "checkout.session.completed":
        # Link the Stripe customer to our user right away (subscription events follow and set the plan).
        user = db.get(User, obj.get("client_reference_id") or "")
        if user and obj.get("customer") and not user.stripe_customer_id:
            user.stripe_customer_id = obj["customer"]
        return
    if etype in ("invoice.paid", "invoice.payment_failed"):
        user = db.scalar(select(User).where(User.stripe_customer_id == obj.get("customer")))
        if user:
            ts = (obj.get("status_transitions") or {}).get("paid_at") or obj.get("created")
            _event(db, user, "paid" if etype == "invoice.paid" else "payment_failed", "stripe",
                   at=datetime.fromtimestamp(ts, UTC).replace(tzinfo=None) if ts else None,
                   amount_cents=obj.get("amount_paid") if etype == "invoice.paid" else obj.get("amount_due"),
                   url=obj.get("hosted_invoice_url"))
        return
    if etype in ("charge.refunded", "charge.dispute.created"):
        # Refunds carry charge.customer; disputes only reference the charge (resolving it needs an API
        # call), so for a test-mode class project a dispute is logged and shown in the Stripe Dashboard.
        cust = obj.get("customer")
        user = db.scalar(select(User).where(User.stripe_customer_id == cust)) if cust else None
        if user:
            _event(db, user, "refunded" if etype == "charge.refunded" else "disputed", "stripe",
                   amount_cents=obj.get("amount_refunded") if etype == "charge.refunded" else obj.get("amount"))
        else:
            log.warning("%s for unknown customer (event %s)", etype, event["id"])
        return
    if etype.startswith("customer.subscription."):
        sub = obj
        user = db.scalar(select(User).where(User.stripe_customer_id == sub["customer"]))
        if user:
            end = sub.get("current_period_end") or (sub.get("items", {}).get("data") or [{}])[0].get("current_period_end")
            status = "canceled" if event["type"] == "customer.subscription.deleted" else sub["status"]
            apply_subscription(db, user, sub_id=sub["id"], provider="stripe", status=status,
                               period_end=datetime.fromtimestamp(end, UTC).replace(tzinfo=None) if end else None,
                               cancel_at_period_end=bool(sub.get("cancel_at_period_end")))


def overview(db: Session, user: User) -> dict:
    """Everything the Plan & billing page shows."""
    reconcile(db, user)
    s = get_settings()
    sub = current(db, user)
    events = list(db.scalars(select(BillingEvent).where(BillingEvent.user_id == user.id)
                             .order_by(BillingEvent.at.desc(), BillingEvent.id.desc()).limit(20)))
    return {
        "tier": "pro" if user.tier == "pro" else "free",
        "source": user.tier_source,  # none|stub|stripe|admin
        "provider": "disabled" if s.payments_disabled else ("stripe" if s.stripe_on else "stub"),
        "status": (sub.status if sub else ("included" if user.tier_source == "admin" else "none")),
        "renewsAt": sub.current_period_end if sub and not sub.cancel_at_period_end else None,
        "cancelAt": sub.current_period_end if sub and sub.cancel_at_period_end else None,
        "startedAt": sub.started_at if sub else None,
        "price": "$8 / month",
        "testMode": True,
        "canCancel": bool(sub) and not sub.cancel_at_period_end,
        "canResume": bool(sub) and sub.cancel_at_period_end,
        "canManage": bool(user.stripe_customer_id) and s.stripe_on,
        "history": [{"date": e.at, "kind": e.kind, "provider": e.provider, "label": EVENT_LABEL.get(e.kind, e.kind),
                     "amount": f"${e.amount_cents / 100:.2f}" if e.amount_cents is not None else "", "url": e.url or ""}
                    for e in events],
    }
