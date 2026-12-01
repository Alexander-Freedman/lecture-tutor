"""the memory the agent actually gets: locked to one student and one course

same idea as LeasedVault in matheusmaldaner/browser-agent. the student and course are fixed when the session
starts, so no tool call can read or write another student's memory: the model never passes a student_id at all.
"""

from .backends import MemoryBackend
from .chats import InMemoryChats
from .progress import ProgressStore
from .types import ConceptProgress, MemoryItem

KINDS = ("preference", "fact", "misconception", "goal")


class StudentMemory:
    def __init__(self, backend: MemoryBackend, progress: ProgressStore, student_id: str, course_id: str):
        if not student_id or not course_id:
            raise ValueError("a memory session needs both a student_id and a course_id")
        self._backend = backend
        self._progress = progress
        self.student_id = student_id
        self.course_id = course_id

    # ---- free-text memory (mem0) ----
    def recall(self, query: str, k: int = 5) -> list[MemoryItem]:
        """memories relevant to `query`: general ones plus this course's"""
        return self._backend.search(self.student_id, query, k, self.course_id)

    def remember_turn(self, user_message: str, assistant_message: str) -> list[MemoryItem]:
        """after each exchange: let mem0 pull out anything worth keeping about the student.
        only the student's own words go to mem0: with the reply included it saved things like
        "Assistant created flashcards", which say nothing about the student. (assistant_message is kept in the
        signature so callers don't change.)"""
        messages = [{"role": "user", "content": user_message}]
        return self._backend.add_conversation(self.student_id, self.course_id, messages)

    def save_note(self, text: str, kind: str = "preference", this_course_only: bool = False) -> MemoryItem:
        """the agent saves something explicit, e.g. 'wants hints before answers'"""
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {KINDS}")
        course = self.course_id if this_course_only else None
        return self._backend.add_note(self.student_id, text.strip(), kind, course)

    def all_memories(self) -> list[MemoryItem]:
        return self._backend.list(self.student_id, self.course_id)

    # ---- quiz results (our own table) ----
    def record_result(self, concept: str, correct: bool, question_id: str | None = None) -> None:
        self._progress.record(self.student_id, self.course_id, concept, correct, question_id)

    def progress(self) -> dict[str, ConceptProgress]:
        return self._progress.get(self.student_id, self.course_id)

    def weak_concepts(self, limit: int = 5) -> list[ConceptProgress]:
        return self._progress.weak(self.student_id, self.course_id, limit)

    # ---- for the system prompt ----
    def context_block(self, query: str, k: int = 5) -> str:
        """short text the agent backend puts in front of the model each turn"""
        lines = []
        prefs = [m for m in self.all_memories() if m.kind == "preference"]
        relevant = [m for m in self.recall(query, k) if m.id not in {p.id for p in prefs}]
        if prefs:
            lines.append("How this student likes to learn:")
            lines += [f"- {m.text}" for m in prefs[:8]]
        if relevant:
            lines.append("Relevant things we know about this student:")
            lines += [f"- {m.text}" for m in relevant]
        weak = self.weak_concepts(3)
        if weak:
            lines.append("Concepts they are still working on in this course:")
            lines += [f"- {p.concept} ({p.correct}/{p.attempts} correct)" for p in weak]
        mastered = [p.concept for p in self.progress().values() if p.mastered]
        if mastered:
            lines.append("Already mastered: " + ", ".join(sorted(mastered)))
        if not lines:
            return "No memory of this student yet."
        return "\n".join(lines)


class MemoryService:
    """one per server. hands out a StudentMemory per chat session; chats holds every student's transcripts."""

    def __init__(self, backend: MemoryBackend, progress: ProgressStore, chats=None):
        self.backend = backend
        self.progress = progress
        self.chats = chats if chats is not None else InMemoryChats()

    def session(self, student_id: str, course_id: str) -> StudentMemory:
        return StudentMemory(self.backend, self.progress, student_id, course_id)

    def forget_student(self, student_id: str) -> None:
        """delete everything about a student (they asked, or end of study)"""
        self.backend.delete_student(student_id)
        self.progress.forget_student(student_id)
        self.chats.forget_student(student_id)
