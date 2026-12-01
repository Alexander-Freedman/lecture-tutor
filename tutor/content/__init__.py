"""Course content pipeline (Mentee A): the functions the agent calls.

Contract 1 (see README): every search result is

    {"chunk_id", "course_id", "lesson_id", "text",
     "source": {"type", "title", "url", "start_sec", "end_sec", "page", "label"},
     "score"}

with `start_sec`/`end_sec` set for "video" chunks and `page` set for "pdf"/"slide" chunks.
Search needs only the standard library; with fastembed installed it also matches by meaning.
For the agent loop, use CONTENT_TOOLS + dispatch from tutor.content.tools (see README.md here).
"""

from __future__ import annotations

from tutor.content import store

__all__ = ["get_chunk", "get_material", "list_courses", "search_course_content"]


def search_course_content(
    course_id: str,
    query: str,
    k: int = 5,
    lesson_id: str | None = None,
    types: list[str] | None = None,
) -> list[dict]:
    """Best-matching chunks for `query`, best first, `score` in 0..1 (1.0 = top hit).

    Optional filters: `lesson_id`, and `types` (any of "video", "pdf", "slide").
    Unknown course or a query with no usable words -> [].
    """
    return store.search(course_id, query, k=k, lesson_id=lesson_id, types=types)


def get_material(course_id: str, lesson_id: str) -> dict | None:
    """Lesson metadata, its sources (each with ordered chunk_ids) and all chunk_ids in order.

    Unknown course or lesson -> None.
    """
    return store.material(course_id, lesson_id)


def get_chunk(chunk_id: str) -> dict | None:
    """One chunk in the search-result shape (`score` is None). Unknown id -> None."""
    return store.chunk_by_id(chunk_id)


def list_courses() -> list[dict]:
    """Every built course: [{"course_id", "title", "lessons": [{"lesson_id", "title"}]}]."""
    return store.courses()
