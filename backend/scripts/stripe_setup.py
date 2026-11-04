"""One-time Stripe setup for VFJ Pro, in a Stripe SANDBOX (recommended) or test mode.

Creates (idempotently, via lookup_key) the "VFJ Pro" product + $8/month price, a Customer Portal
configuration (cancel at period end, update card, invoices), and optionally the webhook endpoint for your
deployed site, pinned to this SDK's API version. Prints the env vars to set.

    cd backend && STRIPE_SECRET_KEY=rk_test_... uv run python scripts/stripe_setup.py [https://your-domain]

A restricted key (rk_test_) needs write access to: Products, Prices, Customer portal, Webhook endpoints
(for this script) and Customers, Checkout Sessions, Subscriptions, Customer portal (for the app).
Live keys are refused.
"""

import os
import sys

import stripe
from stripe import StripeClient

key = os.environ.get("STRIPE_SECRET_KEY", "")
if not key.startswith(("rk_test_", "sk_test_")):
    sys.exit("Set STRIPE_SECRET_KEY to a TEST key (rk_test_... preferred). Live keys are refused for this class project.")
client = StripeClient(key)

LOOKUP = "vfj_pro_monthly"
found = client.v1.prices.list(params={"lookup_keys": [LOOKUP], "limit": 1}).data
if found:
    price = found[0]
    print(f"Reusing price {price.id}")
else:
    product = client.v1.products.create(params={
        "name": "VFJ Pro",
        "description": "AI search & rank, AI resume review, voice mock interviews, full debrief. Class project (test mode).",
    })
    price = client.v1.prices.create(params={
        "product": product.id, "unit_amount": 800, "currency": "usd",
        "recurring": {"interval": "month"}, "lookup_key": LOOKUP,
    })
    print(f"Created product {product.id} and price {price.id}")

portal = client.v1.billing_portal.configurations.create(params={
    "business_profile": {"headline": "VFJ Pro (class project, test mode)"},
    "features": {
        "subscription_cancel": {"enabled": True, "mode": "at_period_end",
                                "cancellation_reason": {"enabled": True, "options": ["too_expensive", "unused", "other"]}},
        "payment_method_update": {"enabled": True},
        "invoice_history": {"enabled": True},
        "customer_update": {"enabled": True, "allowed_updates": ["email", "address"]},
    },
})
print(f"Customer Portal configuration {portal.id}")

print("\nSet these (Vercel: mark the secrets as Sensitive):")
print("BILLING_PROVIDER=auto")
print(f"STRIPE_PRICE_ID={price.id}")
print(f"STRIPE_PORTAL_CONFIG_ID={portal.id}")

if len(sys.argv) > 1:
    url = sys.argv[1].rstrip("/") + "/api/webhooks/stripe"
    hook = client.v1.webhook_endpoints.create(params={
        "url": url,
        "api_version": stripe.api_version,  # payload shape matches the SDK the backend uses
        "enabled_events": [
            "checkout.session.completed",
            "customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted",
            "invoice.paid", "invoice.payment_failed",
            "charge.refunded", "charge.dispute.created",
        ],
    })
    print(f"STRIPE_WEBHOOK_SECRET={hook.secret}   # for {url}")
else:
    print("\nLocal webhooks:  stripe listen --forward-to localhost:8000/api/webhooks/stripe   (prints the whsec_ to use)")
