"""Timed captions: parse WebVTT, and (optionally) fetch them from YouTube with yt-dlp."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from tutor.content.extract import collapse, normalize

_TIME = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})\.(\d{3})")


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


def _seconds(stamp: str) -> float:
    m = _TIME.fullmatch(stamp.strip())
    if not m:
        raise ValueError(f"bad VTT timestamp: {stamp!r}")
    h, mnt, s, ms = m.groups()
    return int(h or 0) * 3600 + int(mnt) * 60 + int(s) + int(ms) / 1000


def parse_vtt(text: str) -> list[Cue]:
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = block.strip().splitlines()
        for i, line in enumerate(lines):
            if "-->" in line:
                start, end = line.split("-->")
                end = end.split()[0]  # drop cue settings like "align:start"
                body = collapse(normalize(" ".join(lines[i + 1 :])))
                body = re.sub(r"<[^>]+>", "", body)  # inline tags, if any
                if body:
                    cues.append(Cue(_seconds(start), _seconds(end), body))
                break
    return cues


def timed_words(cues: list[Cue]) -> list[tuple[str, float]]:
    """Every caption word with an estimated time, spread evenly across its cue."""
    out = []
    for cue in cues:
        words = cue.text.split()
        step = (cue.end - cue.start) / max(len(words), 1)
        out.extend((w, cue.start + i * step) for i, w in enumerate(words))
    return out


def fetch_captions(youtube_id: str, track: str, dest: Path) -> None:
    """Download one caption track as VTT to `dest` (needs yt-dlp, or uv for `uvx yt-dlp`)."""
    cmd = ["yt-dlp"] if shutil.which("yt-dlp") else ["uvx", "yt-dlp"]
    stem = dest.parent / f"_captions_{youtube_id}"
    subprocess.run(
        [
            *cmd,
            "--skip-download",
            "--write-subs",
            "--sub-langs",
            track,
            "--sub-format",
            "vtt",
            "-o",
            f"{stem}.%(ext)s",
            f"https://www.youtube.com/watch?v={youtube_id}",
        ],
        check=True,
    )
    Path(f"{stem}.{track}.vtt").replace(dest)
