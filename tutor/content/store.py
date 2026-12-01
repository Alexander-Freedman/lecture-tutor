"""Per-course search store, built from each lesson's chunks.jsonl.

Keyword search is SQLite FTS5 (BM25, standard library only). If fastembed is installed, the
index also holds one meaning vector per chunk (see vectors.py) and both rankings are merged.
The index (`data/courses/<course_id>/store.sqlite`, git-ignored) is rebuilt automatically
whenever a lesson's chunks.jsonl changes or vectors are switched on/off.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path

from tutor.content import vectors

_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "how",
        "i",
        "in",
        "is",
        "it",
        "me",
        "of",
        "on",
        "or",
        "so",
        "that",
        "the",
        "this",
        "to",
        "was",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "you",
        "your",
        "about",
        "explain",
        "tell",
    ]
)
MAX_K = 50
CANDIDATES = 50  # how deep each ranking goes before merging
RRF_K = 60  # standard reciprocal-rank-fusion constant
KEYWORD_WEIGHT = 0.5


def data_root() -> Path:
    env = os.environ.get("TUTOR_DATA_DIR")
    return Path(env) if env else Path(__file__).resolve().parents[2] / "data" / "courses"


def course_dir(course_id: str) -> Path | None:
    if not isinstance(course_id, str) or not _ID.match(course_id):
        return None
    path = data_root() / course_id
    return path if path.is_dir() else None


def lesson_dirs(course_id: str) -> list[Path]:
    root = course_dir(course_id)
    if root is None:
        return []
    return sorted(p for p in root.iterdir() if (p / "chunks.jsonl").is_file())


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


# ---------------------------------------------------------------- index build


def _signature(course_id: str) -> str:
    parts = []
    for d in lesson_dirs(course_id):
        st = (d / "chunks.jsonl").stat()
        parts.append(f"{d.name}:{st.st_mtime_ns}:{st.st_size}")
    # switching vectors on/off (or the model) rebuilds the index
    parts.append(f"vectors:{vectors.model_name() if vectors.enabled() else 'off'}")
    return "|".join(parts)


def _build_index(course_id: str, db_path: Path, signature: str) -> None:
    tmp = db_path.with_suffix(".sqlite.tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    try:
        con.executescript(
            """
            CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE chunks (
                id INTEGER PRIMARY KEY, chunk_id TEXT UNIQUE, lesson_id TEXT, type TEXT,
                text TEXT, record TEXT);
            CREATE VIRTUAL TABLE fts USING fts5(
                text, content='chunks', content_rowid='id', tokenize='porter unicode61');
            """
        )
        for d in lesson_dirs(course_id):
            for rec in read_jsonl(d / "chunks.jsonl"):
                con.execute(
                    "INSERT INTO chunks (chunk_id, lesson_id, type, text, record) VALUES (?,?,?,?,?)",
                    (
                        rec["chunk_id"],
                        rec["lesson_id"],
                        rec["source"]["type"],
                        rec["text"],
                        json.dumps(rec, ensure_ascii=False),
                    ),
                )
        con.execute("INSERT INTO fts (rowid, text) SELECT id, text FROM chunks")
        if vectors.enabled():
            con.execute("CREATE TABLE vecs (id INTEGER PRIMARY KEY, vec BLOB)")
            rows = con.execute("SELECT id, text FROM chunks ORDER BY id").fetchall()
            blobs = vectors.embed_passages([text for _, text in rows])
            con.executemany("INSERT INTO vecs VALUES (?, ?)", [(i, b) for (i, _), b in zip(rows, blobs, strict=True)])
        con.execute("INSERT INTO meta VALUES ('signature', ?)", (signature,))
        con.commit()
    finally:
        con.close()
    os.replace(tmp, db_path)


def connect(course_id: str) -> sqlite3.Connection | None:
    """Open the course index, (re)building it first if chunks changed. None if no course."""
    root = course_dir(course_id)
    if root is None or not lesson_dirs(course_id):
        return None
    db_path = root / "store.sqlite"
    signature = _signature(course_id)
    current = None
    if db_path.exists():
        try:
            con = sqlite3.connect(db_path)
            current = con.execute("SELECT value FROM meta WHERE key='signature'").fetchone()
            con.close()
        except sqlite3.DatabaseError:
            current = None
    if current is None or current[0] != signature:
        _build_index(course_id, db_path, signature)
    return sqlite3.connect(db_path)


# ---------------------------------------------------------------- queries


def fts_query(text: str) -> str | None:
    """Free text -> a safe FTS5 query (terms OR-ed, each quoted). None if no usable terms."""
    terms = []
    for t in re.findall(r"[a-z0-9]+", text.lower()):
        if t not in _STOPWORDS and t not in terms:
            terms.append(t)
    return " OR ".join(f'"{t}"' for t in terms) if terms else None


def search(
    course_id: str,
    query: str,
    k: int = 5,
    lesson_id: str | None = None,
    types: list[str] | None = None,
) -> list[dict]:
    """Keyword (BM25) ranking, merged with meaning-based ranking when vectors are on.

    The two rankings are merged by reciprocal rank fusion, keywords at half weight (best of the
    variants tried on 20 hand-checked questions). `score` is relative: 1.0 = the top hit.
    """
    match = fts_query(query or "")
    if match is None:
        return []
    con = connect(course_id)
    if con is None:
        return []
    k = max(1, min(int(k), MAX_K))
    where, args = "", []
    if lesson_id is not None:
        where += " AND c.lesson_id = ?"
        args.append(lesson_id)
    if types:
        where += f" AND c.type IN ({','.join('?' * len(types))})"
        args.extend(types)
    try:
        keyword_ids = [
            row[0]
            for row in con.execute(
                "SELECT c.id FROM fts JOIN chunks c ON c.id = fts.rowid "
                f"WHERE fts MATCH ?{where} ORDER BY bm25(fts) LIMIT ?",
                [match, *args, CANDIDATES],
            )
        ]
        meaning_ids = []
        has_vecs = con.execute("SELECT 1 FROM sqlite_master WHERE name = 'vecs'").fetchone()
        if has_vecs and vectors.enabled():
            rows = con.execute(f"SELECT v.id, v.vec FROM vecs v JOIN chunks c ON c.id = v.id WHERE 1=1{where}", args)
            meaning_ids = vectors.rank(query, rows.fetchall(), CANDIDATES)
        fused: dict[int, float] = {}
        for ids, weight in ((keyword_ids, KEYWORD_WEIGHT), (meaning_ids, 1.0)):
            for position, row_id in enumerate(ids, start=1):
                fused[row_id] = fused.get(row_id, 0.0) + weight / (RRF_K + position)
        top = sorted(fused, key=lambda i: -fused[i])[:k]
        if not top:
            return []
        records = dict(
            con.execute(f"SELECT id, record FROM chunks WHERE id IN ({','.join('?' * len(top))})", top).fetchall()
        )
    finally:
        con.close()
    best = fused[top[0]]
    results = []
    for row_id in top:
        rec = json.loads(records[row_id])
        rec["score"] = round(fused[row_id] / best, 3)
        results.append(rec)
    return results


def chunk_by_id(chunk_id: str) -> dict | None:
    parts = chunk_id.split(":") if isinstance(chunk_id, str) else []
    if len(parts) != 3:
        return None
    con = connect(parts[0])
    if con is None:
        return None
    try:
        row = con.execute("SELECT record FROM chunks WHERE chunk_id = ?", (chunk_id,)).fetchone()
    finally:
        con.close()
    if row is None:
        return None
    rec = json.loads(row[0])
    rec["score"] = None
    return rec


def material(course_id: str, lesson_id: str) -> dict | None:
    root = course_dir(course_id)
    if root is None or not isinstance(lesson_id, str) or not _ID.match(lesson_id):
        return None
    path = root / lesson_id / "material.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def courses() -> list[dict]:
    out = []
    root = data_root()
    if not root.is_dir():
        return out
    for cdir in sorted(p for p in root.iterdir() if p.is_dir()):
        lessons = []
        title = None
        for ldir in sorted(p for p in cdir.iterdir() if (p / "material.json").is_file()):
            m = json.loads((ldir / "material.json").read_text(encoding="utf-8"))
            title = title or m["course_title"]
            lessons.append({"lesson_id": m["lesson_id"], "title": m["title"]})
        if lessons:
            out.append({"course_id": cdir.name, "title": title, "lessons": lessons})
    return out
