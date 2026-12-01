"""student-facing tools: quizzes, flashcards, and mock grades/deadlines

quiz answers stay on the server. the page only gets the questions and asks /check_answer.
"""

import uuid

from tutor.content import list_courses

STUDENT_TOOLS = [
    {
        "name": "create_quiz",
        "description": (
            "Show the student a short quiz as interactive cards. Base every question on course passages you "
            "searched. The answers stay hidden on the server and are checked when the student answers."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "questions": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 5,
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {"type": "string", "enum": ["mcq", "short"]},
                            "prompt": {"type": "string"},
                            "choices": {"type": "array", "items": {"type": "string"},
                                        "description": "mcq only: 3-4 choices"},
                            "answer": {"type": "string",
                                       "description": "mcq: the exact right choice; short: a model answer"},
                            "accept": {"type": "array", "items": {"type": "string"},
                                       "description": "short only: words or phrases that count as right"},
                            "hint": {"type": "string", "description": "shown after a wrong answer; never the answer"},
                            "explanation": {"type": "string", "description": "shown after a right answer"},
                            "concept": {"type": "string", "description": "concept tested, e.g. 'asymptotic notation'"},
                            "citation_label": {"type": "string", "description": "label of the passage it's based on"},
                        },
                        "required": ["type", "prompt", "answer", "hint", "explanation", "concept"],
                    },
                }
            },
            "required": ["questions"],
        },
    },
    {
        "name": "create_flashcards",
        "description": "Show the student flashcards as interactive cards. Base them on course passages you searched.",
        "input_schema": {
            "type": "object",
            "properties": {
                "cards": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 10,
                    "items": {
                        "type": "object",
                        "properties": {
                            "front": {"type": "string"},
                            "back": {"type": "string"},
                            "citation_label": {"type": "string"},
                        },
                        "required": ["front", "back"],
                    },
                }
            },
            "required": ["cards"],
        },
    },
    {"name": "list_my_courses", "description": "The student's courses that have a tutor.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "get_grades", "description": "The student's grades in this course (from canvas).",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "get_upcoming_deadlines", "description": "Upcoming due dates in this course (from canvas).",
     "input_schema": {"type": "object", "properties": {}}},
]

STUDENT_TOOL_NAMES = {t["name"] for t in STUDENT_TOOLS}

# mock canvas data until the canvas api wrapper exists
MOCK_GRADES = {
    "mit-6006-s20": [("Problem set 1", "18/20"), ("Quiz 1", "not graded yet")],
    "mit-913-s19": [("Reading response 1", "9/10")],
}
MOCK_DEADLINES = {
    "mit-6006-s20": [("Problem set 2", "Fri, Dec 5, 11:59pm")],
    "mit-913-s19": [("Reading response 2", "Thu, Dec 4, 11:59pm")],
}


def courses() -> list[dict]:
    """every course with built material (enrollment is mocked: everyone takes everything)"""
    return [{"course_id": c["course_id"], "title": c["title"]} for c in list_courses()]


class Quizzes:
    """answer keys, kept per student so nobody can check someone else's quiz"""

    def __init__(self):
        self._quizzes: dict[str, dict] = {}

    def add(self, student_id: str, course_id: str, questions: list[dict]) -> str:
        quiz_id = f"q_{uuid.uuid4().hex[:8]}"
        qs = [{**q, "id": f"q{i + 1}"} for i, q in enumerate(questions)]
        self._quizzes[quiz_id] = {"student_id": student_id, "course_id": course_id, "questions": qs}
        return quiz_id

    def question(self, student_id: str, quiz_id: str, question_id: str) -> tuple[str, dict] | None:
        quiz = self._quizzes.get(quiz_id)
        if not quiz or quiz["student_id"] != student_id:
            return None
        q = next((q for q in quiz["questions"] if q["id"] == question_id), None)
        return (quiz["course_id"], q) if q else None


def is_correct(question: dict, answer: str) -> bool:
    given = " ".join(answer.lower().split())
    if question["type"] == "mcq":
        return given == " ".join(question["answer"].lower().split())
    accepted = question.get("accept") or [question["answer"]]
    return any(a.lower().strip() in given for a in accepted if a.strip())


def dispatch(name: str, args: dict, course_id: str) -> str:
    """the canvas-style tools; create_quiz / create_flashcards are handled in the loop"""
    if name == "list_my_courses":
        return "\n".join(f"{c['course_id']}: {c['title']}" for c in courses()) or "no courses"
    if name == "get_grades":
        return "\n".join(f"{n}: {g}" for n, g in MOCK_GRADES.get(course_id, [])) or "no grades yet"
    if name == "get_upcoming_deadlines":
        return "\n".join(f"{n}: due {d}" for n, d in MOCK_DEADLINES.get(course_id, [])) or "nothing due soon"
    raise KeyError(f"not a student tool: {name}")
