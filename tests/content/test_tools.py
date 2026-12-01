"""The agent-facing tools: course-locked, readable output, README citation shape."""

import pytest

from tutor.content import get_chunk
from tutor.content.tools import CONTENT_TOOL_NAMES, CONTENT_TOOLS, citation, dispatch


def test_tool_list():
    assert CONTENT_TOOL_NAMES == {"search_course_content", "get_material", "get_chunk"}
    for tool in CONTENT_TOOLS:
        assert "course_id" not in tool["input_schema"].get("properties", {})  # course comes from the session


def test_search_tool_shows_labels_and_links():
    out = dispatch("search_course_content", {"query": "area MT motion", "k": 3}, "mit-913-s19")
    assert out.count("[Lecture 2") == 3
    assert "https://" in out


def test_search_tool_nothing_found():
    assert dispatch("search_course_content", {"query": "the of"}, "mit-913-s19") == "no matching course material found"


def test_get_material_tool():
    one = dispatch("get_material", {"lesson_id": "lec02"}, "mit-913-s19")
    assert "Neuroanatomy" in one and "50 min" in one and "19 pages" in one
    every = dispatch("get_material", {}, "mit-6006-s20")
    assert every.startswith("MIT 6.006") and "lec01" in every
    assert "no lesson" in dispatch("get_material", {"lesson_id": "lec99"}, "mit-913-s19")


def test_get_chunk_tool_is_locked_to_the_session_course():
    assert "Lecture 2" in dispatch("get_chunk", {"chunk_id": "mit-913-s19:lec02:0030"}, "mit-913-s19")
    other = dispatch("get_chunk", {"chunk_id": "mit-913-s19:lec02:0030"}, "mit-6006-s20")
    assert other.startswith("no passage")


def test_citation_shape():
    video = citation(get_chunk("mit-913-s19:lec02:0030"))
    assert set(video) == {"label", "url", "lesson_id", "start_sec", "page"}
    assert video["url"].endswith(f"#t={video['start_sec']}") and video["page"] is None
    slide = citation(get_chunk("mit-913-s19:lec02:0070"))
    assert slide["page"] and slide["start_sec"] is None and "#t=" not in slide["url"]
    assert slide["url"].endswith(f".pdf#page={slide['page']}")  # opens the PDF at that page
    notes = citation(get_chunk("mit-6006-s20:lec01:0042"))
    assert notes["url"].endswith(f".pdf#page={notes['page']}")


def test_unknown_tool():
    with pytest.raises(KeyError):
        dispatch("delete_everything", {}, "mit-913-s19")
