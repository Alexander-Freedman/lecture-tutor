"""Split lecture speech and documents into search-sized chunks."""

from __future__ import annotations

import math
import re

_SENTENCE_END = re.compile(r"[.?!][\"')\]]*$")

SPEECH_TARGET_WORDS = 150  # roughly 45-60 s of lecture
SPEECH_MAX_WORDS = 250
OVERLAP_MAX_WORDS = 40  # carry the last sentence into the next chunk if it is this short
PAGE_MAX_WORDS = 350


def _sentences(words: list[str]) -> list[tuple[int, int]]:
    """[start, end) word ranges, one per sentence; over-long sentences are cut up."""
    out, start = [], 0
    for i, w in enumerate(words):
        if _SENTENCE_END.search(w) or i == len(words) - 1:
            out.append((start, i + 1))
            start = i + 1
    pieces = []
    for s, e in out:
        while e - s > SPEECH_MAX_WORDS:
            pieces.append((s, s + SPEECH_TARGET_WORDS))
            s += SPEECH_TARGET_WORDS
        pieces.append((s, e))
    return pieces


def speech_chunks(words: list[str], times: list[float]) -> list[dict]:
    """Chunks of transcript text with start/end seconds, cut at sentence ends."""
    chunks: list[dict] = []
    cur: list[tuple[int, int]] = []
    carried = 0  # how many pieces at the front of `cur` are overlap from the last chunk

    def size(pieces):
        return sum(e - s for s, e in pieces)

    def close():
        nonlocal cur, carried
        s, e = cur[0][0], cur[-1][1]
        chunks.append(
            {
                "text": " ".join(words[s:e]),
                "start_sec": int(times[s]),
                "end_sec": max(int(times[s]), math.ceil(times[e - 1]) + 1),
            }
        )
        last = cur[-1]
        if len(cur) > 1 and last[1] - last[0] <= OVERLAP_MAX_WORDS:
            cur, carried = [last], 1
        else:
            cur, carried = [], 0

    for piece in _sentences(words):
        if len(cur) > carried and size(cur) + (piece[1] - piece[0]) > SPEECH_MAX_WORDS:
            close()
        cur.append(piece)
        if size(cur) >= SPEECH_TARGET_WORDS:
            close()
    if len(cur) > carried:
        close()
    return chunks


def page_chunks(pages: list[str], min_words: int = 3) -> list[dict]:
    """One chunk per page (1-based `page`); long pages are split evenly; near-empty pages skipped."""
    out = []
    for number, text in enumerate(pages, start=1):
        words = text.split()
        if len(words) < min_words:
            continue
        parts = math.ceil(len(words) / PAGE_MAX_WORDS)
        per = math.ceil(len(words) / parts)
        for k in range(parts):
            out.append({"text": " ".join(words[k * per : (k + 1) * per]), "page": number})
    return out
