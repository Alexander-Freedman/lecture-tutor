"""the tutor: claude tool-use loop + memory + course search, shaped into readme contract 2

    tutor = Tutor()
    tutor.chat("s123", "mit-6006-s20", "quiz me on big o")      # -> {reply, citations, quiz, flashcards, ...}
    tutor.check_answer("s123", quiz_id, "q1", "O(n)")           # -> {correct, feedback, citations}
"""

import json
import os
import time
import uuid
from pathlib import Path

from tutor.content import search_course_content
from tutor.content.tools import CONTENT_TOOL_NAMES, CONTENT_TOOLS, citation
from tutor.content.tools import dispatch as content_dispatch
from tutor.memory import MEMORY_TOOL_NAMES, MEMORY_TOOLS, build_service
from tutor.memory import dispatch as memory_dispatch

from . import tools as student
from .prompts import SYSTEM_PROMPT

DEFAULT_MODEL = "claude-opus-5-5"
TOOLS = CONTENT_TOOLS + MEMORY_TOOLS + student.STUDENT_TOOLS
SUGGESTIONS = ["Explain that with an example", "Quiz me on this", "Make flashcards"]
LOG = Path("logs") / "chats.jsonl"


class Tutor:
    """one per server; keeps each student's conversation per course"""

    def __init__(self, client=None, memory=None, model=None):
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self.client = client
        self.memory = memory or build_service()
        self.model = model or os.environ.get("TUTOR_MODEL") or DEFAULT_MODEL
        self.max_turns = int(os.environ.get("TUTOR_MAX_TURNS") or 12)
        self.quizzes = student.Quizzes()
        self.histories: dict[tuple[str, str], list] = {}

    def chat(self, student_id: str, course_id: str, message: str) -> dict:
        mem = self.memory.session(student_id, course_id)  # locked to this student + course
        history = self.histories.setdefault((student_id, course_id), [])
        history.append({"role": "user", "content": message})
        system = [
            {"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": "What we know about this student:\n" + mem.context_block(message)},
        ]
        turn = {"pool": {}, "quiz": None, "cards": [], "tools": []}  # what this message produced

        for _ in range(self.max_turns):
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=system,
                tools=TOOLS,
                messages=history,
                output_config={"effort": "medium"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",  # if a safety check declines, retry on a fallback model
            )
            history.append({"role": "assistant", "content": response.content})
            if response.stop_reason != "tool_use":
                break
            results = [self._run(b, student_id, course_id, mem, turn) for b in response.content if b.type == "tool_use"]
            history.append({"role": "user", "content": results})  # all results in one message
        else:
            response = None

        reply = "".join(b.text for b in response.content if b.type == "text").strip() if response else ""
        if not response:
            reply = "Sorry, that took too many steps. Could you ask in a simpler way?"
        elif response.stop_reason == "refusal":
            reply = "Sorry, I can't help with that one."
        if reply:
            mem.remember_turn(message, reply)
        out = self._shape(reply, turn, student_id, course_id)
        log({"student": student_id, "course": course_id, "message": message, "reply": reply, "tools": turn["tools"]})
        return out

    def check_answer(self, student_id: str, quiz_id: str, question_id: str, answer: str) -> dict | None:
        found = self.quizzes.question(student_id, quiz_id, question_id)
        if not found:
            return None  # unknown quiz, or someone else's
        course_id, q = found
        correct = student.is_correct(q, answer)
        self.memory.session(student_id, course_id).record_result(q["concept"], correct, f"{quiz_id}:{question_id}")
        log({"student": student_id, "course": course_id, "quiz": quiz_id, "question": question_id, "correct": correct})
        return {
            "correct": correct,
            "feedback": q["explanation"] if correct else q["hint"],
            "citations": [q["citation"]] if q.get("citation") else [],
        }

    def _run(self, block, student_id: str, course_id: str, mem, turn: dict) -> dict:
        """run one tool call; errors go back to claude as text so it can recover"""
        name, args = block.name, block.input
        turn["tools"].append(name)
        try:
            if name in CONTENT_TOOL_NAMES:
                text = content_dispatch(name, args, course_id)
                if name == "search_course_content":  # keep the hits so the reply can cite them
                    for hit in search_course_content(course_id, args.get("query", ""), k=args.get("k") or 5,
                                                     types=args.get("types") or None):
                        turn["pool"].setdefault(hit["source"]["label"], citation(hit))
            elif name in MEMORY_TOOL_NAMES:
                text = memory_dispatch(name, args, mem)
            elif name == "create_quiz":
                turn["quiz"] = args["questions"]
                text = f"showing the student {len(args['questions'])} question(s); don't reveal the answers"
            elif name == "create_flashcards":
                turn["cards"] = args["cards"]
                text = f"showing the student {len(args['cards'])} flashcards"
            else:
                text = student.dispatch(name, args, course_id)
            return {"type": "tool_result", "tool_use_id": block.id, "content": text}
        except Exception as e:  # noqa: BLE001
            return {"type": "tool_result", "tool_use_id": block.id, "content": f"{type(e).__name__}: {e}",
                    "is_error": True}

    def _shape(self, reply: str, turn: dict, student_id: str, course_id: str) -> dict:
        """build the response the page expects (readme contract 2)"""
        pool = turn["pool"]
        labels = [label for label in pool if label in reply]
        for item in (turn["quiz"] or []) + turn["cards"]:
            label = item.get("citation_label")
            if label in pool and label not in labels:
                labels.append(label)
        if not labels:
            labels = list(pool)[:3]  # it read these even if it forgot to cite them
        citations = [pool[label] for label in labels]
        index = {label: i for i, label in enumerate(labels)}

        quiz = None
        if turn["quiz"]:
            for q in turn["quiz"]:
                q["citation"] = pool.get(q.get("citation_label"))
            quiz_id = self.quizzes.add(student_id, course_id, turn["quiz"])
            quiz = {"quiz_id": quiz_id, "questions": [
                {"id": f"q{i + 1}", "type": q["type"], "prompt": q["prompt"], "choices": q.get("choices"),
                 "citation_index": index.get(q.get("citation_label"))}
                for i, q in enumerate(turn["quiz"])
            ]}
        cards = [{"front": c["front"], "back": c["back"], "citation_index": index.get(c.get("citation_label"))}
                 for c in turn["cards"]]
        return {"reply": reply, "citations": citations, "quiz": quiz, "flashcards": cards,
                "suggestions": SUGGESTIONS, "message_id": f"m_{uuid.uuid4().hex[:10]}"}


def log(event: dict) -> None:
    """one json line per event in logs/chats.jsonl (git-ignored), for the research side"""
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"time": time.time(), **event}) + "\n")
