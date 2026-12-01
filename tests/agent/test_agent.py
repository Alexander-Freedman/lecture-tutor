"""agent tests with a scripted fake model: no api key, no network"""

import json
from types import SimpleNamespace as NS

import pytest

from tutor.agent import Tutor
from tutor.memory import build_service


def text(t):
    return NS(content=t, tool_calls=None, refusal=None)


def tool(name, args, id="t1"):
    call = NS(id=id, type="function", function=NS(name=name, arguments=json.dumps(args)))
    return NS(content=None, tool_calls=[call], refusal=None)


class FakeOpenAI:
    """returns scripted messages in order and records what it was sent"""

    def __init__(self, *messages):
        self.messages = list(messages)
        self.calls = []
        self.chat = NS(completions=NS(create=self.create))

    def create(self, **kwargs):
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})  # snapshot: history keeps growing
        return NS(choices=[NS(message=self.messages.pop(0))])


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
    return lambda *messages: Tutor(client=FakeOpenAI(*messages), memory=build_service("memory"))


def test_tools_are_in_openai_shape(make_tutor):
    t = make_tutor(text("hi"))
    t.chat("s1", "mit-6006-s20", "hi")
    names = {x["function"]["name"] for x in t.client.calls[0]["tools"] if x["type"] == "function"}
    assert {"search_course_content", "recall_student", "create_quiz"} <= names


def test_reply_cites_the_passages_it_searched(make_tutor):
    t = make_tutor(tool("search_course_content", {"query": "what is an algorithm"}), text("Every input. (CITE)"))
    out = t.chat("s1", "mit-6006-s20", "what is an algorithm?")
    assert out["citations"], "search hits should become citations"
    assert {"label", "url", "lesson_id", "start_sec", "page"} <= set(out["citations"][0])
    sent = t.client.calls[1]["messages"]
    assert sent[-1]["role"] == "tool" and sent[-1]["tool_call_id"] == "t1"  # tool output went back to the model


def test_quiz_answers_stay_on_the_server(make_tutor):
    t = make_tutor(tool("create_quiz", QUIZ), text("Here's a quiz."))
    out = t.chat("s1", "mit-6006-s20", "quiz me")
    q1, q2 = out["quiz"]["questions"]
    assert "answer" not in q1 and "accept" not in q2 and q1["choices"] == ["fast", "right for every input"]

    quiz_id = out["quiz"]["quiz_id"]
    assert t.check_answer("s1", quiz_id, "q1", "fast")["correct"] is False
    assert t.check_answer("s1", quiz_id, "q1", "Right for every input")["correct"] is True
    assert t.check_answer("s1", quiz_id, "q2", "it's asymptotic analysis")["correct"] is True
    assert "correctness" in t.memory.session("s1", "mit-6006-s20").progress()


def test_students_cant_check_each_others_quizzes(make_tutor):
    t = make_tutor(tool("create_quiz", QUIZ), text("ok"))
    quiz_id = t.chat("alice", "mit-6006-s20", "quiz me")["quiz"]["quiz_id"]
    assert t.check_answer("bob", quiz_id, "q1", "fast") is None


def test_tool_errors_go_back_to_the_model(make_tutor):
    t = make_tutor(tool("no_such_tool", {}), text("sorry"))
    assert t.chat("s1", "mit-6006-s20", "hi")["reply"] == "sorry"
    assert t.client.calls[1]["messages"][-1]["content"].startswith("error:")


def test_memory_is_in_the_prompt(make_tutor):
    t = make_tutor(text("hello"))
    t.memory.session("s1", "mit-6006-s20").save_note("Wants examples first", kind="preference")
    t.chat("s1", "mit-6006-s20", "hi")
    system = t.client.calls[0]["messages"][0]
    assert system["role"] == "system" and "Wants examples first" in system["content"]


def test_flashcards_and_contract_shape(make_tutor):
    cards = {"cards": [{"front": "What is O(n)?", "back": "linear growth"}]}
    t = make_tutor(tool("create_flashcards", cards), text("Here you go."))
    out = t.chat("s1", "mit-6006-s20", "flashcards please")
    assert set(out) >= {"reply", "citations", "quiz", "flashcards", "suggestions", "message_id"}
    assert out["flashcards"][0]["front"] == "What is O(n)?" and out["quiz"] is None


def test_saved_notes_show_as_memory_updated(make_tutor):
    note = {"note": "Wants a worked example first", "kind": "preference"}
    t = make_tutor(tool("save_student_note", note), text("Noted!"))
    assert "Wants a worked example first" in t.chat("s1", "mit-6006-s20", "examples first please")["memory_updated"]


def test_show_video_opens_it_on_the_page(make_tutor):
    t = make_tutor(tool("show_video", {"start_sec": 562}), text("Here it is."))
    out = t.chat("s1", "mit-6006-s20", "pull up the video")
    assert out["open"]["start_sec"] == 562 and "youtube.com" in out["open"]["url"]
    assert out["citations"][0]["label"] == "Lecture 1, 9:22"


def test_http_routes(make_tutor):
    from fastapi.testclient import TestClient

    from tutor.agent import server

    server._tutor = make_tutor(tool("create_quiz", QUIZ), text("quiz time"))
    http = TestClient(server.app)
    assert "mit-6006-s20" in {c["course_id"] for c in http.get("/courses?student_id=s1").json()}
    out = http.post("/chat", json={"student_id": "s1", "course_id": "mit-6006-s20", "message": "quiz me"}).json()
    check = {"student_id": "s1", "quiz_id": out["quiz"]["quiz_id"], "question_id": "q1", "answer": "fast"}
    assert http.post("/check_answer", json=check).json()["correct"] is False
    assert http.post("/check_answer", json={**check, "student_id": "eve"}).status_code == 404
    assert http.post("/chat", json={"student_id": "s1", "course_id": "nope", "message": "hi"}).status_code == 404


def test_luna_models_get_reasoning_off(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("TUTOR_REASONING_EFFORT", raising=False)
    t = Tutor(client=FakeOpenAI(text("hi")), memory=build_service("memory"), model="gpt-5.6-luna")
    t.chat("s1", "mit-6006-s20", "hi")
    assert t.client.calls[0]["reasoning_effort"] == "none"  # luna rejects tool calls otherwise
    plain = Tutor(client=FakeOpenAI(text("hi")), memory=build_service("memory"), model="gpt-5.4-mini")
    plain.chat("s1", "mit-6006-s20", "hi")
    assert "reasoning_effort" not in plain.client.calls[0]
