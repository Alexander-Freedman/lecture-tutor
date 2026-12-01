"""agent tests with a scripted fake claude: no api key, no network"""

from types import SimpleNamespace as NS

import pytest

from tutor.agent import Tutor
from tutor.memory import build_service


def text(t):
    return NS(type="text", text=t)


def tool(name, args, id="t1"):
    return NS(type="tool_use", name=name, input=args, id=id)


class FakeClaude:
    """returns scripted responses in order and records what it was sent"""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []
        self.beta = NS(messages=NS(create=self.create))

    def create(self, **kwargs):
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})  # snapshot: history keeps growing
        content, stop = self.responses.pop(0)
        return NS(content=content, stop_reason=stop)


QUIZ = {"questions": [
    {"type": "mcq", "prompt": "What makes an algorithm correct?", "choices": ["fast", "right for every input"],
     "answer": "right for every input", "hint": "think about every input", "explanation": "yes, every input",
     "concept": "correctness", "citation_label": "Lecture 1, 0:12"},
    {"type": "short", "prompt": "Name the O() idea.", "answer": "asymptotic analysis", "accept": ["asymptotic"],
     "hint": "it starts with a", "explanation": "asymptotic analysis", "concept": "asymptotic notation"},
]}


@pytest.fixture
def make_tutor(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # logs go to a temp folder
    monkeypatch.setenv("TUTOR_CONTENT_VECTORS", "0")
    return lambda *responses: Tutor(client=FakeClaude(*responses), memory=build_service("memory"))


def test_reply_cites_the_passages_it_searched(make_tutor):
    t = make_tutor(
        ([tool("search_course_content", {"query": "what is an algorithm"})], "tool_use"),
        ([text("An algorithm solves every input. (CITE)")], "end_turn"),
    )
    out = t.chat("s1", "mit-6006-s20", "what is an algorithm?")
    assert out["citations"], "search hits should become citations"
    assert {"label", "url", "lesson_id", "start_sec", "page"} <= set(out["citations"][0])
    sent = t.client.calls[1]["messages"]
    assert sent[-1]["content"][0]["type"] == "tool_result"  # tool output went back to claude


def test_quiz_answers_stay_on_the_server(make_tutor):
    t = make_tutor(([tool("create_quiz", QUIZ)], "tool_use"), ([text("Here's a quiz.")], "end_turn"))
    out = t.chat("s1", "mit-6006-s20", "quiz me")
    q1, q2 = out["quiz"]["questions"]
    assert "answer" not in q1 and "accept" not in q2 and q1["choices"] == ["fast", "right for every input"]

    quiz_id = out["quiz"]["quiz_id"]
    assert t.check_answer("s1", quiz_id, "q1", "fast")["correct"] is False
    assert t.check_answer("s1", quiz_id, "q1", "Right for every input")["correct"] is True
    assert t.check_answer("s1", quiz_id, "q2", "it's asymptotic analysis")["correct"] is True
    assert "correctness" in t.memory.session("s1", "mit-6006-s20").progress()


def test_students_cant_check_each_others_quizzes(make_tutor):
    t = make_tutor(([tool("create_quiz", QUIZ)], "tool_use"), ([text("ok")], "end_turn"))
    quiz_id = t.chat("alice", "mit-6006-s20", "quiz me")["quiz"]["quiz_id"]
    assert t.check_answer("bob", quiz_id, "q1", "fast") is None


def test_tool_errors_go_back_to_claude(make_tutor):
    t = make_tutor(([tool("no_such_tool", {})], "tool_use"), ([text("sorry")], "end_turn"))
    assert t.chat("s1", "mit-6006-s20", "hi")["reply"] == "sorry"
    assert t.client.calls[1]["messages"][-1]["content"][0]["is_error"] is True


def test_memory_is_in_the_prompt(make_tutor):
    t = make_tutor(([text("hello")], "end_turn"))
    t.memory.session("s1", "mit-6006-s20").save_note("Wants examples first", kind="preference")
    t.chat("s1", "mit-6006-s20", "hi")
    assert "Wants examples first" in t.client.calls[0]["system"][1]["text"]


def test_flashcards_and_contract_shape(make_tutor):
    cards = {"cards": [{"front": "What is O(n)?", "back": "linear growth"}]}
    t = make_tutor(([tool("create_flashcards", cards)], "tool_use"), ([text("Here you go.")], "end_turn"))
    out = t.chat("s1", "mit-6006-s20", "flashcards please")
    assert set(out) >= {"reply", "citations", "quiz", "flashcards", "suggestions", "message_id"}
    assert out["flashcards"][0]["front"] == "What is O(n)?" and out["quiz"] is None


def test_http_routes(make_tutor):
    from fastapi.testclient import TestClient

    from tutor.agent import server

    server._tutor = make_tutor(([tool("create_quiz", QUIZ)], "tool_use"), ([text("quiz time")], "end_turn"))
    http = TestClient(server.app)
    assert "mit-6006-s20" in {c["course_id"] for c in http.get("/courses?student_id=s1").json()}
    out = http.post("/chat", json={"student_id": "s1", "course_id": "mit-6006-s20", "message": "quiz me"}).json()
    check = {"student_id": "s1", "quiz_id": out["quiz"]["quiz_id"], "question_id": "q1", "answer": "fast"}
    assert http.post("/check_answer", json=check).json()["correct"] is False
    assert http.post("/check_answer", json={**check, "student_id": "eve"}).status_code == 404
    assert http.post("/chat", json={"student_id": "s1", "course_id": "nope", "message": "hi"}).status_code == 404
