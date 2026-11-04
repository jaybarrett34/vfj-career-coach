"""Live end-to-end proof of the VOICE mock interview, in a real Chromium with a fake microphone.

Not part of `pytest` (it uses real Gemini Live + network). Run with the dev server up on :8000:

    say -o /tmp/a.aiff "your answer…" && afconvert -f WAVE -d LEI16@48000 -c 1 /tmp/a.aiff answer.wav
    uv run python tests/e2e/voice_live.py path/to/answer.wav

Chromium plays the WAV as the microphone (looped). The script logs in as the Pro demo account, starts the
interview from the real UI, waits for the interviewer to greet and ask, lets the fake mic answer, checks that
the answer is transcribed and the interviewer responds, then ends the interview and checks the scored debrief.
"""

import os
import sys
import time

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8000"
wav = sys.argv[1]
t0 = time.time()


def log(msg: str) -> None:
    print(f"{time.time() - t0:6.1f}s  {msg}", flush=True)


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=[
        "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
        f"--use-file-for-fake-audio-capture={wav}", "--autoplay-policy=no-user-gesture-required",
    ])
    ctx = browser.new_context(permissions=["microphone"])
    page = ctx.new_page()
    errors: list[str] = []
    page.on("console", lambda m: m.type == "error" and "favicon" not in m.text and errors.append(m.text))
    page.on("pageerror", lambda e: errors.append(str(e)))

    page.goto(BASE)
    page.evaluate("() => { try { localStorage.setItem('vfj.consent','accepted') } catch (e) {} }")
    me = page.evaluate("() => VFJ.api.login('demo', '123', false)")
    log(f"logged in: {me['username']} ({me['tier']})")
    page.goto(BASE)
    page.wait_for_timeout(1500)
    page.get_by_role("link", name="Mock interview").first.click()
    page.wait_for_timeout(800)
    page.get_by_role("button", name="Start interview").first.click()
    log("clicked Start interview")

    calls: list[str] = []
    page.on("request", lambda r: "/api/interview" in r.url and calls.append(f"{r.method} {r.url.split('/api/')[1][:60]}"))
    seen_states: set[str] = set()
    sid, turns = None, []
    deadline = time.time() + 120
    while time.time() < deadline:
        state = page.evaluate("""() => { const l = document.querySelector('[data-screen-label="05 Mock Interview · Live"]');
            return l ? ([...l.querySelectorAll('.tag')].map(t => t.innerText)[0] || '') : ''; }""")
        if state and state not in seen_states:
            seen_states.add(state)
            log(f"orb state → {state}")
        if not sid:
            sid = next((c.split("/")[2] for c in calls if c.startswith("POST interview/sessions/") and "/token" in c), None)
        if sid:
            s = page.evaluate("id => fetch('/api/interview/sessions/' + id + '/summary', {credentials: 'same-origin'}).then(r => r.json())", sid)
            for tn in s.get("turns", [])[len(turns):]:
                turns.append(tn)
                log(f"turn {tn['seq']} {tn['who']:4}: {tn['text'][:110]}")
        users = [x for x in turns if x["who"] == "user"]
        ais = [x for x in turns if x["who"] == "ai"]
        if users and len(ais) >= 2:
            break
        page.wait_for_timeout(1500)
    timings = page.evaluate("() => window.__vfjVoiceTimings || {}")
    log(f"startup timings (ms from click): {timings}")

    status_seen: list[str] = []
    auto_ended = False
    t_wait = time.time()
    while time.time() - t_wait < float(os.environ.get("E2E_WAIT", "150")):  # wait for the interviewer to close it
        stx = page.evaluate("() => (document.querySelector('.vfj-dots') || {}).innerText || ''")
        if stx and (not status_seen or status_seen[-1] != stx):
            status_seen.append(stx)
            log(f"status line → {stx}")
        s = page.evaluate("id => fetch('/api/interview/sessions/' + id + '/summary', {credentials: 'same-origin'}).then(r => r.json())", sid)
        for tn in s.get("turns", [])[len(turns):]:
            turns.append(tn)
            log(f"turn {tn['seq']} {tn['who']:4}: {tn['text'][:110]}")
        if any("/complete" in c for c in calls):
            auto_ended = True
            log("interview ended automatically")
            break
        page.wait_for_timeout(1000)
    if not auto_ended:
        log("no auto-end; clicking End and get debrief")
        page.get_by_role("button", name="End and get debrief").click()
    score = None
    for _ in range(40):
        page.wait_for_timeout(1500)
        s = page.evaluate("id => fetch('/api/interview/sessions/' + id + '/summary', {credentials: 'same-origin'}).then(r => r.json())", sid)
        if s.get("status") == "scored":
            score = s
            break
    wrap_visible = False
    for _ in range(12):  # the UI scrolls once the score arrives; give it up to 6 s
        page.wait_for_timeout(500)
        wrap_visible = page.evaluate("""() => { const w = document.getElementById('iv-wrap'); if (!w) return false;
            const r = w.getBoundingClientRect(); return r.top < innerHeight * 0.6 && r.bottom > 0; }""")
        if wrap_visible:
            break
    log(f"interview calls: {calls}")
    if score:
        log(f"scored: overall {score['score']['overall']} · wrap {[w['k'] + '=' + w['v'] for w in score['wrap']]}")
    log(f"wrap-up scrolled into view: {wrap_visible}")
    browser.close()
    got_user, got_followup = bool(users), bool(users) and len(ais) >= 2
    print("\nRESULT")
    print(f"  orb states seen        : {sorted(seen_states)}")
    print(f"  your answer transcribed: {got_user}")
    print(f"  interviewer followed up: {got_followup}")
    print(f"  status line seen       : {status_seen}")
    print(f"  ended automatically    : {auto_ended}")
    print(f"  scored + wrap-up shown : {bool(score)} / {wrap_visible}")
    print(f"  page errors            : {errors[:5] or 'none'}")
    sys.exit(0 if (got_user and got_followup and score and auto_ended and wrap_visible and not errors) else 1)
