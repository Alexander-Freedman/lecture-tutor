"""Meaning-based search: paraphrases with few shared words still find the right passage."""

import re

import pytest

from tutor.content import search_course_content, vectors

needs_vectors = pytest.mark.skipif(not vectors.enabled(), reason="install the content extra (fastembed)")


def found(results, pattern, top):
    return any(re.search(pattern, r["text"], re.IGNORECASE) for r in results[:top])


@needs_vectors
@pytest.mark.parametrize(
    "course_id,question,pattern,top",
    [
        # keyword-only search ranks the right passage 32nd / 6th / 14th for the first three
        ("mit-913-s19", "how much energy the brain uses", r"watts", 3),
        ("mit-913-s19", "person who lost the ability to feel afraid", r"amygdala|fear", 3),
        ("mit-913-s19", "tiny electrical pulses neurons send", r"spike|fires|action potential", 10),
        ("mit-6006-s20", "more people than days in a year", r"pigeon|365", 3),
    ],
)
def test_paraphrases_find_the_passage(course_id, question, pattern, top):
    assert found(search_course_content(course_id, question, k=top), pattern, top)


def test_keyword_only_fallback(monkeypatch):
    monkeypatch.setenv("TUTOR_CONTENT_VECTORS", "0")
    assert not vectors.enabled()
    hits = search_course_content("mit-913-s19", "hippocampus", k=3)
    assert hits and hits[0]["score"] == 1.0
    assert "hippocamp" in hits[0]["text"].lower()
