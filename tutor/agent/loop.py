"""the tutor: openai tool-calling loop + memory + course search, shaped into readme contract 2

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

DEFAULT_MODEL = "gpt-5.4-mini"  # ~4-5s per answer vs ~17-29s for gpt-5-mini; override with TUTOR_MODEL


def as_openai(tool: dict) -> dict:
    """the team's tool lists use {name, description, input_schema}; openai wants this shape"""
    return {"type": "function", "function": {"name": tool["name"], "description": tool["description"],
                                             "parameters": tool["input_schema"]}}


TOOLS = [as_openai(t) for t in CONTENT_TOOLS + MEMORY_TOOLS + student.STUDENT_TOOLS]
SUGGESTIONS = ["Explain that with an example", "Quiz me on this", "Make flashcards"]
LOG = Path("logs") / "chats.jsonl"
EARLIER_TURNS = 10  # saved turns loaded back into the conversation when a student returns


class Tutor:
    """one per server; keeps each student's conversation per course"""

    def __init__(self, client=None, memory=None, model=None):
        if client is None:
            import openai

            client = openai.OpenAI()  # reads OPENAI_API_KEY
        self.client = client
        self.memory = memory or build_service()
        self.model = model or os.environ.get("TUTOR_MODEL") or DEFAULT_MODEL
        # luna models only take tool calls with reasoning off; TUTOR_REASONING_EFFORT overrides for any model
        effort = os.environ.get("TUTOR_REASONING_EFFORT") or ("none" if "luna" in self.model else "")
        self.extra = {"reasoning_effort": effort} if effort else {}
        self.max_turns = int(os.environ.get("TUTOR_MAX_TURNS") or 12)
        self.quizzes = student.Quizzes()
        self.histories: dict[tuple[str, str], list] = {}

    def chat(self, student_id: str, course_id: str, message: str) -> dict:
        mem = self.memory.session(student_id, course_id)  # locked to this student + course
        if (student_id, course_id) not in self.histories:  # first message since the server started: pick up
            self.histories[(student_id, course_id)] = self._earlier_turns(student_id, course_id)
        history = self.histories[(student_id, course_id)]
        history.append({"role": "user", "content": message})
        system = {"role": "system",
                  "content": f"{SYSTEM_PROMPT}\nWhat we know about this student:\n{mem.context_block(message)}"}
        turn = {"pool": {}, "quiz": None, "cards": [], "open": None, "saved": [], "tools": []}  # what this produced

        for _ in range(self.max_turns):
            msg = self.client.chat.completions.create(
                model=self.model, messages=[system, *history], tools=TOOLS, max_completion_tokens=8000, **self.extra,
            ).choices[0].message
            calls = msg.tool_calls or []
            entry = {"role": "assistant", "content": msg.content or ""}
            if calls:
                entry["tool_calls"] = [{"id": c.id, "type": "function",
                                        "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                       for c in calls]
            history.append(entry)
            if not calls:
                break
            history += [self._run(c, student_id, course_id, mem, turn) for c in calls]  # one tool message per call
        else:
            msg = None

        reply = (msg.content or "").strip() if msg else "Sorry, that took too many steps. Could you ask more simply?"
        if msg and msg.refusal:
            reply = "Sorry, I can't help with that one."
        if reply:
            turn["saved"] += [m.text for m in mem.remember_turn(message, reply)]  # what memory pulled out
            try:
                self.memory.chats.add(student_id, course_id, message, reply)
            except Exception as e:  # noqa: BLE001  a lost transcript must not lose the reply
                log({"student": student_id, "course": course_id, "error": f"saving chat: {e}"})
        out = self._shape(reply, turn, student_id, course_id)
        log({"student": student_id, "course": course_id, "message": message, "reply": reply, "tools": turn["tools"]})
        return out

    def _earlier_turns(self, student_id: str, course_id: str) -> list[dict]:
        """the last few saved turns as plain messages, so the model remembers the conversation after a restart"""
        try:
            turns = self.memory.chats.get(student_id, course_id)[-EARLIER_TURNS:]
        except Exception:  # noqa: BLE001
            return []
        out = []
        for t in turns:
            out += [{"role": "user", "content": t["message"]}, {"role": "assistant", "content": t["reply"]}]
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

    def _run(self, call, student_id: str, course_id: str, mem, turn: dict) -> dict:
        """run one tool call; errors go back to the model as text so it can recover"""
        name = call.function.name
        turn["tools"].append(name)
        try:
            args = json.loads(call.function.arguments or "{}")
            if name in CONTENT_TOOL_NAMES:
                text = content_dispatch(name, args, course_id)
                if name == "search_course_content":  # keep the hits so the reply can cite them
                    for hit in search_course_content(course_id, args.get("query", ""), k=args.get("k") or 5,
                                                     types=args.get("types") or None):
                        turn["pool"].setdefault(hit["source"]["label"], citation(hit))
            elif name in MEMORY_TOOL_NAMES:
                text = memory_dispatch(name, args, mem)
                if name == "save_student_note":
                    turn["saved"].append(args["note"])
            elif name == "create_quiz":
                turn["quiz"] = args["questions"]
                text = f"showing the student {len(args['questions'])} question(s); don't reveal the answers"
            elif name == "create_flashcards":
                turn["cards"] = args["cards"]
                text = f"showing the student {len(args['cards'])} flashcards"
            elif name == "show_video":
                cite = student.video_citation(course_id, args.get("lesson_id"), args.get("start_sec"))
                if cite:
                    turn["open"] = cite
                    turn["pool"][cite["label"]] = cite
                text = f"opened {cite['label']} on the student's screen" if cite else "no video for that lesson"
            else:
                text = student.dispatch(name, args, course_id)
        except Exception as e:  # noqa: BLE001
            text = f"error: {type(e).__name__}: {e}"
        return {"role": "tool", "tool_call_id": call.id, "content": text}

    def _shape(self, reply: str, turn: dict, student_id: str, course_id: str) -> dict:
        """build the response the page expects (readme contract 2)"""
        pool = turn["pool"]
        labels = [label for label in pool if label in reply]
        if turn["open"] and turn["open"]["label"] not in labels:
            labels.insert(0, turn["open"]["label"])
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
                "open": turn["open"],  # a citation the page opens right away (show_video)
                "memory_updated": list(dict.fromkeys(turn["saved"])),  # new things remembered, for "memory updated"
                "suggestions": SUGGESTIONS, "message_id": f"m_{uuid.uuid4().hex[:10]}"}


def log(event: dict) -> None:
    """one json line per event in logs/chats.jsonl (git-ignored), for the research side"""
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"time": time.time(), **event}) + "\n")
