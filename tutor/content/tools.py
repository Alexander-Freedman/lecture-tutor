"""Course-content tools for the agent backend's tool-use loop (same pattern as tutor/memory/tools.py).

The agent loop (tutor/agent/loop.py) adds CONTENT_TOOLS to the model's tools and routes these names to dispatch().
None of them take a course_id: the session's course is passed to dispatch(), so the model can only
read the course the chat is locked to.
"""

from __future__ import annotations

from tutor.content import get_chunk, get_material, list_courses, search_course_content

CONTENT_TOOLS = [
    {
        "name": "search_course_content",
        "description": (
            "Search this course's lecture material: what the instructor said (with a video timestamp), "
            "the lecture notes and the slides (with a page). Use it before explaining, quizzing or making "
            "flashcards on course material, and cite the label of every result you rely on, e.g. "
            "'Lecture 2, 23:47'. Phrase the query as the topic or question itself."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Topic or question, e.g. 'what area MT does'"},
                "types": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["video", "pdf", "slide"]},
                    "description": "Only these kinds of material (default: all)",
                },
                "k": {"type": "integer", "minimum": 1, "maximum": 10, "description": "How many results (default 5)"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_material",
        "description": (
            "Overview of this course's lessons: titles, instructor, video length and how many pages of notes "
            "or slides each has. Give a lesson_id for one lesson, or leave it out to list them all."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"lesson_id": {"type": "string", "description": "e.g. 'lec02'"}},
        },
    },
    {
        "name": "get_chunk",
        "description": (
            "Read one passage of the course material by its chunk id (from search results), e.g. to see what "
            "came right before or after a result: the id's last number counts up through the lesson."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"chunk_id": {"type": "string", "description": "e.g. 'mit-913-s19:lec02:0031'"}},
            "required": ["chunk_id"],
        },
    },
]

CONTENT_TOOL_NAMES = {t["name"] for t in CONTENT_TOOLS}


def citation(chunk: dict) -> dict:
    """The README's chat-response citation object for one chunk (what the chat page renders).

    `url` already points at the spot: the video at `#t=<start_sec>`, or the PDF at `#page=<page>`.
    """
    src = chunk["source"]
    url = src["url"]
    if src["type"] == "video" and src["start_sec"] is not None:
        url = f"{url}#t={src['start_sec']}"
    elif src["page"] is not None and url.lower().endswith(".pdf"):
        url = f"{url}#page={src['page']}"  # browsers' PDF viewers open at that page
    return {
        "label": src["label"],
        "url": url,
        "lesson_id": chunk["lesson_id"],
        "start_sec": src["start_sec"],
        "page": src["page"],
    }


def _format(chunk: dict) -> str:
    c = citation(chunk)
    return f"[{c['label']}] ({chunk['source']['type']}, chunk {chunk['chunk_id']}, {c['url']})\n{chunk['text']}"


def _overview(material: dict) -> str:
    lines = [f"{material['lesson_id']}: {material['title']} ({material['instructor']})"]
    for s in material["sources"]:
        if s["type"] == "video":
            minutes = s["duration_sec"] // 60
            lines.append(f"  video, {minutes} min, {len(s['chunk_ids'])} passages")
        else:
            lines.append(f"  {s['title']}: {s['pages']} pages")
    return "\n".join(lines)


def dispatch(name: str, args: dict, course_id: str) -> str:
    """Run one content tool for the session's course and return the text the model sees."""
    if name == "search_course_content":
        k = max(1, min(int(args.get("k") or 5), 10))
        results = search_course_content(course_id, args.get("query", ""), k=k, types=args.get("types") or None)
        if not results:
            return "no matching course material found"
        return "\n\n".join(_format(r) for r in results)

    if name == "get_material":
        lesson_id = args.get("lesson_id")
        if lesson_id:
            material = get_material(course_id, lesson_id)
            return _overview(material) if material else f"no lesson {lesson_id!r} in this course"
        course = next((c for c in list_courses() if c["course_id"] == course_id), None)
        if course is None:
            return "this course has no material yet"
        overviews = [_overview(get_material(course_id, ls["lesson_id"])) for ls in course["lessons"]]
        return f"{course['title']}\n" + "\n".join(overviews)

    if name == "get_chunk":
        chunk_id = str(args.get("chunk_id", ""))
        chunk = get_chunk(chunk_id) if chunk_id.startswith(f"{course_id}:") else None
        return _format(chunk) if chunk else f"no passage {chunk_id!r} in this course"

    raise KeyError(f"not a content tool: {name}")
