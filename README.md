# lecture-tutor

An AI tutor for courses, grounded in the course's own material. A student picks a course, chats with it, asks for
quizzes and flashcards, and every answer links back to the exact spot in the lecture ("jump to 4:32", "notes p.3").
It remembers each student's preferences across sessions. It runs standalone first and moves inside Canvas later.

Research project in Prof. Ashish Aggarwal's Computational Reasoning Group (University of Florida).
Team: Alex Freedman, Luana Kunzler Maldaner, Alfred Navarro. Mentor: Matheus Kunzler Maldaner.

> **Status: planning.** Three parts, built **independently** by three people. The parts only meet at the two
> [contracts](#contracts), which we agree on day one so nobody blocks anybody.

---

## The two test courses

Two very different subjects on purpose: if the tutor works on both without code changes, the design is general.

| `course_id` / `lesson_id` | Lecture | Material |
|---|---|---|
| `mit-6006-s20` / `lec01` | MIT 6.006 Introduction to Algorithms (Spring 2020), Lecture 1: Algorithms and Computation | [lecture page](https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-spring-2020/resources/lecture-1-algorithms-and-computation/): video, transcript, lecture notes |
| `mit-913-s19` / `lec02` | MIT 9.13 The Human Brain (Spring 2019), Lecture 2: Neuroanatomy (Prof. Nancy Kanwisher) | [lecture page](https://ocw.mit.edu/courses/9-13-the-human-brain-spring-2019/resources/lecture-2-neuroanatomy/): [video mp4](https://archive.org/download/MIT9.13S19/MIT9_13S19_lec02_300k.mp4), [transcript PDF](https://ocw.mit.edu/courses/9-13-the-human-brain-spring-2019/2e0ce075c0db01906a42a477ea5c85a9_bAkuNXtgrLA.pdf); check the course's [lecture notes page](https://ocw.mit.edu/courses/9-13-the-human-brain-spring-2019/pages/lecture-notes/) for slides |

Both are MIT OpenCourseWare, **CC BY-NC-SA 4.0**: fine for non-commercial research, keep the attribution. Don't
commit videos (too big, `*.mp4` is git-ignored); links and transcripts live in `data/courses/<course_id>/<lesson_id>/`.

---

## How it fits together

```
  MENTEE A: content pipeline        MENTEE B: agent backend               MENTEE C: Canvas page
  (data in)                         (the brain)                           (the face)

  PDFs, transcripts,                ┌──────────────────────────┐          ┌────────────────────┐
  slide frames                      │ system prompt            │  chat    │ chat UI            │
      │                             │ Claude tool-use loop     │ endpoint │ course picker      │
      ▼                             │ Mem0 search/add per turn │◀────────▶│ "jump to 4:32"     │
  chunk + embed                     │ student tools            │ (JSON)   │ quiz + flashcard   │
      │                             │ user scoping + integrity │          │ cards              │
      ▼            search results   └──────────────────────────┘          └────────────────────┘
  course store ───────────────────▶   search_course_content                 standalone first,
  (per course)     (chunk schema)     get_material                          LTI launch later
```

---

## The three parts

Each part owns its folder. Change the shared [contracts](#contracts) only by agreement (separate PR, everyone
approves).

### Mentee A: content pipeline (data in)  ·  owner: _____  ·  `tutor/content/`

- Builds the **per-course stores**: PDFs (notes/slides), video transcripts **with timestamps**, slide frames, then
  chunking + embeddings.
- Implements `search_course_content` and `get_material` (see contract 1).
- Note: OCW transcript PDFs don't carry timestamps. Get them by running speech-to-text with timestamps on the video
  (e.g. Whisper), or from the YouTube captions, then line them up with the transcript text.
- **Done when:** both test courses are searchable and **every result carries a `lesson_id` plus a timestamp or
  page**.

### Mentee B: agent backend (the brain)  ·  owner: _____  ·  `tutor/agent/`

- Writes the **system prompt**, the **Claude tool-use loop** (pattern: `agent/loop.py` in the reference repo below)
  and **Mem0** search + add on each turn ([mem0](https://github.com/mem0ai/mem0): `user_id` = student,
  `run_id` = course).
- Implements the student-facing tools: `list_my_courses`, `get_grades`, `get_upcoming_deadlines`, `create_quiz`,
  `create_flashcards`, `check_answer`, plus calls to A's `search_course_content` / `get_material`.
  **Grades and deadlines start as mock data**; a Canvas API wrapper comes later.
- Enforces **user scoping** (a session is locked to one student; tools can never read another student's memory,
  grades or courses) and the **academic-integrity rule** (explain and give hints; don't hand over answers to graded
  work).
- **Memory is its own module, owned by Alex: [`tutor/memory/`](tutor/memory/README.md).** B calls it each turn:
  `mem.context_block(msg)` into the prompt, the four memory tools (`recall_student`, `save_student_note`,
  `record_result`, `get_progress`) in the tools list, and `mem.remember_turn(msg, reply)` after the reply. Profile
  memories live in Mem0; quiz mastery lives in our own table because Mem0 only adds and never overwrites.
- **Done when:** a CLI **or** one HTTP endpoint answers questions **with citations** and **remembers preferences
  across sessions**.

### Mentee C: Canvas page (the face)  ·  owner: _____  ·  `web/`

- Builds the HTML/JS/CSS chat that will live inside Canvas. **Start standalone**, move to an **LTI launch** later.
- Renders citations as **"jump to 4:32"** links (open the video at that time) or "notes p.3" links, quizzes and
  flashcards as **interactive cards**, and a **course picker**.
- **Done when:** the page works end to end against B's endpoint.

---

## Contracts

Two shapes, agreed on day one. Until the real thing exists, **B uses a fake search** and **C uses a fake endpoint**
(`tutor/fakes.py` and `web/fake-endpoint.json`), so all three start at once.

### 1. Chunk / search result (A gives it to B)

```jsonc
// search_course_content(course_id, query, k=5) -> list of:
{
  "chunk_id": "mit-913-s19:lec02:0042",
  "course_id": "mit-913-s19",
  "lesson_id": "lec02",
  "text": "The hippocampus sits in the medial temporal lobe ...",
  "source": {
    "type": "video",                 // "video" | "pdf" | "slide"
    "title": "Lecture 2: Neuroanatomy",
    "url": "https://archive.org/download/MIT9.13S19/MIT9_13S19_lec02_300k.mp4",
    "start_sec": 272,                // video only (4:32)
    "end_sec": 318,
    "page": null                     // pdf/slide only
  },
  "score": 0.83
}

// get_material(course_id, lesson_id) -> the lesson's full metadata + ordered list of chunk_ids
```

### 2. Chat endpoint (B gives it to C)

```jsonc
// POST /chat
// request
{ "student_id": "s123", "course_id": "mit-6006-s20", "message": "quiz me on asymptotic notation" }

// response
{
  "reply": "Here are 3 questions on asymptotic notation.",
  "citations": [
    { "label": "Lecture 1, 12:05", "url": "https://...mp4#t=725", "lesson_id": "lec01", "start_sec": 725, "page": null }
  ],
  "quiz": {                          // null unless a quiz was made
    "quiz_id": "q_01",
    "questions": [
      { "id": "q1", "type": "mcq", "prompt": "...", "choices": ["A", "B", "C", "D"], "citation_index": 0 },
      { "id": "q2", "type": "short", "prompt": "...", "citation_index": 0 }
    ]
  },
  "flashcards": [                    // empty unless flashcards were made
    { "front": "What does O(n) mean?", "back": "...", "citation_index": 0 }
  ]
}

// POST /check_answer  { "student_id", "quiz_id", "question_id", "answer" }
//   -> { "correct": true|false, "feedback": "...", "citations": [...] }
// GET  /courses?student_id=s123  -> [{ "course_id": "...", "title": "..." }]
```

Answers to quiz questions stay on the server: C sends the student's answer to `/check_answer` instead of receiving
the answer key.

---

## Repo layout

```
tutor/
  content/        Mentee A: ingest, chunk, embed, search_course_content, get_material
  agent/          Mentee B: prompts.py, loop.py, tools.py, run_log.py, cli + http server
  memory/         Alex: student memory (Mem0 profile + progress table), memory tools for B's loop
  fakes.py        fake search + fake data so B can start on day one
web/              Mentee C: chat page (HTML/JS/CSS), fake-endpoint.json
data/
  courses/
    mit-6006-s20/lec01/source.md
    mit-913-s19/lec02/source.md
tests/
docs/
  browser-agent-guide.html
```

## Stack (proposed, change by agreement)

Python 3.11+, `uv`, Anthropic API (tool use), Mem0 for student memory, Postgres + pgvector (or SQLite to start) for
the course store, a small HTTP server (FastAPI) for the chat endpoint, plain HTML/JS/CSS for the page, `pytest` +
`ruff`. Keys go in `.env` (copy `.env.example`); never commit `.env`.

## How we work

1. Branch per part: `content/...`, `agent/...`, `memory/...`, `web/...`. Pull request into `main`; one teammate reviews.
2. Contract changes: separate PR, everyone approves.
3. Keep `main` runnable: tests pass before merging.
4. Decisions and open questions go in GitHub Issues.

## Design reference

Backend structure modeled on
[matheusmaldaner/browser-agent](https://github.com/matheusmaldaner/browser-agent): plain tool-use loop, one
`tools.py` listing everything the agent can do, a per-session lease limiting what data it can touch, JSONL run logs,
a demo fixture. Study guide: [docs/browser-agent-guide.html](docs/browser-agent-guide.html) (download, open in a
browser).

## Open questions

1. Who is Mentee A, B, C? (fill in the owners above)
2. Real students using it? If yes, IRB / FERPA check with Prof. Aggarwal first.
3. API keys and budget: whose account?
4. Evaluation: proposal is ~20 fixed questions per course, scored for correctness and correct citation.
5. First demo date?
