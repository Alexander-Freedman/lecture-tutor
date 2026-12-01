"""chat transcripts per student, so a returning student sees their earlier chats and /admin can read them

- InMemoryChats: for MEMORY_BACKEND=memory and tests
- JsonlChats: a file under MEMORY_HOME, for local mem0
- Mem0Chats: hosted mem0, one record per turn stored word for word (infer=False) with metadata kind "chat".
  the memory backend filters kind "chat" out, so transcripts never show up as things we know about the student.
"""

import json
import threading
import time
from pathlib import Path

from .backends import CHAT, STUDENT

_PREFIX, _JOIN = "Student: ", "\nTutor: "


def _turn(course_id: str, message: str, reply: str, at: float) -> dict:
    return {"course_id": course_id, "message": message, "reply": reply, "at": at}


def _keep(turns: list[dict], course_id: str | None) -> list[dict]:
    rows = [t for t in turns if course_id is None or t["course_id"] == course_id]
    return sorted(rows, key=lambda t: t["at"])


class InMemoryChats:
    def __init__(self):
        self._turns: dict[str, list[dict]] = {}

    def add(self, student_id, course_id, message, reply):
        self._turns.setdefault(student_id, []).append(_turn(course_id, message, reply, time.time()))

    def get(self, student_id, course_id=None):
        return _keep(self._turns.get(student_id, []), course_id)

    def register(self, student_id):
        self._turns.setdefault(student_id, [])

    def students(self):
        return sorted(self._turns)

    def forget_student(self, student_id):
        self._turns.pop(student_id, None)


class JsonlChats:
    def __init__(self, path: str | Path):
        self._path = Path(path)
        self._lock = threading.Lock()

    def _all(self) -> list[dict]:
        if not self._path.exists():
            return []
        with self._path.open(encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def add(self, student_id, course_id, message, reply):
        self._path.parent.mkdir(parents=True, exist_ok=True)
        row = {"student_id": student_id, **_turn(course_id, message, reply, time.time())}
        with self._lock, self._path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")

    def get(self, student_id, course_id=None):
        return _keep([r for r in self._all() if r["student_id"] == student_id and "message" in r], course_id)

    def register(self, student_id):
        if student_id not in self.students():
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._lock, self._path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"student_id": student_id, "joined": time.time()}) + "\n")

    def students(self):
        return sorted({r["student_id"] for r in self._all()})

    def forget_student(self, student_id):
        with self._lock:
            rows = [r for r in self._all() if r["student_id"] != student_id]
            self._path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


class Mem0Chats:
    """the transcript is readable on the mem0 dashboard ("Student: ...\\nTutor: ..."); student_len in the metadata
    splits it back exactly, whatever the message contains"""

    def __init__(self, client):
        self._m = client

    def add(self, student_id, course_id, message, reply):
        message, reply = message.strip(), reply.strip()  # mem0 trims trailing whitespace anyway
        self._m.add(f"{_PREFIX}{message}{_JOIN}{reply}", user_id=student_id, infer=False,
                    metadata={"kind": CHAT, "course_id": course_id, "at": time.time(), "student_len": len(message)})

    def get(self, student_id, course_id=None):
        parts = [{"user_id": student_id}, {"metadata": {"kind": CHAT}}]
        if course_id is not None:
            parts.append({"metadata": {"course_id": course_id}})
        rows = self._m.get_all(filters={"AND": parts}, page_size=500).get("results", [])
        return _keep([self._parse(r) for r in rows], None)

    @staticmethod
    def _parse(row: dict) -> dict:
        meta, text = row.get("metadata") or {}, row.get("memory", "")
        body = text[len(_PREFIX):] if text.startswith(_PREFIX) else text
        n = int(meta.get("student_len") or 0)
        if body[n:].startswith(_JOIN):
            message, reply = body[:n], body[n + len(_JOIN):]
        else:  # written some other way: best effort
            message, _, reply = body.partition(_JOIN)
        return _turn(meta.get("course_id", ""), message, reply, float(meta.get("at") or 0))

    def register(self, student_id):
        """a new student shows up in the picker and /admin before their first message"""
        if not self._m.get_all(filters={"user_id": student_id}, page_size=1).get("results"):
            self._m.add(f"Student {student_id} joined", user_id=student_id, infer=False,
                        metadata={"kind": STUDENT, "at": time.time()})

    def students(self):
        """every student with any record. mem0's users() list lags behind by minutes, so ask the records"""
        names, page = set(), 1
        while True:
            res = self._m.get_all(filters={"user_id": "*"}, page=page, page_size=1000)
            names |= {r["user_id"] for r in res.get("results", []) if r.get("user_id")}
            if not res.get("next"):
                return sorted(names)
            page += 1

    def forget_student(self, student_id):
        rows = self._m.get_all(filters={"AND": [{"user_id": student_id}, {"metadata": {"kind": CHAT}}]},
                               page_size=500).get("results", [])
        for row in rows:
            self._m.delete(row["id"])
