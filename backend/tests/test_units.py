from app.ai.keypool import KeyPool, NoHealthyKeyError
from app.interview.persona import Persona
from app.interview.service import count_fillers
from app.match import keyword as kw
from app.rag.store import pack, top_k
from app.resume.structure import bullets, chunk, split_sections
from app.security.entitlements import features_for
from tests.conftest import JD, RESUME


class E(Exception):
    def __init__(self, code):
        self.code = code


def test_keypool_round_robin_and_cooldown():
    t = [0.0]
    p = KeyPool("TEXT", ["k1", "k2", "k3"], "round_robin", 60, clock=lambda: t[0])
    assert [p.call(lambda k: k) for _ in range(4)] == ["k1", "k2", "k3", "k1"]

    def fail_k2(k):
        if k == "k2":
            raise E(429)
        return k
    assert p.call(fail_k2) == "k3"  # k2 cooled, moved on
    assert p.status()[1]["state"] == "cooling"
    t[0] = 61
    assert p.status()[1]["state"] == "ok"


def test_keypool_disables_bad_key_and_reraises_other_errors():
    p = KeyPool("TEXT", ["k1", "k2"], "failover")
    assert p.call(lambda k: (_ for _ in ()).throw(E(401)) if k == "k1" else k) == "k2"
    assert p.status()[0]["state"] == "disabled"
    try:
        p.call(lambda k: (_ for _ in ()).throw(E(500)))
        raise AssertionError
    except E as e:
        assert e.code == 500


def test_keypool_exhausted_and_empty():
    p = KeyPool("TEXT", ["k1"], cooldown_s=30, clock=lambda: 0)
    try:
        p.call(lambda k: (_ for _ in ()).throw(E(429)))
    except NoHealthyKeyError as e:
        assert e.retry_in_s == 30
    try:
        KeyPool("LIVE", []).acquire()
    except NoHealthyKeyError as e:
        assert e.retry_in_s is None
    assert "SECRET" not in str(KeyPool("X", ["AIzaSECRETxyz1"]).status())


def test_sections_and_bullets():
    s = split_sections(RESUME)
    assert {"education", "experience", "projects", "skills"} <= set(s)
    b = bullets(s["experience"])
    assert len(b) == 3 and b[0].startswith("Responsible")
    assert all(c.section != "header" for c in chunk(s))  # contact info never becomes evidence


def test_keyword_report_shape_and_score():
    r = kw.keyword_report(RESUME, JD)
    have = {t["term"] for t in r["terms"] if t["kind"] == "have"}
    miss = {t["term"] for t in r["terms"] if t["kind"] == "miss"}
    assert {"SQL", "Python", "Excel", "statistics"} <= have
    assert {"Tableau", "dbt"} <= miss
    assert 0 < r["matchPct"] < 100
    assert "".join(s["t"] for s in r["segments"]) == JD  # segments reassemble the JD exactly
    assert {b["k"] for b in r["breakdown"]} == {"Required terms", "All terms", "Bonus terms"}


def test_fillers():
    c = count_fillers(["So um I basically, like, built it. I like Python.", "Uh you know, sort of."])
    assert c.get("um") == 1 and c.get("basically") == 1 and c.get("uh") == 1
    assert c.get("like") == 1  # "I like Python" is not a filler


def test_persona_matches_prototype_wording():
    p = Persona(harsh=3, tech=1, formal=2, follow=0, pace=2)
    assert p.name == "The Critical Project Reviewer"
    assert p.line == "Formal and structured. One follow-up per answer. Moves on quickly."


def test_entitlements():
    assert "resume.keyword" in features_for("guest") and "jobs.save" not in features_for("guest")
    assert "jobs.save" in features_for("free") and "jobs.rank" not in features_for("free")
    assert {"jobs.rank", "interview.voice", "resume.ai"} <= features_for("pro")


def test_vector_top_k():
    rows = []
    for v in ([1, 0, 0], [0, 1, 0], [0.9, 0.1, 0]):
        o = type("R", (), {})()
        o.embedding, o.norm = pack(v)
        rows.append(o)
    hits = top_k([1, 0, 0], rows, k=2)
    assert hits[0][1] is rows[0] and hits[1][1] is rows[2]


def test_team_accounts_tolerates_pasted_formats():
    from app.config import parse_team_accounts

    h = "scrypt$16384$8$1$" + "ab" * 16 + "$" + "cd" * 32
    for raw in (f"Alex:{h}:pro", f'"alex:{h}:pro"', f"'alex:{h}:PRO'", f"alex : {h} : pro",
                f"x:{h}:pro\nalex:{h}:pro", f"x:{h}:pro, alex:{h}:pro", f"x:{h}:pro;alex:{h}:pro"):
        ok, bad = parse_team_accounts(raw)
        assert ("alex", h, "pro") in ok and not bad, raw
    ok, bad = parse_team_accounts(f"alex:plaintext:pro,bob:{h}:gold,cy:scrypt6384{h[12:]}:pro,dee:{h.replace('$8$1', '')}:pro")
    assert not ok and [b.split()[0] for b in bad] == ["alex", "bob", "cy", "dee"]


def test_console_entry_logs_in(client, monkeypatch, capsys):
    """The exact line `app.cli team-entry` prints, put in TEAM_ACCOUNTS, must sign in with that password."""
    from app import cli, db
    from app.config import get_settings

    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": "Corr3ct-horse-77")
    cli.main(["team-entry", "Teammate1", "pro"])
    line = next(x for x in capsys.readouterr().out.splitlines() if x.startswith("teammate1:"))
    monkeypatch.setenv("TEAM_ACCOUNTS", f'"{line}"')
    get_settings.cache_clear()
    db._ready = False
    db.init_db()
    r = client.post("/api/auth/login", json={"username": "Teammate1", "password": "Corr3ct-horse-77"})
    assert r.status_code == 200 and r.json()["tier"] == "pro"
    assert client.post("/api/auth/login", json={"username": "teammate1", "password": "wrong-one-99"}).status_code == 401
