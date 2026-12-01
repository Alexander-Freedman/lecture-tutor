"""Contract 1: every chunk and search result has the agreed shape and a lesson_id plus a
timestamp (video) or page (pdf/slide)."""

import re

import pytest

from tutor.content import get_chunk, get_material, list_courses, search_course_content

COURSES = {"mit-6006-s20": "lec01", "mit-913-s19": "lec02"}
RESULT_KEYS = {"chunk_id", "course_id", "lesson_id", "text", "source", "score"}
SOURCE_KEYS = {"type", "title", "url", "start_sec", "end_sec", "page", "label"}


def check_chunk(rec, material):
    assert set(rec) == RESULT_KEYS
    assert set(rec["source"]) == SOURCE_KEYS
    assert re.fullmatch(rf"{rec['course_id']}:{rec['lesson_id']}:\d{{4}}", rec["chunk_id"])
    assert rec["lesson_id"] == material["lesson_id"]
    assert rec["text"].strip()
    src = rec["source"]
    assert src["url"].startswith("https://")
    assert src["label"]
    if src["type"] == "video":
        video = next(s for s in material["sources"] if s["type"] == "video")
        assert isinstance(src["start_sec"], int) and isinstance(src["end_sec"], int)
        assert 0 <= src["start_sec"] <= src["end_sec"] <= video["duration_sec"] + 2
        assert src["page"] is None
    else:
        assert src["type"] in {"pdf", "slide"}
        doc = next(s for s in material["sources"] if s["type"] == src["type"])
        assert isinstance(src["page"], int) and 1 <= src["page"] <= doc["pages"]
        assert src["start_sec"] is None and src["end_sec"] is None
        assert src["url"].endswith(".pdf")  # the file itself, so a page link can open at that page


def test_list_courses():
    got = {c["course_id"]: [ls["lesson_id"] for ls in c["lessons"]] for c in list_courses()}
    assert got == {cid: [lid] for cid, lid in COURSES.items()}


@pytest.mark.parametrize("course_id,lesson_id", COURSES.items())
def test_every_chunk_has_lesson_and_timestamp_or_page(course_id, lesson_id):
    material = get_material(course_id, lesson_id)
    assert material["course_id"] == course_id and material["lesson_id"] == lesson_id
    per_source = [cid for s in material["sources"] for cid in s["chunk_ids"]]
    assert per_source == material["chunk_ids"]
    assert len(set(material["chunk_ids"])) == len(material["chunk_ids"]) > 0
    assert {s["type"] for s in material["sources"]} >= {"video"}
    for chunk_id in material["chunk_ids"]:
        rec = get_chunk(chunk_id)
        assert rec["score"] is None
        check_chunk(rec, material)


@pytest.mark.parametrize(
    "course_id,query",
    [
        ("mit-6006-s20", "asymptotic notation"),
        ("mit-6006-s20", "how do I prove an algorithm is correct?"),
        ("mit-913-s19", "what is a receptive field"),
        ("mit-913-s19", "white matter"),
    ],
)
def test_search_results_follow_contract(course_id, query):
    results = search_course_content(course_id, query, k=5)
    assert 1 <= len(results) <= 5
    material = get_material(course_id, COURSES[course_id])
    for rec in results:
        check_chunk(rec, material)
        assert 0.0 <= rec["score"] <= 1.0
    assert results[0]["score"] == 1.0
    scores = [r["score"] for r in results]
    assert scores == sorted(scores, reverse=True)


def test_filters():
    only_video = search_course_content("mit-913-s19", "motion", k=10, types=["video"])
    assert only_video and all(r["source"]["type"] == "video" for r in only_video)
    only_slides = search_course_content("mit-913-s19", "motion", k=10, types=["slide"])
    assert only_slides and all(r["source"]["type"] == "slide" for r in only_slides)
    assert search_course_content("mit-913-s19", "motion", lesson_id="lec99") == []
    assert len(search_course_content("mit-913-s19", "motion", k=1000)) <= 50


@pytest.mark.parametrize(
    "course_id,query",
    [
        ("no-such-course", "motion"),
        ("../mit-913-s19", "motion"),
        ("MIT-913-S19", "motion"),
        ("mit-913-s19", ""),
        ("mit-913-s19", "the of and"),  # only stopwords
        ("mit-913-s19", '") ( * -- ; :'),  # punctuation only
    ],
)
def test_unusable_input_returns_empty(course_id, query):
    assert search_course_content(course_id, query) == []


def test_fts_syntax_is_treated_as_plain_words():
    # Operators and quotes must not reach FTS5 (they would raise); the words are still searched.
    results = search_course_content("mit-913-s19", '") NEAR(motion * -- AND "', k=3)
    assert results  # no FTS5 syntax error, and "motion" is still found
    assert any("motion" in r["text"].lower() for r in results)


def test_unknown_material_and_chunk():
    assert get_material("mit-913-s19", "lec99") is None
    assert get_material("nope", "lec02") is None
    assert get_material("mit-913-s19", "../lec02") is None
    assert get_chunk("mit-913-s19:lec02:9999") is None
    assert get_chunk("garbage") is None
