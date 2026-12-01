"""Unit tests for the build steps (no PDFs or network needed)."""

from tutor.content.align import align
from tutor.content.build import clock
from tutor.content.captions import parse_vtt, timed_words
from tutor.content.chunk import SPEECH_MAX_WORDS, page_chunks, speech_chunks
from tutor.content.store import fts_query

VTT = """WEBVTT
Kind: captions
Language: en

00:00:00.000 --> 00:00:01.479
[SQUEAKING]

00:00:12.000 --> 00:00:14.000
JASON KU: Good
morning, everybody.

01:02:03.500 --> 01:02:05.500 align:start
Last words here.
"""


def test_parse_vtt():
    cues = parse_vtt(VTT)
    assert [c.text for c in cues] == ["JASON KU: Good morning, everybody.", "Last words here."]
    assert cues[0].start == 12.0 and cues[1].start == 3723.5 and cues[1].end == 3725.5


def test_align_matches_and_interpolates():
    caps = timed_words(parse_vtt(VTT))
    words = [
        "JASON",
        "KU:",
        "Good",
        "morning,",
        "everybody",
        "--",
        "extra",
        "Last",
        "words",
        "here.",
    ]
    times = align(words, caps)
    assert len(times) == len(words)
    assert times[0] == 12.0
    assert times == sorted(times)  # never goes backwards
    assert 12.0 < times[words.index("extra")] < 3723.5  # interpolated between neighbours
    assert times[-1] >= 3723.5


def test_speech_chunks_cover_text_in_order():
    words = []
    for i in range(120):
        words += f"Sentence number {i} has a few words.".split()
    times = [i * 0.4 for i in range(len(words))]
    chunks = speech_chunks(words, times)
    assert len(chunks) > 1
    for ch in chunks:
        n = len(ch["text"].split())
        assert n <= SPEECH_MAX_WORDS
        assert ch["text"].endswith(".")  # cut at sentence ends
        assert ch["start_sec"] <= ch["end_sec"]
    assert chunks[0]["text"].startswith("Sentence number 0 ")
    assert chunks[-1]["text"].endswith("Sentence number 119 has a few words.")
    starts = [c["start_sec"] for c in chunks]
    assert starts == sorted(starts)


def test_page_chunks_skip_empty_and_split_long():
    chunks = page_chunks(["Title only here", "", "word " * 800])
    assert [c["page"] for c in chunks] == [1, 3, 3, 3]


def test_fts_query_is_sanitized():
    assert fts_query("What is asymptotic notation?") == '"asymptotic" OR "notation"'
    assert fts_query('") OR NEAR(x * --') == '"near" OR "x"'
    assert fts_query("the of") is None


def test_clock():
    assert clock(272) == "4:32" and clock(3723) == "1:02:03" and clock(5) == "0:05"
