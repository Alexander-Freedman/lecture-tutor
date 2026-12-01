"""the http server the chat page talks to (readme contract 2)

    python -m tutor.agent serve        # http://localhost:8000
"""

import os

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from tutor.memory.view import render_html, snapshot

from . import tools
from .loop import Tutor, log

app = FastAPI(title="lecture tutor")
app.add_middleware(  # let the page (another address) call this server
    CORSMiddleware,
    allow_origins=os.environ.get("TUTOR_WEB_ORIGINS", "http://localhost:8765,http://127.0.0.1:8765").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)
_tutor: Tutor | None = None


def tutor() -> Tutor:
    global _tutor
    _tutor = _tutor or Tutor()  # created on first use, so the server starts without a key
    return _tutor


class ChatIn(BaseModel):
    student_id: str
    course_id: str
    message: str


class AnswerIn(BaseModel):
    student_id: str
    quiz_id: str
    question_id: str
    answer: str


class FeedbackIn(BaseModel):
    student_id: str
    course_id: str
    message_id: str
    rating: str | None = None


@app.get("/courses")
def courses(student_id: str):
    return tools.courses()


@app.post("/chat")
def chat(body: ChatIn):
    if body.course_id not in {c["course_id"] for c in tools.courses()}:
        raise HTTPException(404, "unknown course")
    if not body.message.strip():
        raise HTTPException(400, "empty message")
    try:
        return tutor().chat(body.student_id, body.course_id, body.message)
    except Exception as e:  # e.g. no api credits: send a clear message instead of a bare 500
        raise HTTPException(502, f"the model call failed: {e}") from e


@app.post("/check_answer")
def check_answer(body: AnswerIn):
    result = tutor().check_answer(body.student_id, body.quiz_id, body.question_id, body.answer)
    if result is None:
        raise HTTPException(404, "unknown quiz or question")
    return result


@app.post("/feedback")
def feedback(body: FeedbackIn):
    log({"student": body.student_id, "course": body.course_id, "message_id": body.message_id, "rating": body.rating})
    return {"ok": True}


# what the tutor remembers about a student (tutor/memory/view.py). open /memory/view?student_id=s123 in a browser.
def _memory_snapshot(student_id: str) -> dict:
    return snapshot(tutor().memory, student_id, [c["course_id"] for c in tools.courses()])


@app.get("/memory")
def memory(student_id: str):
    return _memory_snapshot(student_id)


@app.get("/memory/view", response_class=HTMLResponse)
def memory_view(student_id: str = "s123"):
    titles = {c["course_id"]: c["title"] for c in tools.courses()}
    return render_html(_memory_snapshot(student_id), titles)
