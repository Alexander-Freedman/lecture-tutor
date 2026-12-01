import os

import pytest

from tutor.memory import MEMORY_TOOLS, ProgressStore, build_service, dispatch


@pytest.fixture
def service():
    return build_service("memory")


def test_preference_follows_student_to_other_courses(service):
    service.session("s1", "mit-6006-s20").save_note("Wants a worked example first", kind="preference")
    brain = service.session("s1", "mit-913-s19")
    assert "Wants a worked example first" in brain.context_block("anything")


def test_what_they_say_in_chat_follows_them(service):
    service.session("s1", "mit-6006-s20").remember_turn("I learn best step by step", "Got it")
    assert service.session("s1", "mit-913-s19").recall("step by step")


def test_mem0_config_handles_openai_reasoning_models(monkeypatch):
    from tutor.memory.config import mem0_config

    monkeypatch.setenv("OPENAI_API_KEY", "x")
    monkeypatch.delenv("MEMORY_LLM_MODEL", raising=False)
    monkeypatch.delenv("TUTOR_MODEL", raising=False)
    llm = mem0_config()["llm"]["config"]
    assert llm.get("is_reasoning_model") is True and "temperature" not in llm
    monkeypatch.setenv("MEMORY_LLM_MODEL", "gpt-4o-mini")
    assert mem0_config()["llm"]["config"]["temperature"] == 0.1


def test_course_only_note_stays_in_its_course(service):
    service.session("s1", "mit-6006-s20").save_note("Confuses O and Theta", kind="misconception",
                                                     this_course_only=True)
    assert service.session("s1", "mit-6006-s20").recall("theta")
    assert not service.session("s1", "mit-913-s19").recall("theta")


def test_students_never_see_each_other(service):
    service.session("alice", "mit-6006-s20").save_note("Has an exam Friday", kind="goal")
    bob = service.session("bob", "mit-6006-s20")
    assert bob.recall("exam friday") == []
    assert bob.all_memories() == []


def test_progress_is_per_course(service):
    algo = service.session("s1", "mit-6006-s20")
    algo.record_result("Asymptotic  Notation", True)
    assert "asymptotic notation" in algo.progress()
    assert service.session("s1", "mit-913-s19").progress() == {}


def test_mastery_needs_three_correct_in_a_row():
    store = ProgressStore()
    for correct in (True, True, False, True, True):
        store.record("s1", "c1", "recursion", correct)
    assert not store.get("s1", "c1")["recursion"].mastered
    store.record("s1", "c1", "recursion", True)
    assert store.get("s1", "c1")["recursion"].mastered


def test_weak_concepts_worst_first():
    store = ProgressStore()
    store.record("s1", "c1", "a", True)
    store.record("s1", "c1", "b", False)
    store.record("s1", "c1", "b", False)
    assert [p.concept for p in store.weak("s1", "c1")] == ["b", "a"]


def test_session_requires_student_and_course(service):
    with pytest.raises(ValueError):
        service.session("", "mit-6006-s20")


def test_forget_student_removes_everything(service):
    mem = service.session("s1", "mit-6006-s20")
    mem.save_note("Likes analogies")
    mem.record_result("peak finding", True)
    service.forget_student("s1")
    assert mem.all_memories() == [] and mem.progress() == {}


def test_tools_never_take_a_student_id():
    for tool in MEMORY_TOOLS:
        assert "student_id" not in tool["input_schema"].get("properties", {})


def test_dispatch_round_trip(service):
    mem = service.session("s1", "mit-6006-s20")
    assert dispatch("save_student_note", {"note": "Prefers short answers", "kind": "preference"}, mem) == "saved"
    assert "Prefers short answers" in dispatch("recall_student", {"query": "short answers"}, mem)
    assert "1/1" in dispatch("record_result", {"concept": "Peak Finding", "correct": True}, mem)
    assert "peak finding" in dispatch("get_progress", {}, mem)


@pytest.mark.skipif(os.environ.get("MEMORY_BACKEND") != "mem0", reason="set MEMORY_BACKEND=mem0 + keys to run")
def test_mem0_backend_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORY_HOME", str(tmp_path))
    service = build_service("mem0")
    mem = service.session("it-student", "mit-6006-s20")
    mem.remember_turn("Please always give me a worked example before the definition",
                      "Sure, I'll start with an example.")
    assert mem.recall("how to explain things")


# ---- mem0 only adds; Mem0Backend._reconcile deletes what new memories replace ----
class FakeLLM:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def generate_response(self, messages, response_format=None):
        self.prompts.append(messages[0]["content"])
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class FakeMem0:
    """the slice of mem0.Memory that Mem0Backend uses: add, search, delete, llm"""

    def __init__(self, llm_reply='{"remove": []}'):
        self.store: dict[str, dict] = {}  # id -> {memory, user_id, metadata}
        self.llm = FakeLLM(llm_reply)
        self.searches = 0

    def add(self, data, user_id, metadata=None, infer=True, prompt=None):
        text = data if isinstance(data, str) else data[-1]["content"]
        mid = f"id{len(self.store) + 1}"
        self.store[mid] = {"memory": text, "user_id": user_id, "metadata": metadata or {}}
        return {"results": [{"id": mid, "memory": text, "metadata": metadata, "event": "ADD"}]}

    def search(self, query, top_k, filters):
        self.searches += 1
        hits = [{"id": i, "memory": m["memory"], "metadata": m["metadata"]}
                for i, m in self.store.items() if m["user_id"] == filters["user_id"]]
        return {"results": hits[:top_k]}

    def delete(self, memory_id):
        if memory_id not in self.store:
            raise ValueError("not found")
        del self.store[memory_id]


def _backend(reply):
    from tutor.memory.backends import Mem0Backend

    fake = FakeMem0(reply)
    return Mem0Backend(memory=fake), fake


def test_new_memory_replaces_the_one_it_contradicts():
    backend, fake = _backend('{"remove": []}')
    backend.add_note("s1", "Prefers long detailed answers", "preference", None)
    backend.add_note("s1", "Has an exam next week", "goal", None)
    fake.llm.reply = '{"remove": ["0"]}'  # old memories are numbered in the order search returned them
    backend.add_note("s1", "Wants short answers", "preference", None)
    texts = [m["memory"] for m in fake.store.values()]
    assert texts == ["Has an exam next week", "Wants short answers"]
    assert "0: Prefers long detailed answers" in fake.llm.prompts[-1]


def test_reconcile_never_deletes_the_new_memory_or_invented_ids():
    backend, fake = _backend('{"remove": []}')
    backend.add_note("s1", "Likes analogies", "preference", None)
    fake.llm.reply = '{"remove": [7, "x", null]}'  # out of range, garbage
    backend.add_note("s1", "Likes worked examples", "preference", None)
    assert len(fake.store) == 2
    assert "Likes worked examples" not in fake.llm.prompts[-1].split("New memories")[0]


def test_reconcile_only_looks_at_the_same_student():
    backend, fake = _backend('{"remove": ["0"]}')
    backend.add_note("alice", "Prefers long answers", "preference", None)  # nothing older: no llm call
    assert fake.llm.prompts == []
    backend.add_note("bob", "Wants short answers", "preference", None)
    assert fake.llm.prompts == [] and len(fake.store) == 2


def test_reconcile_failure_keeps_the_new_memory():
    backend, fake = _backend(RuntimeError("rate limited"))
    backend.add_note("s1", "Likes analogies", "preference", None)
    backend.add_note("s1", "Hates analogies", "preference", None)
    assert len(fake.store) == 2


def test_reconcile_handles_code_fenced_json():
    from tutor.memory.backends import _parse_remove

    assert _parse_remove('```json\n{"remove": ["1", 2]}\n```') == [1, 2]
    assert _parse_remove("") == []
    assert _parse_remove('["0"]') == []
