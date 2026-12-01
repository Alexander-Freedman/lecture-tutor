"""what the tutor remembers about one student, as data or as a small html page

the chat server exposes it at /memory (json) and /memory/view (page), so you can look while the server runs.
(mem0's local store can only be opened by one program at a time, so a separate script can't read it then.)
"""

import html

from .scoped import MemoryService


def snapshot(service: MemoryService, student_id: str, course_ids: list[str]) -> dict:
    memories = service.backend.list(student_id, None)  # None = every course
    progress = {}
    for course_id in course_ids:
        rows = service.progress.get(student_id, course_id)
        if rows:
            progress[course_id] = [
                {"concept": p.concept, "correct": p.correct, "attempts": p.attempts, "mastered": p.mastered}
                for p in sorted(rows.values(), key=lambda p: p.concept)
            ]
    return {
        "student_id": student_id,
        "memories": [
            {"id": m.id, "text": m.text, "kind": m.kind, "course_id": m.course_id or "all courses"} for m in memories
        ],
        "progress": progress,
    }


def render_html(snap: dict, course_titles: dict[str, str]) -> str:
    e = html.escape
    if snap["memories"]:
        mem_rows = "".join(
            f"<tr><td>{e(m['text'])}</td><td><span class=tag>{e(m['kind'])}</span></td>"
            f"<td>{e(course_titles.get(m['course_id'], m['course_id']))}</td></tr>"
            for m in snap["memories"]
        )
        mem_html = f"<table><tr><th>Memory</th><th>Kind</th><th>Applies to</th></tr>{mem_rows}</table>"
    else:
        mem_html = ("<p class=muted>Nothing yet. Tell the tutor how you like to learn, "
                    "or what you're working toward.</p>")

    prog_html = ""
    for course_id, rows in snap["progress"].items():
        body = "".join(
            f"<tr><td>{e(r['concept'])}</td><td>{r['correct']} / {r['attempts']}</td>"
            f"<td>{'<span class=ok>mastered</span>' if r['mastered'] else 'working on it'}</td></tr>"
            for r in rows
        )
        prog_html += (f"<h3>{e(course_titles.get(course_id, course_id))}</h3>"
                      f"<table><tr><th>Concept</th><th>Correct</th><th>Status</th></tr>{body}</table>")
    if not prog_html:
        prog_html = "<p class=muted>No quiz answers yet. Take a quiz on the page and check back.</p>"

    return f"""<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width, initial-scale=1"><title>Tutor memory</title>
<style>
:root{{--bg:#fff;--ink:#1f2328;--muted:#6b7280;--line:#e5e7eb;--tag:#eef2ff;--tagink:#3730a3;--ok:#15803d}}
@media (prefers-color-scheme:dark){{:root{{--bg:#16181d;--ink:#e6e6e6;--muted:#9aa0a6;--line:#2c2f36;
--tag:#262a40;--tagink:#a5b4fc;--ok:#4ade80}}}}
body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}}
main{{max-width:860px;margin:0 auto;padding:24px 16px}}
h1{{font-size:22px;margin:0 0 4px}} h2{{font-size:17px;margin:28px 0 8px}} h3{{font-size:15px;margin:16px 0 6px}}
table{{width:100%;border-collapse:collapse}} th,td{{text-align:left;padding:8px;border-bottom:1px solid var(--line);
vertical-align:top}} th{{font-size:12px;text-transform:uppercase;color:var(--muted)}}
.tag{{background:var(--tag);color:var(--tagink);padding:1px 8px;border-radius:4px;font-size:12px}}
.muted{{color:var(--muted)}} .ok{{color:var(--ok);font-weight:600}}
button{{font:inherit;padding:6px 12px;border:1px solid var(--line);background:var(--bg);color:var(--ink);
border-radius:4px;cursor:pointer}}
</style></head><body><main>
<h1>What the tutor remembers</h1>
<p class=muted>Student <b>{e(snap['student_id'])}</b> &middot; {len(snap['memories'])} memories
&middot; <button onclick="location.reload()">Refresh</button></p>
<h2>About you</h2>{mem_html}
<h2>Quiz progress</h2>{prog_html}
</main></body></html>"""
