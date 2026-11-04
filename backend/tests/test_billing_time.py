"""Monthly renewal + cancel-at-period-end across real calendar boundaries (fake clock)."""

from datetime import datetime, timedelta

from sqlalchemy import select

from app import billing
from app.billing import add_months, next_period_end
from app.db import session_scope
from app.models import BillingEvent, Subscription, User


def test_add_months_clamps_month_end():
    assert add_months(datetime(2027, 1, 31, 9), 1) == datetime(2027, 2, 28, 9)
    assert add_months(datetime(2028, 1, 31), 1) == datetime(2028, 2, 29)  # leap year
    assert add_months(datetime(2026, 11, 30), 3) == datetime(2027, 2, 28)
    assert add_months(datetime(2026, 12, 15), 1) == datetime(2027, 1, 15)  # year rollover


def test_renewals_stay_anchored_to_start_day():
    anchor = datetime(2027, 1, 31, 12)
    assert next_period_end(anchor, datetime(2027, 2, 28, 12)) == datetime(2027, 3, 31, 12)  # not Mar 28
    assert next_period_end(anchor, datetime(2027, 3, 31, 12)) == datetime(2027, 4, 30, 12)


def _user(db, name):
    u = User(kind="user", username=name, tier="free")
    db.add(u)
    db.flush()
    return u


def _pro(db, u, start):
    db.add(Subscription(id=f"stub_{u.id[:8]}", user_id=u.id, provider="stub", status="active", started_at=start,
                        current_period_end=add_months(start, 1)))
    u.tier, u.tier_source = "pro", "stub"
    db.flush()


def test_stub_renews_monthly_until_cancelled_then_ends_at_period_end():
    start = datetime(2027, 1, 31, 12)
    with session_scope() as db:
        u = _user(db, "clock1")
        _pro(db, u, start)
        billing.reconcile(db, u, now=datetime(2027, 4, 1, 0))  # 2 periods elapsed: Feb 28, Mar 31
        sub = billing.current(db, u)
        assert sub.current_period_end == datetime(2027, 4, 30, 12) and u.tier == "pro"
        db.flush()
        kinds = [e.kind for e in db.scalars(select(BillingEvent).where(BillingEvent.user_id == u.id))]
        assert kinds.count("renewed") == 2
        sub.cancel_at_period_end = True
        billing.reconcile(db, u, now=datetime(2027, 4, 30, 11, 59))  # one minute before the end: still Pro
        assert u.tier == "pro"
        billing.reconcile(db, u, now=datetime(2027, 4, 30, 12, 0))  # exactly at period end: Free
        assert u.tier == "free" and sub.status == "canceled" and sub.ended_at == datetime(2027, 4, 30, 12)
        billing.reconcile(db, u, now=datetime(2027, 6, 1))  # idempotent afterwards
        assert u.tier == "free"


def test_stripe_without_webhook_expires_after_grace():
    start = datetime(2027, 3, 10)
    with session_scope() as db:
        u = _user(db, "clock2")
        db.add(Subscription(id="sub_x", user_id=u.id, provider="stripe", status="active", started_at=start,
                            current_period_end=add_months(start, 1)))
        u.tier, u.tier_source = "pro", "stripe"
        db.flush()
        billing.reconcile(db, u, now=add_months(start, 1) + timedelta(days=6))
        assert u.tier == "pro"  # within grace: Stripe usually sends the renewal webhook
        billing.reconcile(db, u, now=add_months(start, 1) + timedelta(days=8))
        assert u.tier == "free"


def test_cron_reconciles_everyone_due():
    with session_scope() as db:
        u = _user(db, "clock3")
        _pro(db, u, datetime(2020, 1, 1))
        db.get(Subscription, f"stub_{u.id[:8]}").cancel_at_period_end = True
        n = billing.reconcile_all(db, now=datetime(2021, 1, 1))
        assert n >= 1 and db.get(User, u.id).tier == "free"
