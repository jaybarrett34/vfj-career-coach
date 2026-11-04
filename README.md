# VFJ: AI career coach for college students

MIS 556 group project. A web app that helps students find roles, fix their resume against a specific posting,
and rehearse interviews with a voice AI interviewer. Domain idea: `ihatelinkedinandindeed.fyi`.

| Part | What it is |
|---|---|
| `web/` | The front end: the Claude Design prototype, wired to the API through `web/vfj-api.js` |
| `backend/` | FastAPI on Python 3.12: identity and tiers, RAG resume match, AI job search and rank agent, voice/text interviews, debrief, help chat, Stripe billing |
| `prototype/` | The original design handoff, kept untouched as the visual reference |
| `docs/` | `HANDOFF.md` (design brief) and `PRD-backend.md` (backend plan) |

## AI techniques (what the rubric asks for)
- **RAG:** every resume and experience entry ("Your CV") is chunked and embedded with Gemini. Resume match, job ranking and the help chat retrieve evidence by cosine similarity before generating.
- **Agents:** job ranking is a tool-calling loop (`get_profile`, `get_job`, `search_resume_evidence`, `submit_rankings`). AI search & rank plans its own queries first.
- **Voice:** the mock interview uses the Gemini Live API from the browser with a short-lived, server-minted, locked token.
- **AI-assisted coding:** built with Claude Code.

## Run locally
```bash
cp .env.example .env.local          # then add GEMINI_API_KEYS (see the comments in the file)
cd backend
uv sync
uv run uvicorn main:app --reload --port 8000
open http://localhost:8000          # dev serves web/ and /api from one origin
```
Seeded accounts: `demo` / `123` (Pro) and `free` / `123` (Free).

Tests: `cd backend && uv run pytest -q`. They run offline: AI and job sources are stubbed, Stripe webhooks are signed locally.

## Billing (Stripe, test mode)
Billing is real Stripe in **test mode** whenever `STRIPE_SECRET_KEY` and `STRIPE_PRICE_ID` are set (`BILLING_PROVIDER=auto`). Without them it falls back to demo billing, which follows the same lifecycle with no card.
- Hosted Checkout, plus a Customer Portal (update card, invoices, cancel at period end).
- Webhooks: `checkout.session.completed`, `customer.subscription.*`, `invoice.paid`, `invoice.payment_failed`.
- Monthly renewals are anchored to the start day (Jan 31 → Feb 28 → Mar 31). Cancel keeps Pro until the paid period ends.

```bash
cd backend && STRIPE_SECRET_KEY=sk_test_... uv run python scripts/stripe_setup.py https://your-domain
stripe listen --forward-to localhost:8000/api/webhooks/stripe     # local webhooks (Stripe CLI)
```
Live keys are refused. Test card: `4242 4242 4242 4242`.

## Deploy (Vercel)
`vercel.json` defines two services: `backend` (FastAPI, `/api/*`) and `web` (static). There's also a daily cron for cleanup, Simplify sync and subscription renewals.

Required env vars:
- `DATABASE_URL` (Neon Postgres)
- `APP_ORIGIN` (https://your-domain)
- `GEMINI_API_KEYS`
- `CRON_SECRET`

Recommended: Upstash Redis (`UPSTASH_REDIS_REST_URL`/`TOKEN`) for shared rate limits, and the Stripe vars above. See `backend/README.md` for details and caveats.

## Data and privacy
Resumes are stored as extracted text, never as files. Users can export or delete all of their data from Settings. The **Privacy & legal** page in the app has the full policy, the terms, the AI and data-processing notes, and the cookie notice.
