"""quiz results and mastery, per student per course

mastery is a count that must be exact and update on every answer, so it is never written by an llm:
- ProgressStore: a sqlite table (local mem0, and in-memory for tests)
- Mem0ProgressStore: one record per concept in hosted mem0, counts kept in its metadata and changed with
  update(). used with MEMORY_BACKEND=mem0-platform so nothing is stored on this machine.
"""

import sqlite3
import time
from pathlib import Path

from .backends import PROGRESS
from .types import ConceptProgress

RECENT_WINDOW = 5

_SCHEMA = """
create table if not exists results (
    student_id  text not null,
    course_id   text not null,
    concept     text not null,
    question_id text,
    correct     integer not null,
    at          real not null
);
create index if not exists results_scope on results (student_id, course_id, concept);
"""


class ProgressStore:
    def __init__(self, path: str | Path = ":memory:"):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.executescript(_SCHEMA)

    def record(self, student_id: str, course_id: str, concept: str, correct: bool,
               question_id: str | None = None) -> None:
        self._db.execute(
            "insert into results values (?, ?, ?, ?, ?, ?)",
            (student_id, course_id, _norm(concept), question_id, int(bool(correct)), time.time()),
        )
        self._db.commit()

    def get(self, student_id: str, course_id: str) -> dict[str, ConceptProgress]:
        rows = self._db.execute(
            "select concept, correct from results where student_id = ? and course_id = ? order by at, rowid",
            (student_id, course_id),
        ).fetchall()
        out: dict[str, ConceptProgress] = {}
        for concept, correct in rows:
            p = out.setdefault(concept, ConceptProgress(concept))
            p.attempts += 1
            p.correct += correct
            p.last_correct = bool(correct)
            p.recent = (p.recent + [bool(correct)])[-RECENT_WINDOW:]
        return out

    def weak(self, student_id: str, course_id: str, limit: int = 5) -> list[ConceptProgress]:
        """concepts tried but not mastered, worst first"""
        tried = [p for p in self.get(student_id, course_id).values() if not p.mastered]
        return sorted(tried, key=lambda p: (p.accuracy, -p.attempts))[:limit]

    def forget_student(self, student_id: str) -> None:
        self._db.execute("delete from results where student_id = ?", (student_id,))
        self._db.commit()


def _norm(concept: str) -> str:
    return " ".join(concept.lower().split())


class Mem0ProgressStore:
    """same methods as ProgressStore, kept in hosted mem0 (MemoryClient). one record per student + course +
    concept, with metadata {kind: "progress", course_id, concept, attempts, correct, recent}. keeps totals and
    the last RECENT_WINDOW results, not every answer. two answers to the same concept at the same instant could
    lose one count; fine for a tutor, not for grading."""

    def __init__(self, client):
        self._m = client

    def _rows(self, student_id: str, course_id: str, concept: str | None = None) -> list[dict]:
        parts = [{"user_id": student_id}, {"metadata": {"kind": PROGRESS}}, {"metadata": {"course_id": course_id}}]
        if concept is not None:
            parts.append({"metadata": {"concept": concept}})
        return self._m.get_all(filters={"AND": parts}, page_size=200).get("results", [])

    def record(self, student_id: str, course_id: str, concept: str, correct: bool,
               question_id: str | None = None) -> None:
        concept = _norm(concept)
        rows = self._rows(student_id, course_id, concept)
        if rows:
            p = _from_meta(rows[0]["metadata"])
            _add(p, bool(correct))
            self._m.update(rows[0]["id"], metadata=_to_meta(p, course_id))
        else:
            p = ConceptProgress(concept)
            _add(p, bool(correct))
            self._m.add(f"Quiz progress: {concept}", user_id=student_id, infer=False,
                        metadata=_to_meta(p, course_id))

    def get(self, student_id: str, course_id: str) -> dict[str, ConceptProgress]:
        out = {}
        for row in self._rows(student_id, course_id):
            p = _from_meta(row.get("metadata") or {})
            out[p.concept] = p
        return out

    weak = ProgressStore.weak

    def forget_student(self, student_id: str) -> None:
        rows = self._m.get_all(filters={"AND": [{"user_id": student_id}, {"metadata": {"kind": PROGRESS}}]},
                               page_size=200).get("results", [])
        for row in rows:
            self._m.delete(row["id"])


def _add(p: ConceptProgress, correct: bool) -> None:
    p.attempts += 1
    p.correct += int(correct)
    p.last_correct = correct
    p.recent = (p.recent + [correct])[-RECENT_WINDOW:]


def _to_meta(p: ConceptProgress, course_id: str) -> dict:
    return {"kind": PROGRESS, "course_id": course_id, "concept": p.concept, "attempts": p.attempts,
            "correct": p.correct, "recent": [int(r) for r in p.recent]}


def _from_meta(meta: dict) -> ConceptProgress:
    """mem0 hands numbers back as strings after an add and as numbers after an update: accept both"""
    recent = [bool(int(r)) for r in meta.get("recent") or []]
    return ConceptProgress(concept=meta.get("concept", ""), attempts=int(meta.get("attempts") or 0),
                           correct=int(meta.get("correct") or 0), last_correct=recent[-1] if recent else None,
                           recent=recent)
