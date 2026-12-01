"""quiz results and mastery, per student per course

kept in our own sqlite table rather than in mem0 on purpose. mastery is a count that must be exact and update on
every answer; mem0 stores llm-written sentences and is searched by meaning, which is the wrong tool for that.
"""

import sqlite3
import time
from pathlib import Path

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
