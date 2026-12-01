"""the hosted demo around the chat page: one site password, a student picker and an /admin view

SITE_PASSWORD in .env turns the password on for every page and endpoint. without it (local work) nothing asks.
the picked student is a cookie the page reads; it is a demo login, not real authentication.
"""

import hashlib
import hmac
import html
import os
import re
import time
from datetime import datetime

AUTH_COOKIE, STUDENT_COOKIE = "tutor_auth", "tutor_student"
OPEN_PATHS = {"/login", "/favicon.svg", "/healthz"}


def password() -> str:
    return os.environ.get("SITE_PASSWORD", "").strip()


def token(pw: str) -> str:
    """what the auth cookie holds: changes when the password changes, so old cookies stop working"""
    return hmac.new(f"lecture-tutor:{pw}".encode(), b"site", hashlib.sha256).hexdigest()


def signed_in(cookie: str | None) -> bool:
    pw = password()
    return not pw or (cookie is not None and hmac.compare_digest(cookie, token(pw)))


def check_password(given: str) -> bool:
    pw = password()
    ok = bool(pw) and hmac.compare_digest(given.encode(), pw.encode())
    if not ok:
        time.sleep(0.5)  # slows guessing
    return ok


def safe_next(path: str | None) -> str:
    """only paths on this site, so the login can't be used to bounce people elsewhere"""
    if path and path.startswith("/") and not path.startswith("//") and "\\" not in path:
        return path
    return "/"


def slug(name: str) -> str:
    """a student id from a typed name: 'Maria Lopez' -> 'maria-lopez'"""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]


# ---------------------------------------------------------------------------------------------------------------
e = html.escape

CSS = """
:root{--bg:#fff;--ink:#1f2328;--muted:#6b7280;--line:#e5e7eb;--soft:#f6f7f9;--accent:#2b6cb0;--bad:#b42318;--ok:#15803d}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:920px;margin:0 auto;padding:40px 16px}
main.narrow{max-width:420px;padding-top:12vh}
h1{font-size:24px;margin:0 0 6px}h2{font-size:18px;margin:32px 0 10px}h3{font-size:15px;margin:20px 0 8px}
p{margin:0 0 12px}.muted{color:var(--muted)}a{color:var(--accent)}
input,button{font:inherit}
input[type=text],input[type=password]{width:100%;padding:10px 12px;border:1px solid var(--line);border-radius:6px;
  background:var(--bg);color:var(--ink)}
input:focus{outline:2px solid var(--accent);outline-offset:1px}
button{padding:10px 16px;border:1px solid var(--accent);border-radius:6px;background:var(--accent);color:#fff;
  cursor:pointer;transition:opacity .15s}
button:hover{opacity:.88}button.plain{background:var(--bg);color:var(--ink);border-color:var(--line)}
.row{display:flex;gap:8px;margin-top:12px}.row input{flex:1}
.error{color:var(--bad);margin-top:10px}
.students{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:10px;margin-top:12px}
.students button{width:100%;text-align:left;background:var(--bg);color:var(--ink);border-color:var(--line);
  padding:12px 14px}
.students button:hover{border-color:var(--accent);opacity:1}
table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:8px;border-bottom:1px solid var(--line);
  vertical-align:top}th{font-size:13px;color:var(--muted);font-weight:600}
.kind{font-size:12px;color:var(--muted)}
details{border:1px solid var(--line);border-radius:6px;margin:8px 0;padding:0 12px}
summary{cursor:pointer;padding:10px 0;font-weight:600}
.turn{border-top:1px solid var(--line);padding:10px 0}.turn .who{font-size:12px;color:var(--muted)}
.turn .text{white-space:pre-wrap}.turn .student{background:var(--soft);padding:8px 10px;border-radius:6px;
  margin:4px 0 8px}
.top{display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap}
"""

FAVICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" '
           'fill="#2b6cb0"/><path d="M9 21.5V12a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2h-8.5z" fill="none" '
           'stroke="#fff" stroke-width="2" stroke-linejoin="round"/></svg>')


def page(title: str, body: str, narrow: bool = False) -> str:
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8>"
            f"<meta name=viewport content='width=device-width, initial-scale=1'><title>{e(title)}</title>"
            f"<link rel=icon href='/favicon.svg' type='image/svg+xml'><style>{CSS}</style></head>"
            f"<body><main class='{'narrow' if narrow else ''}'>{body}</main></body></html>")


def login_page(next_path: str, failed: bool = False) -> str:
    error = "<p class=error>That password is not right.</p>" if failed else ""
    return page("Lecture Tutor", f"""
<h1>Lecture Tutor</h1><p class=muted>Enter the demo password to continue.</p>
<form method=post action=/login>
  <input type=hidden name=next value="{e(next_path)}">
  <input type=password name=password placeholder=Password autofocus autocomplete=current-password required>
  <div class=row><button type=submit>Continue</button></div>{error}
</form>""", narrow=True)


def students_page(students: list[str], current: str | None, error: str = "") -> str:
    existing = "".join(
        f"<form method=post action=/students><input type=hidden name=student_id value=\"{e(s)}\">"
        f"<button type=submit>{e(s)}{' (current)' if s == current else ''}</button></form>"
        for s in students
    ) or "<p class=muted>No students yet. Start with a new one.</p>"
    err = f"<p class=error>{e(error)}</p>" if error else ""
    return page("Choose a student", f"""
<div class=top><h1>Who is studying?</h1><a href=/logout>Sign out</a></div>
<p class=muted>Each student has their own memory: preferences, quiz progress and chats, kept in Mem0.</p>
<h2>New student</h2>
<form method=post action=/students><div class=row>
  <input type=text name=name placeholder="Name, e.g. Maria Lopez" maxlength=60 required>
  <button type=submit>Start</button></div>{err}</form>
<h2>Existing students</h2><div class=students>{existing}</div>""")


def admin_index(students: list[str]) -> str:
    rows = "".join(f"<tr><td><a href='/admin/students/{e(s)}'>{e(s)}</a></td></tr>" for s in students)
    table = f"<table><tr><th>Student</th></tr>{rows}</table>" if rows else "<p class=muted>No students yet.</p>"
    return page("Admin", f"""
<div class=top><h1>Admin</h1><span><a href=/>Tutor</a> &middot; <a href=/students>Students</a></span></div>
<p class=muted>{len(students)} students. Open one to see what the tutor remembers and their chats.</p>{table}""")


def admin_student(snap: dict, chats: list[dict], titles: dict[str, str]) -> str:
    sid = snap["student_id"]
    if snap["memories"]:
        mem_rows = "".join(
            f"<tr><td>{e(m['text'])}</td><td class=kind>{e(m['kind'])}</td>"
            f"<td>{e(titles.get(m['course_id'], m['course_id']))}</td></tr>" for m in snap["memories"])
        memories = f"<table><tr><th>Memory</th><th>Kind</th><th>Applies to</th></tr>{mem_rows}</table>"
    else:
        memories = "<p class=muted>Nothing remembered yet.</p>"

    progress = ""
    for course_id, rows in snap["progress"].items():
        body = "".join(f"<tr><td>{e(r['concept'])}</td><td>{r['correct']} / {r['attempts']}</td>"
                       f"<td>{'mastered' if r['mastered'] else 'working on it'}</td></tr>" for r in rows)
        progress += (f"<h3>{e(titles.get(course_id, course_id))}</h3><table><tr><th>Concept</th><th>Correct</th>"
                     f"<th>Status</th></tr>{body}</table>")
    progress = progress or "<p class=muted>No quiz answers yet.</p>"

    by_course: dict[str, list[dict]] = {}
    for t in chats:
        by_course.setdefault(t["course_id"], []).append(t)
    transcript = "".join(
        f"<details open><summary>{e(titles.get(c, c))} &middot; {len(turns)} messages</summary>"
        + "".join(f"<div class=turn><div class=who>{_when(t['at'])}</div>"
                  f"<div class='text student'>{e(t['message'])}</div><div class=text>{e(t['reply'])}</div></div>"
                  for t in turns)
        + "</details>"
        for c, turns in by_course.items()
    ) or "<p class=muted>No chats yet.</p>"

    return page(f"{sid} | Admin", f"""
<div class=top><h1>{e(sid)}</h1><a href=/admin>All students</a></div>
<h2>What the tutor remembers</h2>{memories}
<h2>Quiz progress</h2>{progress}
<h2>Chats</h2>{transcript}""")


def _when(at: float) -> str:
    return datetime.fromtimestamp(at).strftime("%b %d, %H:%M") if at else ""
