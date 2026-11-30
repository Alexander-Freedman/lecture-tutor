"""Give every word of the clean OCW transcript a time, borrowed from the timed captions."""

from __future__ import annotations

import itertools
import re
from difflib import SequenceMatcher


def _key(word: str) -> str:
    return re.sub(r"[^a-z0-9]", "", word.lower())


def align(transcript_words: list[str], caption_words: list[tuple[str, float]]) -> list[float]:
    """Return one time (seconds) per transcript word.

    Words that match a caption word take its time; the rest are interpolated between the
    nearest matched neighbours. Times never go backwards.
    """
    a = [_key(w) for w in transcript_words]
    b = [_key(w) for w, _ in caption_words]
    times: list[float | None] = [None] * len(a)
    for block in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(block.size):
            if a[block.a + k]:  # punctuation-only tokens carry no evidence
                times[block.a + k] = caption_words[block.b + k][1]

    known = [i for i, t in enumerate(times) if t is not None]
    if not known:
        raise ValueError("transcript and captions share no words; wrong caption file?")
    first, last = known[0], known[-1]
    for i in range(first):
        times[i] = times[first]
    for i in range(last + 1, len(times)):
        times[i] = times[last]
    for lo, hi in itertools.pairwise(known):
        for i in range(lo + 1, hi):
            frac = (i - lo) / (hi - lo)
            times[i] = times[lo] + frac * (times[hi] - times[lo])

    out, running = [], 0.0
    for t in times:
        running = max(running, t)
        out.append(running)
    return out


def match_rate(transcript_words: list[str], caption_words: list[tuple[str, float]]) -> float:
    """Share of transcript words matched to a caption word (a build-time sanity check)."""
    a = [_key(w) for w in transcript_words]
    b = [_key(w) for w, _ in caption_words]
    matched = sum(m.size for m in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return matched / max(len(a), 1)
