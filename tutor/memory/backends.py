"""where free-text memories live

two backends with the same methods:
- InMemoryBackend: no API keys, no downloads. for tests and for building the agent before mem0 is set up.
- Mem0Backend: the real one. mem0 uses an LLM to pull facts worth keeping out of each conversation.

general memories (about the student, e.g. "likes worked examples") are stored with course_id "general" so they
follow the student into every course. course memories are tagged with that course.
"""

import itertools
import re
from typing import Protocol

from .types import MemoryItem

GENERAL = "general"

# what mem0 should and should not keep. appended to mem0's own extraction prompt.
TUTOR_INSTRUCTIONS = """\
You are extracting memories about a STUDENT from a tutoring conversation, so a tutor can teach them better next time.
Keep:
- how they like to be taught (e.g. wants an example first, wants shorter answers, likes analogies,
  wants hints not answers)
- relevant background (major, prior courses, what they already know)
- misconceptions or recurring confusions about specific concepts, phrased with the concept name
- goals (an upcoming exam, a topic they want to master)
Do not keep:
- what happened in this session: what the student asked for (a quiz, flashcards, an explanation) or what the
  assistant did. "User requested a quiz on X" and "Assistant created flashcards" are NOT memories;
  "User has an exam on X next week" is. If the messages contain nothing lasting about the student, keep nothing.
- the lecture content itself or the tutor's explanations
- quiz questions, answers, or scores (those are tracked elsewhere)
- labels like "visual learner" or "auditory learner"; record the concrete request instead
- anything sensitive: health, finances, contact details, passwords, grades in other classes
Write each memory as one short sentence about the student.
"""


class MemoryBackend(Protocol):
    def add_conversation(self, student_id: str, course_id: str, messages: list[dict]) -> list[MemoryItem]: ...
    def add_note(self, student_id: str, text: str, kind: str, course_id: str | None) -> MemoryItem: ...
    def search(self, student_id: str, query: str, k: int, course_id: str | None) -> list[MemoryItem]: ...
    def list(self, student_id: str, course_id: str | None) -> list[MemoryItem]: ...
    def delete_student(self, student_id: str) -> None: ...


# ---------------------------------------------------------------------------------------------------------------
class InMemoryBackend:
    """stand-in for mem0. keeps each student message as a memory and searches by word overlap."""

    def __init__(self):
        self._items: dict[str, list[MemoryItem]] = {}
        self._ids = itertools.count(1)

    def _new(self, student_id: str, text: str, kind: str, course_id: str | None) -> MemoryItem:
        item = MemoryItem(id=f"m{next(self._ids)}", text=text, kind=kind, course_id=course_id)
        self._items.setdefault(student_id, []).append(item)
        return item

    def add_conversation(self, student_id, course_id, messages):
        # like Mem0Backend: things learned in conversation follow the student to every course
        return [self._new(student_id, m["content"], "fact", None)
                for m in messages if m.get("role") == "user" and m.get("content", "").strip()]

    def add_note(self, student_id, text, kind, course_id):
        return self._new(student_id, text, kind, course_id)

    def list(self, student_id, course_id):
        return [i for i in self._items.get(student_id, []) if _visible(i, course_id)]

    def search(self, student_id, query, k, course_id):
        q = _words(query)
        scored = []
        for item in self.list(student_id, course_id):
            overlap = len(q & _words(item.text))
            if overlap:
                scored.append(MemoryItem(item.id, item.text, item.kind, item.course_id, overlap / max(len(q), 1)))
        # preferences always matter to how we teach, so they win ties
        scored.sort(key=lambda i: (i.score, i.kind == "preference"), reverse=True)
        return scored[:k]

    def delete_student(self, student_id):
        self._items.pop(student_id, None)


def _visible(item: MemoryItem, course_id: str | None) -> bool:
    return course_id is None or item.course_id in (None, course_id)


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2}


# ---------------------------------------------------------------------------------------------------------------
class Mem0Backend:
    """mem0 open-source Memory. config comes from tutor.memory.config.mem0_config()."""

    def __init__(self, config: dict):
        from mem0 import Memory  # imported here so tests without mem0 installed still run

        self._m = Memory.from_config(config)

    def add_conversation(self, student_id, course_id, messages):
        # what mem0 extracts is about the student (TUTOR_INSTRUCTIONS), so it follows them to every course.
        # the course it came from is kept as source_course. course-only notes go through add_note.
        res = self._m.add(
            messages,
            user_id=student_id,
            metadata={"course_id": GENERAL, "source_course": course_id, "kind": "fact"},
            prompt=TUTOR_INSTRUCTIONS,
        )
        return [self._item(r) for r in res.get("results", [])]

    def add_note(self, student_id, text, kind, course_id):
        res = self._m.add(
            text,
            user_id=student_id,
            metadata={"course_id": course_id or GENERAL, "kind": kind},
            infer=False,  # store exactly what the agent decided, no LLM rewrite
        )
        results = res.get("results", [])
        return self._item(results[0]) if results else MemoryItem(id="", text=text, kind=kind, course_id=course_id)

    def search(self, student_id, query, k, course_id):
        res = self._m.search(query, top_k=k, filters=self._filters(student_id, course_id))
        return [self._item(r) for r in res.get("results", [])]

    def list(self, student_id, course_id):
        res = self._m.get_all(filters=self._filters(student_id, course_id), top_k=200)
        return [self._item(r) for r in res.get("results", [])]

    def delete_student(self, student_id):
        self._m.delete_all(user_id=student_id)

    @staticmethod
    def _filters(student_id: str, course_id: str | None) -> dict:
        f: dict = {"user_id": student_id}
        if course_id is not None:
            f["course_id"] = {"in": [course_id, GENERAL]}
        return f

    @staticmethod
    def _item(r: dict) -> MemoryItem:
        meta = r.get("metadata") or {}
        course = meta.get("course_id")
        return MemoryItem(
            id=r.get("id", ""),
            text=r.get("memory", ""),
            kind=meta.get("kind", "fact"),
            course_id=None if course in (None, GENERAL) else course,
            score=r.get("score"),
        )
