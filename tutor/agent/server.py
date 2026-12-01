"""the http server the chat page talks to (readme contract 2), and the page itself

    python -m tutor.agent serve        # http://localhost:8000 (page, student picker, /admin)
"""

import os
from pathlib import Path
from urllib.parse import parse_qs, quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from tutor.memory.view import render_html, snapshot

from . import site, tools
from .loop import Tutor, log

WEB = Path(__file__).resolve().parents[2] / "web"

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


# ---- the hosted demo: password, student picker, admin (tutor/agent/site.py) ----------------------------------
@app.middleware("http")
async def require_password(request: Request, call_next):
    """with SITE_PASSWORD set, everything but the login page needs the auth cookie"""
    if request.url.path in site.OPEN_PATHS or site.signed_in(request.cookies.get(site.AUTH_COOKIE)):
        return await call_next(request)
    if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
        target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse(f"/login?next={quote(target)}", status_code=303)
    return JSONResponse({"detail": "sign in first"}, status_code=401)


async def _form(request: Request) -> dict[str, str]:
    """a url-encoded form body, without needing python-multipart"""
    fields = parse_qs((await request.body()).decode("utf-8", "replace"))
    return {k: v[0] for k, v in fields.items()}


def _set_cookie(resp: Response, request: Request, name: str, value: str, http_only: bool) -> None:
    resp.set_cookie(name, value, max_age=60 * 60 * 24 * 30, httponly=http_only, samesite="lax",
                    secure=request.url.scheme == "https")


@app.get("/login", response_class=HTMLResponse)
def login_form(next: str = "/"):
    return site.login_page(site.safe_next(next))


@app.post("/login")
async def login(request: Request):
    form = await _form(request)
    target = site.safe_next(form.get("next"))
    if not site.check_password(form.get("password", "")):
        return HTMLResponse(site.login_page(target, failed=True), status_code=401)
    resp = RedirectResponse(target, status_code=303)
    _set_cookie(resp, request, site.AUTH_COOKIE, site.token(site.password()), http_only=True)
    return resp


@app.get("/logout")
def logout():
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(site.AUTH_COOKIE)
    resp.delete_cookie(site.STUDENT_COOKIE)
    return resp


@app.get("/healthz")
def healthz():
    """open without the password, for uptime checks and scripts/demo.sh"""
    return {"ok": True}


@app.get("/favicon.svg")
def favicon():
    return Response(site.FAVICON, media_type="image/svg+xml")


@app.get("/students", response_class=HTMLResponse)
def students_form(request: Request):
    return site.students_page(tutor().memory.chats.students(), request.cookies.get(site.STUDENT_COOKIE))


@app.post("/students")
async def pick_student(request: Request):
    form = await _form(request)
    student_id = form.get("student_id") or site.slug(form.get("name", ""))
    if not student_id:
        return HTMLResponse(site.students_page(tutor().memory.chats.students(), None,
                                               "Use at least one letter or number."), status_code=400)
    if not form.get("student_id"):  # a new name: register it so /admin lists them before they chat
        try:
            tutor().memory.chats.register(student_id)
        except Exception as e:  # noqa: BLE001  they can still chat; they appear after their first message
            log({"student": student_id, "error": f"registering student: {e}"})
    resp = RedirectResponse("/", status_code=303)
    _set_cookie(resp, request, site.STUDENT_COOKIE, student_id, http_only=False)  # the page reads it
    return resp


@app.get("/history")
def history(student_id: str, course_id: str):
    """this student's earlier turns in a course, oldest first, for the page to show on load"""
    return tutor().memory.chats.get(student_id, course_id)


@app.get("/admin", response_class=HTMLResponse)
def admin():
    return site.admin_index(tutor().memory.chats.students())


@app.get("/admin/students/{student_id}", response_class=HTMLResponse)
def admin_student(student_id: str):
    titles = {c["course_id"]: c["title"] for c in tools.courses()}
    return site.admin_student(_memory_snapshot(student_id), tutor().memory.chats.get(student_id), titles)


@app.get("/")
def index(request: Request):
    if not request.cookies.get(site.STUDENT_COOKIE):
        return RedirectResponse("/students", status_code=303)
    return FileResponse(WEB / "index.html")


@app.get("/api.js")
def api_js():
    """the page's api.js, pointed at this server instead of the fake replies"""
    code = (WEB / "api.js").read_text(encoding="utf-8")
    code = code.replace("const API_BASE = null;", "const API_BASE = location.origin;", 1)
    return Response(code, media_type="text/javascript", headers={"Cache-Control": "no-cache"})


app.mount("/", StaticFiles(directory=WEB), name="web")  # last, so the routes above win
