"""API flows with AI unavailable (no keys) — verifies gating, ownership, degradation, deletion."""

from tests.conftest import JD, RESUME, sse

PRO = {"username": "demo", "password": "123"}
FREE = {"username": "free", "password": "123"}


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["db"]["ok"]
    assert "AIza" not in r.text


def test_guest_resume_keyword_flow(client):
    assert client.get("/api/me").json()["tier"] == "guest"
    r = client.post("/api/resumes", data={"text": RESUME})
    assert r.status_code == 200, r.text
    assert "vfj_sid" in client.cookies  # guest row created lazily on first write
    rid = r.json()["id"]
    ev = sse(client.post("/api/resume/match", json={"resume_id": rid, "jd_text": JD, "mode": "ai-fitness"}))
    result = [e for e in ev if e["type"] == "result"][0]
    assert result["mode"] == "keyword"  # guest asked for AI → silently keyword
    assert result["reportId"]
    assert client.get("/api/resume/reports/latest").json()["matchPct"] == result["matchPct"]


def test_upload_validation(client):
    r = client.post("/api/resumes", files={"file": ("x.pdf", b"not a pdf", "application/pdf")})
    assert r.status_code == 415
    r = client.post("/api/resume/match", json={"jd_text": "too short"})
    assert r.status_code == 422


def test_gates(client):
    assert client.post("/api/jobs/rank", json={"job_ids": ["test:1"]}).status_code == 401
    assert client.put("/api/jobs/test:1/save").status_code == 401
    assert client.post("/api/help/chat", json={"messages": [{"text": "hi"}]}).status_code == 401
    assert client.post("/api/interview/sessions", json={}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "demo", "password": "wrong"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "nobody", "password": "123"}).status_code == 401


def test_jobs_search_and_save_free_user(client):
    r = client.get("/api/jobs/search", params={"q": "analyst"})
    assert r.status_code == 200 and r.json()["count"] >= 1
    link = client.post("/api/auth/email", json={"email": "Student@School.edu"}).json()["dev_link"]
    v = client.get(link.replace("http://testserver", ""), follow_redirects=False)
    assert v.status_code == 303
    me = client.get("/api/me").json()
    assert me["tier"] == "free" and me["email"] == "student@school.edu"
    jid = r.json()["jobs"][0]["id"]
    assert client.put(f"/api/jobs/{jid}/save").json()["saved"]
    assert [j["id"] for j in client.get("/api/jobs/saved").json()] == [jid]
    assert client.post("/api/jobs/rank", json={"job_ids": [jid]}).status_code == 402  # free: Pro only
    # magic link is single-use
    assert "expired" in client.get(link.replace("http://testserver", ""), follow_redirects=False).headers["location"]


def test_guest_data_merges_into_account(client):
    client.post("/api/resumes", data={"text": RESUME})
    link = client.post("/api/auth/email", json={"email": "merge@school.edu"}).json()["dev_link"]
    client.get(link.replace("http://testserver", ""), follow_redirects=False)
    assert len(client.get("/api/resumes").json()) == 1


def test_pro_full_flow_degrades_without_ai(client):
    me = client.post("/api/auth/login", json=PRO).json()
    assert me["tier"] == "pro" and me["username"] == "demo"
    assert client.post("/api/auth/login", json=FREE).json()["tier"] == "free"
    client.post("/api/auth/login", json=PRO)
    client.post("/api/resumes", data={"text": RESUME})
    jobs = client.get("/api/jobs/search", params={"q": "analyst"}).json()["jobs"]
    ev = sse(client.post("/api/jobs/rank", json={"job_ids": [j["id"] for j in jobs[:3]]}))
    res = [e for e in ev if e["type"] == "result"][0]
    assert len(res["rankings"]) == len(jobs[:3]) and all(1 <= r["fit"] <= 5 for r in res["rankings"])
    # text interview with AI down → planned fallback questions
    s = client.post("/api/interview/sessions", json={"mode": "text", "job_id": jobs[0]["id"]}).json()
    first = client.post(f"/api/interview/sessions/{s['id']}/reply", json={}).json()
    assert first["who"] == "ai" and first["text"]
    client.post(f"/api/interview/sessions/{s['id']}/reply", json={"answer": "Um, I basically built a pipeline in Python."})
    done = client.post(f"/api/interview/sessions/{s['id']}/complete").json()
    assert done["score"]["fillers"] == 2 and done["status"] == "scored"
    # voice token with no LIVE keys → 503 (UI switches to text)
    v = client.post("/api/interview/sessions", json={"mode": "voice"}).json()
    assert client.post(f"/api/interview/sessions/{v['id']}/token").status_code == 503
    db = client.get("/api/debrief").json()
    assert db["interview"]["score"]["overall"] >= 0
    ev = sse(client.post("/api/help/chat", json={"messages": [{"text": "What does Pro add?"}]}))
    assert any(e["type"] == "sources" for e in ev) and "".join(e.get("text", "") for e in ev if e["type"] == "delta")


def test_ownership_isolation(client):
    from fastapi.testclient import TestClient

    from app.main import app

    client.post("/api/auth/login", json=PRO)
    rid = client.post("/api/resumes", data={"text": RESUME}).json()["id"]
    with TestClient(app) as other:
        other.post("/api/auth/login", json=FREE)  # a different account
        assert rid not in [r["id"] for r in other.get("/api/resumes").json()]
        assert other.delete(f"/api/resumes/{rid}").status_code == 404
        assert other.post("/api/resume/match", json={"resume_id": rid, "jd_text": JD}).status_code == 404


def test_cross_site_post_blocked(client):
    r = client.post("/api/resumes", data={"text": RESUME}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_billing_stub_and_delete_my_data(client):
    link = client.post("/api/auth/email", json={"email": "buyer@school.edu"}).json()["dev_link"]
    client.get(link.replace("http://testserver", ""), follow_redirects=False)
    assert client.post("/api/billing/checkout").json()["tier"] == "pro"
    assert client.get("/api/me").json()["tier"] == "pro"
    client.post("/api/resumes", data={"text": RESUME})
    assert client.delete("/api/me/data").json()["deleted"]
    assert client.get("/api/me").json()["tier"] == "guest"
    from sqlalchemy import select

    from app.db import session_scope
    from app.models import Resume, User
    with session_scope() as db:
        assert db.scalar(select(User).where(User.email == "buyer@school.edu")) is None
        assert all(r.user_id for r in db.scalars(select(Resume)))  # no orphans


def test_cron_requires_secret(client):
    assert client.get("/api/cron/cleanup").status_code == 401
    assert client.get("/api/cron/cleanup", headers={"Authorization": "Bearer cron-secret"}).status_code == 200


def test_signup_then_login(client):
    r = client.post("/api/auth/signup", json={"username": "NewStudent", "password": "Tr1cky-pass"})
    assert r.status_code == 200 and r.json()["tier"] == "free"
    assert client.post("/api/auth/signup", json={"username": "newstudent", "password": "Other-pass9"}).status_code == 409
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={"username": "newstudent", "password": "Tr1cky-pass"}).json()["tier"] == "free"


def test_debrief_has_job_shortlist_and_feed(client):
    client.post("/api/auth/login", json={"username": "demo", "password": "123"})
    assert len(client.get("/api/profiles").json()) == 3  # seeded target profiles
    jobs = client.get("/api/jobs/search", params={"q": "analyst"}).json()["jobs"]
    client.put(f"/api/jobs/{jobs[0]['id']}/save")
    d = client.get("/api/debrief").json()
    assert d["jobs"]["saved"] >= 1 and isinstance(d["jobs"]["shortlist"], list)
    assert len(client.get("/api/jobs/feed").json()) >= 1


def test_empty_search_is_empty_not_fake(client, monkeypatch):
    from app.jobs import service as jobs_service
    monkeypatch.setattr(jobs_service, "PROVIDERS", {"test": lambda c, q: []})
    r = client.get("/api/jobs/search", params={"q": "zzzz unlikely"}).json()
    assert r["count"] == 0 and r["jobs"] == []


def test_last_search_restores_per_profile(client):
    client.post("/api/auth/login", json={"username": "free", "password": "123"})
    assert client.post("/api/debrief/summary").json().get("empty") is True  # nothing to summarize yet
    client.get("/api/jobs/search", params={"q": "analyst"})
    last = client.get("/api/jobs/last").json()
    assert last["q"] == "analyst" and len(last["jobs"]) >= 1
    profiles = client.get("/api/profiles").json()
    other = [p for p in profiles if not p["active"]][0]
    client.post(f"/api/profiles/{other['id']}/activate")
    assert client.get("/api/jobs/last").json() is None  # a different target profile has its own history


def test_cv_entries_extend_context(client):
    client.post("/api/auth/login", json={"username": "demo", "password": "123"})
    before = client.get("/api/cv").json()
    r = client.post("/api/cv/entries", json={"title": "Teaching Assistant", "org": "Stats 101", "dates": "2026",
                                             "details": "Led weekly sections for 40 students\nGraded R assignments"})
    assert r.status_code == 200, r.text
    after = client.get("/api/cv").json()
    assert len(after["items"]) == len(before["items"]) + 1 and after["words"] > before["words"]
    assert any(i["kind"] == "entry" for i in after["items"])
    # the interview prompt now carries the added experience
    s = client.post("/api/interview/sessions", json={"mode": "text"}).json()
    from app.db import session_scope
    from app.models import InterviewSession
    with session_scope() as db:
        assert "Teaching Assistant" in db.get(InterviewSession, s["id"]).system_prompt
    assert client.post("/api/cv/entries", json={"title": "x", "details": "short"}).status_code == 422


def test_profiles_add_remove_and_suggestions(client):
    client.post("/api/auth/login", json={"username": "demo", "password": "123"})
    ps = client.get("/api/profiles").json()
    active = [p for p in ps if p["active"]][0]
    new = client.post("/api/profiles", json={"label": "Policy research", "role_family": "policy analyst",
                                              "locations": ["Washington, DC"], "job_type": "Full-time"}).json()
    assert new["label"] == "Policy research" and len(client.get("/api/profiles").json()) == len(ps) + 1
    client.delete(f"/api/profiles/{active['id']}")  # removing the active one promotes another
    after = client.get("/api/profiles").json()
    assert sum(p["active"] for p in after) == 1 and active["id"] not in [p["id"] for p in after]
    r = client.get("/api/profiles/suggested").json()  # AI unavailable in tests → graceful message
    assert r["items"] == [] and r["reason"]


def test_billing_overview_upgrade_cancel_resume(client):
    client.post("/api/auth/signup", json={"username": "billme", "password": "Str0ng-enough"})
    o = client.get("/api/billing").json()
    assert o["tier"] == "free" and o["provider"] == "stub" and o["history"] == []
    client.post("/api/billing/checkout")
    o = client.get("/api/billing").json()
    assert o["tier"] == "pro" and o["renewsAt"] and o["canCancel"] and o["history"][0]["label"] == "Pro started"
    c = client.post("/api/billing/cancel").json()
    o = client.get("/api/billing").json()
    assert o["tier"] == "pro" and o["cancelAt"] == c["cancelAt"] and o["canResume"] and not o["renewsAt"]  # still Pro until period end
    client.post("/api/billing/resume")
    o = client.get("/api/billing").json()
    assert o["renewsAt"] and o["canCancel"] and [h["kind"] for h in o["history"]][:2] == ["cancel_undone", "cancel_scheduled"]
    assert client.post("/api/billing/resume").status_code == 409


def test_pro_only_messages_never_say_free_account(client):
    r = client.post("/api/interview/sessions", json={})  # guest
    assert r.status_code == 401 and "Pro feature" in r.json()["detail"] and "free account" not in r.json()["detail"]
    client.post("/api/auth/login", json={"username": "free", "password": "123"})
    r = client.post("/api/interview/sessions", json={})
    assert r.status_code == 402 and r.json()["detail"] == "Mock interviewing is a Pro feature."


def test_interview_is_capped_at_ten_minutes(client):
    from datetime import timedelta

    from app.db import session_scope
    from app.models import InterviewSession
    client.post("/api/auth/login", json={"username": "demo", "password": "123"})
    sid = client.post("/api/interview/sessions", json={"mode": "text"}).json()["id"]
    client.post(f"/api/interview/sessions/{sid}/reply", json={})
    client.post(f"/api/interview/sessions/{sid}/reply", json={"answer": "I built a Python pipeline."})
    with session_scope() as db:
        s = db.get(InterviewSession, sid)
        s.started_at = s.started_at - timedelta(minutes=15)  # pretend 15 minutes passed
    r = client.post(f"/api/interview/sessions/{sid}/reply", json={"answer": "late answer"})
    assert r.status_code == 409 and "10 minutes" in r.json()["detail"]
    done = client.post(f"/api/interview/sessions/{sid}/complete").json()
    assert done["wrap"][2]["v"] == "10:00"  # duration is capped


def test_stay_logged_in_cookie_and_sign_out_everywhere(client):
    r = client.post("/api/auth/login", json={"username": "free", "password": "123", "remember": False})
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=lax" in sc and "max-age" not in sc  # browser-session cookie
    r = client.post("/api/auth/login", json={"username": "free", "password": "123", "remember": True})
    assert "max-age=2592000" in r.headers["set-cookie"].lower()  # 30 days
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app) as other:  # a second device
        other.post("/api/auth/login", json={"username": "free", "password": "123", "remember": True})
        assert other.get("/api/me").json()["tier"] == "free"
        assert client.post("/api/auth/logout-all").json()["sessions_ended"] >= 2
        assert other.get("/api/me").json()["tier"] == "guest"  # revoked everywhere
    from app.db import session_scope
    from app.models import AuthSession
    with session_scope() as db:  # tokens are stored hashed, never raw
        assert all(len(s.token_hash) == 64 for s in db.query(AuthSession).all())


def test_shared_demo_accounts_cannot_change_plan(client):
    client.post("/api/auth/login", json={"username": "free", "password": "123"})
    r = client.post("/api/billing/checkout")
    assert r.status_code == 409 and "managed" in r.json()["detail"]
    assert client.get("/api/me").json()["tier"] == "free"


def test_signup_rules(client):
    bad = [("admin", "Str0ng-enough"), ("demo", "Str0ng-enough"), ("alice", "password123"), ("alice", "alice-is-me1"), ("alice", "aaaaaaaa")]
    for u, p in bad:
        assert client.post("/api/auth/signup", json={"username": u, "password": p}).status_code == 422, (u, p)
    assert client.post("/api/auth/signup", json={"username": "alice", "password": "short"}).status_code == 422


def test_payments_disabled_by_default(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "billing_provider", "disabled")
    client.post("/api/auth/signup", json={"username": "wantspro", "password": "Str0ng-enough"})
    r = client.post("/api/billing/checkout")
    assert r.status_code == 503 and "not been charged" in r.json()["detail"]
    assert client.get("/api/me").json()["tier"] == "free"


def test_change_password(client):
    client.post("/api/auth/signup", json={"username": "pwchange", "password": "First-pass-1"})
    assert client.post("/api/auth/password", json={"current": "wrong-one", "new": "Second-pass-2"}).status_code == 403
    assert client.post("/api/auth/password", json={"current": "First-pass-1", "new": "password123"}).status_code == 422
    assert client.post("/api/auth/password", json={"current": "First-pass-1", "new": "Second-pass-2"}).json()["ok"]
    assert client.get("/api/me").json()["username"] == "pwchange"  # still signed in on this device
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={"username": "pwchange", "password": "First-pass-1"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "pwchange", "password": "Second-pass-2"}).status_code == 200
    client.post("/api/auth/login", json={"username": "demo", "password": "123"})
    assert client.post("/api/auth/password", json={"current": "123", "new": "Another-pass-3"}).status_code == 409


def test_team_accounts_from_env_and_no_admin_http(client, monkeypatch):
    from app import db as dbmod
    from app.config import get_settings
    from app.security.passwords import hash_password
    assert client.get("/api/admin/users").status_code in (404, 405)  # no HTTP admin surface at all
    entry = f"teammate1:{hash_password('Team-mate-pass1')}:pro,teammate2:{hash_password('Team-mate-pass2')}:free,bad:plaintext:pro"
    monkeypatch.setattr(get_settings(), "team_accounts", entry)
    with dbmod.SessionLocal() as db:
        dbmod._sync_team_accounts(db)
        db.commit()
    assert client.post("/api/auth/login", json={"username": "teammate1", "password": "Team-mate-pass1"}).json()["tier"] == "pro"
    assert client.post("/api/auth/login", json={"username": "bad", "password": "plaintext"}).status_code == 401  # plain text ignored
    r = client.post("/api/auth/password", json={"current": "Team-mate-pass1", "new": "Changed-pass-9"})
    assert r.status_code == 409 and "team admin" in r.json()["detail"]
    assert client.post("/api/auth/signup", json={"username": "teammate2", "password": "Str0ng-enough"}).status_code == 422


def test_cli_creates_lists_and_deletes(monkeypatch, capsys):
    from app import cli
    pw = iter(["Cli-made-pass1", "Cli-made-pass1"])
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": next(pw))
    cli.main(["create-user", "groupmate", "pro"])
    cli.main(["list-users"])
    out = capsys.readouterr().out
    assert "Created groupmate (pro)" in out and "groupmate" in out and "(managed)" in out
    cli.main(["delete-user", "groupmate"])
    assert "Deleted groupmate" in capsys.readouterr().out
