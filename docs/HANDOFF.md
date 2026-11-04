# Handoff: AI Career Coach for College Students (working name, domain idea: ihatelinkedinandindeed.fyi)

## Overview
A responsive web app (desktop to 360px phone) that helps college students find roles, fix their resume against a specific job, and rehearse interviews with a voice AI interviewer. Three access tiers drive everything: **Guest**, **Free**, **Pro**.

## About the Design Files
The files in `prototype/` are **design references built in HTML** — a working prototype showing intended look, copy and behavior. They are not production code. Recreate them in a real app (recommended: Next.js + React + TypeScript, Tailwind or CSS modules carrying the tokens below, a Node/Python API). Open `prototype/VFJ.dc.html` in a browser (serve the folder: `npx serve prototype`) to click through. All screen logic lives in the `<script>` class at the bottom of that file; every backend seam is marked `TODO(backend)`.

## Fidelity
**High-fidelity.** Final colors, type, spacing, copy and interactions. Recreate pixel-close using the Industry design system tokens (included in `prototype/_ds/.../styles.css`).

## Tier matrix
| Feature | Guest | Free | Pro |
|---|---|---|---|
| Landing, Your competition | ✓ | ✓ | ✓ |
| Job Search (Indeed keyword search, posting order) | ✓ | ✓ | ✓ |
| Job Search AI rank, 1–5 fit, "Why this rank", Matched/Gaps | — | — | ✓ |
| Save roles | — (prompt to sign up) | ✓ | ✓ |
| Resume Review · Basic Keyword Match | ✓ | ✓ | ✓ |
| Resume Review · AI Fitness Review (implied skills, per-bullet rewrites) | — | — | ✓ (toggle) |
| Mock Interview setup (presets + notched sliders) | locked (account) | visible, locked | ✓ |
| Live voice interview | locked | blurred + "Purchase Pro" | ✓ |
| Debrief | locked (account) | Mock-interview section blurred; resume summary visible | ✓ |
| Help chat (floating sparkle button) | — | ✓ | ✓ |
| Settings (target profile, plan, delete my data) | — | ✓ | ✓ |

Header nav shows every item for every tier; locked items show a lock icon and reduced opacity.

## Screens
1. **Landing** — animated hero "match readout", Discover services cards (Job Search / Resume Review / Mock Interview), vertical rotating "Discover roles" strip (source: Indeed), pricing (Free vs Pro $8/mo — copy says it's a class project, do not buy), FAQ.
2. **Job Search** — keyword form + Search button, type segmented control, Min fit (Pro only), Remote only, Saved. Before first search: 3-step tutorial + "Try" chips (hidden for Guest). Searching: LatticeLoader "Searching postings". Results: card per posting; Pro adds Rank tag, 5-cell fit meter, "Why this rank" panel with Matched (accent tags) and Gaps (dashed outline tags). Actions: Save, Review resume for this job, Practice for this job.
3. **Resume Review** — full-viewport scroll-snap container. Section 1: two panels (Resume upload / Job description textarea) + status strip with "Run match". Running: panel blurs, LatticeLoader overlay with timer → check → auto-scroll to Section 2. Scrolling is locked until results exist. Section 2: match %, breakdown bars, highlighted JD (have = accent fill, implied = dotted underline [AI mode only], missing = dashed underline), term-weight chart. Section 3: skills table, bullet feedback (Pro), "Practice for this job", "More details in Debrief".
4. **Mock Interview · Setup** — persona presets (Realistic, Hiring Manager, Maximum Pressure) and notched sliders: Harshness (Supportive, Easy, Lukewarm, Critical, Harsh, Sadistic), Formality (Casual, Neutral, Formal), Technical depth (Behavioral, Projects Only, Technical), Follow-ups (1, 2, 3), Pace (Slow, Steady, Fast). Left column mirrors current notch. Live persona card derives a name ("The Critical Project Reviewer"). All locked for non-Pro.
5. **Mock Interview · Live** — snaps in below setup. GhostFibers background, Strands orb (3 states: listening / thinking / speaking — currently a manual switch), TextType streamed interviewer line, timer top-left, mic mute/unmute, rubric side panel, live transcript, filler counter.
6. **Mock Interview · Wrap-up** — 4 stats (overall, questions, duration, fillers) + "See full debrief".
7. **Debrief** — profile-cache strip, 01 Mock interview (overall, fillers, criteria, answers with rewrites, practice next; modules toggle via props), 02 Resume review summary, 03 Job search (placeholder).
8. **Your competition** — 3D CircularCarousel of 26 anonymized r/LinkedInLunatics screenshots (`uploads/post-01..26.png`), skeleton while loading, click opens lightbox; CTA "Buy Pro" / "Launch dashboard" (Pro → Debrief).
9. **Settings** — theme, target-profile switcher, plan, delete my data (confirm dialog).
Global: login/sign-up dialog (stub), upgrade dialog (stub), help chat panel.

## Backend seams (search `TODO(backend)` in VFJ.dc.html)
- `GET /api/jobs/search?q=` → Indeed API / MCP connector → `[{id,title,company,loc,type,mode,posted,url,snippet}]`
- `POST /api/jobs/rank {jobs, profileId}` (Pro) → `[{id,rank,fit,reason,matched[],gaps[]}]` (AI/RAG against cached resume)
- `POST /api/resume/match {file, jdText, mode:'ai-fitness'|'keyword'}` → `{matchPct, breakdown[], terms[], segments[], skills[], bullets[]}` (stream progress)
- Interview: realtime voice session (STT + LLM + TTS), emits `state: listening|thinking|speaking`, streamed interviewer text, transcript turns; `GET /api/interview/:id/summary` → wrap-up + debrief data
- Profile cache: active target profile, latest resume, saved roles, sessions; `DELETE /api/me/data`
- Auth (email/password or OAuth) and billing (Stripe test mode) — currently one-click stubs
- Help chat: LLM with app FAQ context

## Interactions
- Scroll-snap: Mock Interview (`y mandatory`) and Resume Review (`y proximity`); containers are `position:relative`, height `100dvh - header`.
- Locks: blur overlay = `backdrop-filter: blur(12px)` + `color-mix(bg 55%)`, centered lock icon, condensed uppercase title, primary blueprint button.
- Theme: system / light / dark toggle.
- Microphone permission + denied state are not designed yet — add.

## Design tokens (Industry design system — see `_ds/.../styles.css`)
- Ground `#f2f2f3`, text `#1d1f20`, single accent `#5980a6` with 100–900 ramp (`--color-accent-700` for accent body text). Dark theme supported via the same variables.
- Type: Barlow Condensed (headings, uppercase, 600) / Barlow (body).
- Square corners, 1px hairlines, `.blueprint` frames with four `+` corner marks; the solid accent primary button is the only filled object.
- Icons: Lucide, stroke 1.5.

## Third-party components (React Bits, adapted)
CircularCarousel, GhostFibers, Strands, TextType (needs gsap), LatticeLoader — source in `prototype/*.jsx`. In the real app install from reactbits.dev and keep the props used in `VFJ.dc.html`.

## Assets
`prototype/uploads/post-01..26.png` — user-supplied, anonymized screenshots. Names/faces are blurred; do not link to original posts.

## Files
- `prototype/VFJ.dc.html` — the whole app (template + logic class)
- `prototype/support.js` — runtime for the prototype only (not for production)
- `prototype/*.jsx` — React Bits components
- `prototype/_ds/` — design-system tokens and component CSS
