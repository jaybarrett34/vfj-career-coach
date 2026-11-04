"""One-time Stripe TEST-mode setup: creates the "VFJ Pro" product + $8/month price, and (optionally) the
webhook endpoint for your deployed site. Prints the env vars to paste into .env.local / Vercel.

    cd backend && STRIPE_SECRET_KEY=sk_test_... uv run python scripts/stripe_setup.py [https://your-domain]

Refuses live keys. Safe to re-run: reuses the product/price if they already exist (lookup_key).
"""

import os
import sys

import stripe

key = os.environ.get("STRIPE_SECRET_KEY", "")
if not key.startswith("sk_test_"):
    sys.exit("Set STRIPE_SECRET_KEY to a TEST key (sk_test_...). Live keys are refused for this class project.")
stripe.api_key = key

LOOKUP = "vfj_pro_monthly"
prices = stripe.Price.list(lookup_keys=[LOOKUP], limit=1).data
if prices:
    price = prices[0]
    print(f"Reusing price {price.id}")
else:
    product = stripe.Product.create(name="VFJ Pro", description="AI ranking, AI resume review, voice mock interviews, debriefs. Class project: test mode only.")
    price = stripe.Price.create(product=product.id, unit_amount=800, currency="usd", recurring={"interval": "month"}, lookup_key=LOOKUP)
    print(f"Created product {product.id} and price {price.id}")

# Customer Portal: cancel at period end, update card, see invoices (what users get from "Manage subscription")
portal = stripe.billing_portal.Configuration.create(
    business_profile={"headline": "VFJ Pro (class project, test mode)"},
    features={
        "subscription_cancel": {"enabled": True, "mode": "at_period_end", "cancellation_reason": {"enabled": True, "options": ["too_expensive", "unused", "other"]}},
        "payment_method_update": {"enabled": True},
        "invoice_history": {"enabled": True},
        "customer_update": {"enabled": True, "allowed_updates": ["email", "address"]},
    },
    default_return_url=None,
)
print(f"Customer Portal configuration {portal.id} created")

print("\nAdd to .env.local and Vercel:")
print("BILLING_PROVIDER=auto   # Stripe is used whenever the keys below are set")
print(f"STRIPE_PRICE_ID={price.id}")

if len(sys.argv) > 1:
    url = sys.argv[1].rstrip("/") + "/api/webhooks/stripe"
    hook = stripe.WebhookEndpoint.create(url=url, enabled_events=[
        "checkout.session.completed", "customer.subscription.created", "customer.subscription.updated",
        "customer.subscription.deleted", "invoice.paid", "invoice.payment_failed"])
    print(f"STRIPE_WEBHOOK_SECRET={hook.secret}   # for {url}")
else:
    print("\nLocal webhooks:  stripe listen --forward-to localhost:8000/api/webhooks/stripe   (prints a whsec_ to use)")
