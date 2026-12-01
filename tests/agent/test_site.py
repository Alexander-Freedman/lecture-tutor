"""the hosted demo: site password, student picker, /admin, history. fake model, in-memory memory"""

import pytest

pytest.importorskip("fastapi", reason="install the agent extra to test the server")
from fastapi.testclient import TestClient  # noqa: E402
from test_agent import FakeOpenAI, text  # noqa: E402

from tutor.agent import server, site  # noqa: E402
from tutor.memory import build_service  # noqa: E402
from tutor.memory.chats import Mem0Chats  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # chat logs go to a temp folder
    monkeypatch.delenv("SITE_PASSWORD", raising=False)
    tutor = server.Tutor(client=FakeOpenAI(*[text(f"reply {i}") for i in range(10)]), memory=build_service("memory"))
    monkeypatch.setattr(server, "_tutor", tutor)
    return TestClient(server.app)


def signed_in(client, monkeypatch, pw="CipherDemo111"):
    monkeypatch.setenv("SITE_PASSWORD", pw)
    client.cookies.set(site.AUTH_COOKIE, site.token(pw))
    return client


def test_without_a_password_nothing_asks(client):
    assert client.get("/courses", params={"student_id": "s1"}).status_code == 200


def test_password_guards_pages_and_api(client, monkeypatch):
    monkeypatch.setenv("SITE_PASSWORD", "CipherDemo111")
    r = client.get("/admin", headers={"accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login?next=/admin"
    assert client.get("/courses", params={"student_id": "s1"}).status_code == 401
    chat = {"student_id": "s1", "course_id": "mit-6006-s20", "message": "hi"}
    assert client.post("/chat", json=chat).status_code == 401
    assert client.get("/login").status_code == 200


def test_health_check_needs_no_password(client, monkeypatch):
    monkeypatch.setenv("SITE_PASSWORD", "CipherDemo111")
    assert client.get("/healthz").json() == {"ok": True}


def test_login(client, monkeypatch):
    monkeypatch.setenv("SITE_PASSWORD", "CipherDemo111")
    monkeypatch.setattr(site.time, "sleep", lambda s: None)
    assert client.post("/login", data={"password": "nope", "next": "/admin"}).status_code == 401
    r = client.post("/login", data={"password": "CipherDemo111", "next": "/admin"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/admin"
    assert client.get("/courses", params={"student_id": "s1"}).status_code == 200


def test_login_only_redirects_within_the_site(client, monkeypatch):
    monkeypatch.setenv("SITE_PASSWORD", "pw")
    monkeypatch.setattr(site.time, "sleep", lambda s: None)
    for bad in ("//evil.example", "https://evil.example", "/\\evil.example"):
        r = client.post("/login", data={"password": "pw", "next": bad}, follow_redirects=False)
        assert r.headers["location"] == "/"


def test_changing_the_password_signs_everyone_out(client, monkeypatch):
    signed_in(client, monkeypatch, "old")
    monkeypatch.setenv("SITE_PASSWORD", "new")
    assert client.get("/courses", params={"student_id": "s1"}).status_code == 401


def test_page_needs_a_student_then_serves(client, monkeypatch):
    signed_in(client, monkeypatch)
    assert client.get("/", follow_redirects=False).headers["location"] == "/students"
    r = client.post("/students", data={"name": "  Maria Lopez! "}, follow_redirects=False)
    assert r.headers["location"] == "/" and client.cookies.get(site.STUDENT_COOKIE) == "maria-lopez"
    assert "Lecture Tutor" in client.get("/").text
    assert client.post("/students", data={"name": "!!!"}).status_code == 400


def test_page_talks_to_this_server(client, monkeypatch):
    signed_in(client, monkeypatch)
    js = client.get("/api.js").text
    assert "const API_BASE = location.origin;" in js and "const API_BASE = null;" not in js
    assert client.get("/styles.css").status_code == 200


def test_chats_show_in_history_picker_and_admin(client, monkeypatch):
    signed_in(client, monkeypatch)
    body = {"student_id": "maria", "course_id": "mit-6006-s20", "message": "<script>x</script> what is O(n)?"}
    assert client.post("/chat", json=body).status_code == 200
    turns = client.get("/history", params={"student_id": "maria", "course_id": "mit-6006-s20"}).json()
    assert [(t["message"], t["reply"]) for t in turns] == [(body["message"], "reply 0")]
    assert client.get("/history", params={"student_id": "maria", "course_id": "mit-913-s19"}).json() == []
    assert "maria" in client.get("/students").text and "maria" in client.get("/admin").text
    page = client.get("/admin/students/maria").text
    assert "&lt;script&gt;x&lt;/script&gt;" in page and "<script>x" not in page and "reply 0" in page


def test_returning_student_continues_the_conversation(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    memory = build_service("memory")
    server.Tutor(client=FakeOpenAI(text("an algorithm maps inputs to outputs")), memory=memory).chat(
        "maria", "mit-6006-s20", "what is an algorithm?")
    restarted = server.Tutor(client=FakeOpenAI(text("sure")), memory=memory)  # same store, empty history
    restarted.chat("maria", "mit-6006-s20", "give me an example")
    sent = [m["content"] for m in restarted.client.calls[0]["messages"][1:]]
    assert sent == ["what is an algorithm?", "an algorithm maps inputs to outputs", "give me an example"]


class FakeClient:
    def __init__(self):
        self.rows = []

    def add(self, text, user_id, infer, metadata):
        self.rows.append({"id": str(len(self.rows)), "memory": text.rstrip(), "user_id": user_id,
                          "metadata": {k: str(v) for k, v in metadata.items()}})  # mem0 hands numbers back as text

    def get_all(self, filters, page_size, page=1):
        parts = filters.get("AND", [filters])
        uid = parts[0]["user_id"]
        kind = next((p["metadata"]["kind"] for p in parts[1:] if "kind" in p.get("metadata", {})), None)
        rows = [r for r in self.rows if uid in ("*", r["user_id"]) and kind in (None, r["metadata"].get("kind"))]
        return {"results": rows[:page_size], "next": None}


def test_mem0_chats_round_trip_any_text():
    chats = Mem0Chats(FakeClient())
    tricky = "line one\nTutor: not really the tutor"
    chats.add("maria", "mit-6006-s20", tricky, "**answer**\n\n")
    chats.add("maria", "mit-6006-s20", "second", "two")
    turns = chats.get("maria")
    assert [(t["message"], t["reply"]) for t in turns] == [(tricky, "**answer**"), ("second", "two")]
    assert chats.students() == ["maria"]


def test_mem0_new_student_is_listed_before_chatting_and_has_no_turns():
    chats = Mem0Chats(FakeClient())
    chats.register("alex")
    chats.register("alex")  # picking the same name again adds nothing
    assert chats.students() == ["alex"]
    assert chats.get("alex") == []  # the marker is not a chat turn
    assert len(chats._m.rows) == 1 and chats._m.rows[0]["metadata"]["kind"] == "student"


def test_new_student_shows_in_admin_before_chatting(client, monkeypatch):
    signed_in(client, monkeypatch)
    client.post("/students", data={"name": "Alex"})
    assert "/admin/students/alex" in client.get("/admin").text
    assert "alex" in client.get("/students").text
