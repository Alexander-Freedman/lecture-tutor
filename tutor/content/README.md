# tutor/content: course content search

Turns each lecture's video transcript, notes and slides into searchable passages ("chunks"). Every passage carries
a `lesson_id` plus a video timestamp or a page, so every answer can link back to "Lecture 2, 23:47" or
"Lecture 2 slides, p.9". The agent loop uses it whenever the tutor explains, quizzes or makes flashcards.

Courses: MIT 6.006 lecture 1 (`mit-6006-s20` / `lec01`) and MIT 9.13 lecture 2 (`mit-913-s19` / `lec02`).

## Use it from the agent loop

```python
from tutor.content.tools import CONTENT_TOOLS, CONTENT_TOOL_NAMES, dispatch, citation

tools = CONTENT_TOOLS + MEMORY_TOOLS
... run the tool-use loop; for a tool named in CONTENT_TOOL_NAMES: dispatch(name, args, course_id) ...
```

Tools the model gets: `search_course_content`, `get_material`, `get_chunk`. None take a `course_id`: the loop passes
the session's course to `dispatch()`, so the model can only read the course the chat is locked to.

What the model sees from a search:

```
[Lecture 2, 17:54] (video, chunk mit-913-s19:lec02:0023, https://archive.org/.../MIT9_13S19_lec02_300k.mp4#t=1074)
NANCY KANWISHER: Well, so long-term memory means-- it's a vague term. ...
```

To build the chat response's `citations` list, call the functions directly and use `citation()`. Its `url` already
points at the spot: videos at `#t=<seconds>`, notes and slides at the PDF's `#page=<n>`.

```python
from tutor.content import search_course_content

hits = search_course_content(course_id, "area MT", k=5)
citations = [citation(h) for h in hits]
# a slide: {"label": "Lecture 2 slides, p.17", "url": "...MIT9_13S19_L02.pdf#page=17", "lesson_id": "lec02",
#           "start_sec": None, "page": 17}
# a video: {"label": "Lecture 2, 23:47", "url": "...lec02_300k.mp4#t=1427", "lesson_id": "lec02",
#           "start_sec": 1427, "page": None}
```

## Functions

The search result shape is documented in the root README.

- `search_course_content(course_id, query, k=5, lesson_id=None, types=None)`: best passages first, `score` 0..1
  (1.0 = top hit). `types` is any of `"video"`, `"pdf"`, `"slide"`.
- `get_material(course_id, lesson_id)`: lesson title, instructor, sources (each with ordered `chunk_ids`) and all
  `chunk_ids`; `None` if unknown.
- `get_chunk(chunk_id)`: one passage in the search result shape (`score` is `None`); `None` if unknown.
- `list_courses()`: `[{"course_id", "title", "lessons": [{"lesson_id", "title"}]}]`.

An unknown course, a bad id or a query with no real words gives `[]` or `None`, never an exception.

## How search works

- Keywords: SQLite full-text search (BM25). Always on, standard library only.
- Meaning: fastembed `BAAI/bge-small-en-v1.5`, the same local model as `tutor/memory`, no API key. On when the
  `content` extra is installed. It finds paraphrases, e.g. "how much energy the brain uses" finds the "20 watts"
  passage that keyword search ranks 32nd.
- The two rankings are merged by reciprocal rank fusion, keywords at half weight. On 20 hand-checked questions the
  right passage came first for 16 and was in the top 3 for 19.

The index (`data/courses/<course_id>/store.sqlite`) is git-ignored and rebuilds itself on first use. The first search
with meaning on downloads the model (about 70 MB) and takes a few seconds. `TUTOR_CONTENT_VECTORS=0` turns meaning
off.

## Rebuild the data

Only needed after changing a lesson's files or this code:

```
uv sync --extra content
uv run python -m tutor.content.build                  # every course
uv run python -m tutor.content.build mit-913-s19      # one course
uv run python -m tutor.content.build --fetch-captions # re-download YouTube captions first
```

Files per lesson in `data/courses/<course_id>/<lesson_id>/`:

- `lesson.json`: hand-written titles, links (each document's direct OCW PDF url), YouTube id, and which file is what
- `transcript.pdf`, `notes.pdf` or `slides.pdf`: from OCW, byte-identical to the PDFs the citation links open
- `captions.en.vtt`: the video's uploaded English captions (timed)
- `chunks.jsonl`: generated, one passage per line
- `material.json`: generated, what `get_material` returns
- `source.md`: where the material came from and its license

Timestamps: the OCW transcript has no times, so each transcript word is matched to the same word in the timed
captions (100% of words matched for both lectures). Spoken passages are about 150 words (about 1 minute), cut at
sentence ends. Notes and slides are one passage per page.

Tests: `uv run pytest tests/content`.

Material: MIT OpenCourseWare, CC BY-NC-SA 4.0.
