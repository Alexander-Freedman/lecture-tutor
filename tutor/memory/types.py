"""data shapes the memory module hands to the agent backend"""

from dataclasses import dataclass, field


@dataclass
class MemoryItem:
    """one thing we remember about a student"""

    id: str
    text: str                      # "Prefers a worked example before the definition"
    kind: str = "fact"             # "preference" | "fact" | "misconception" | "goal"
    course_id: str | None = None   # None = about the student in general (follows them to every course)
    score: float | None = None     # search relevance, when it came from recall()


@dataclass
class ConceptProgress:
    """how a student is doing on one concept in one course"""

    concept: str
    attempts: int = 0
    correct: int = 0
    last_correct: bool | None = None
    recent: list[bool] = field(default_factory=list)  # last few results, oldest first

    @property
    def mastered(self) -> bool:
        # simple, explainable rule for the MVP: at least 3 tries and the last 3 all correct
        return len(self.recent) >= 3 and all(self.recent[-3:])

    @property
    def accuracy(self) -> float:
        return self.correct / self.attempts if self.attempts else 0.0
