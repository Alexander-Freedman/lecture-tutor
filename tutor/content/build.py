"""Build each lesson's chunks.jsonl + material.json, then the course search index.

    uv run python -m tutor.content.build                 # every course
    uv run python -m tutor.content.build mit-913-s19     # one course
    uv run python -m tutor.content.build --fetch-captions   # re-download captions first

Inputs per lesson (data/courses/<course_id>/<lesson_id>/): lesson.json, the transcript PDF,
the captions VTT and any document PDFs it lists.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tutor.content import store
from tutor.content.align import align, match_rate
from tutor.content.captions import fetch_captions, parse_vtt, timed_words
from tutor.content.chunk import page_chunks, speech_chunks
from tutor.content.extract import document_pages, transcript_text

MIN_MATCH_RATE = 0.90


def clock(seconds: int) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def build_lesson(ldir: Path, fetch: bool = False) -> tuple[list[dict], dict]:
    lesson = json.loads((ldir / "lesson.json").read_text(encoding="utf-8"))
    cid, lid = lesson["course_id"], lesson["lesson_id"]
    records: list[dict] = []

    def add(text: str, source: dict) -> str:
        chunk_id = f"{cid}:{lid}:{len(records):04d}"
        records.append(
            {
                "chunk_id": chunk_id,
                "course_id": cid,
                "lesson_id": lid,
                "text": text,
                "source": source,
            }
        )
        return chunk_id

    sources = []
    video = lesson.get("video")
    if video:
        cap_path = ldir / video["captions_file"]
        if fetch or not cap_path.exists():
            fetch_captions(video["youtube_id"], video["caption_track"], cap_path)
        words = transcript_text(ldir / video["transcript_file"]).split()
        cap_words = timed_words(parse_vtt(cap_path.read_text(encoding="utf-8")))
        rate = match_rate(words, cap_words)
        print(
            f"  {lid}: transcript {len(words)} words, captions {len(cap_words)} words, "
            f"matched {rate:.1%}"
        )
        if rate < MIN_MATCH_RATE:
            raise SystemExit(
                f"{cid}/{lid}: only {rate:.1%} of the transcript matched the "
                f"captions; check that they are the same lecture."
            )
        ids = []
        for ch in speech_chunks(words, align(words, cap_words)):
            ids.append(
                add(
                    ch["text"],
                    {
                        "type": "video",
                        "title": video["title"],
                        "url": video["url"],
                        "start_sec": ch["start_sec"],
                        "end_sec": ch["end_sec"],
                        "page": None,
                        "label": f"{lesson['short_title']}, {clock(ch['start_sec'])}",
                    },
                )
            )
        sources.append(
            {
                "type": "video",
                "title": video["title"],
                "url": video["url"],
                "youtube_id": video["youtube_id"],
                "duration_sec": video["duration_sec"],
                "chunk_ids": ids,
            }
        )

    for doc in lesson.get("documents", []):
        pages = document_pages(ldir / doc["file"])
        word = "Slides" if doc["type"] == "slide" else "Notes"
        ids = []
        for ch in page_chunks(pages):
            ids.append(
                add(
                    ch["text"],
                    {
                        "type": doc["type"],
                        "title": doc["title"],
                        "url": doc["url"],
                        "start_sec": None,
                        "end_sec": None,
                        "page": ch["page"],
                        "label": f"{lesson['short_title']} {word.lower()}, p.{ch['page']}",
                    },
                )
            )
        print(f"  {lid}: {doc['file']} {len(pages)} pages -> {len(ids)} chunks")
        sources.append(
            {
                "type": doc["type"],
                "title": doc["title"],
                "url": doc["url"],
                "pages": len(pages),
                "chunk_ids": ids,
            }
        )

    material = {
        "course_id": cid,
        "lesson_id": lid,
        "course_title": lesson["course_title"],
        "title": lesson["title"],
        "instructor": lesson.get("instructor"),
        "lecture_page": lesson["lecture_page"],
        "license": lesson["license"],
        "sources": sources,
        "chunk_ids": [r["chunk_id"] for r in records],
    }
    return records, material


def write_outputs(ldir: Path, records: list[dict], material: dict) -> None:
    with (ldir / "chunks.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    (ldir / "material.json").write_text(
        json.dumps(material, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("course_ids", nargs="*", help="default: every course under data/courses")
    ap.add_argument("--fetch-captions", action="store_true", help="re-download captions")
    args = ap.parse_args(argv)

    root = store.data_root()
    course_ids = args.course_ids or sorted(p.name for p in root.iterdir() if p.is_dir())
    for cid in course_ids:
        cdir = store.course_dir(cid)
        if cdir is None:
            print(f"unknown course: {cid}", file=sys.stderr)
            return 1
        print(cid)
        for ldir in sorted(p for p in cdir.iterdir() if (p / "lesson.json").is_file()):
            records, material = build_lesson(ldir, fetch=args.fetch_captions)
            write_outputs(ldir, records, material)
            print(f"  {ldir.name}: wrote {len(records)} chunks")
        con = store.connect(cid)  # rebuilds the index from the new chunks
        if con is not None:
            n = con.execute("SELECT count(*) FROM chunks").fetchone()[0]
            con.close()
            print(f"  index: {n} chunks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
