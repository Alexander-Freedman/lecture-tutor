# lecture-tutor

An AI tutor for courses, grounded in the course's own material. A student picks a course, chats with it, asks for
quizzes and flashcards, and every answer links back to the exact spot in the lecture ("jump to 4:32", "notes p.3").
It remembers each student's preferences across sessions. It runs standalone first and moves inside Canvas later.

Research project in Prof. Ashish Aggarwal's Computational Reasoning Group (University of Florida).
Team: Alex Freedman, Luana Kunzler Maldaner, Alfred Navarro. Mentor: Matheus Kunzler Maldaner.

> **Status: working MVP.** All parts are on `main` and connected: the page talks to the chat server, which searches
> the course content and uses student memory. See [Run it yourself](#run-it-yourself).

| Part | Who | Folder | Guide |
|---|---|---|---|
| Content pipeline (course search, "context") | **Alfred Navarro** | `tutor/content/` | [README](tutor/content/README.md) |
| Student memory | **Alex Freedman** | `tutor/memory/` | [README](tutor/memory/README.md) |
| Chat page (UI) | **Luana Kunzler Maldaner** | `web/` | [README](web/README.md) |
| Agent backend (tutor loop + chat server) | **Luana Kunzler Maldaner** (built with the page) | `tutor/agent/` | [README](tutor/agent/README.md) |

---

## Run it yourself

You need **Python 3.11+**, **git**, and an **OpenAI API key** (the tutor runs on OpenAI). Commands are for Windows
PowerShell; on Mac/Linux use `source .venv/bin/activate` instead of the `Activate.ps1` line.

**1. Get the code and install (once)**

```powershell
git clone https://github.com/Alexander-Freedman/lecture-tutor.git
cd lecture-tutor
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[agent,memory,content]"
```

(With `uv`: `uv sync --extra agent --extra memory --extra content`.) The first search downloads a small local
embedding model (~130 MB), once.

**2. Add your key**

```powershell
copy .env.example .env
```

Open `.env` and set `OPENAI_API_KEY=...`. Leave the rest as is for a first run. `.env` is git-ignored: never commit it.

**3. Try the tutor in the terminal (quickest check)**

```powershell
python -m tutor.agent chat mit-6006-s20      # or: mit-913-s19
```

Ask a question, then "quiz me" or "make flashcards". Answers should cite the lecture (timestamp or page).

**4. Run the full app (server + page): two terminals, both inside the repo with the venv active**

```powershell
# terminal 1: the chat server
python -m tutor.agent serve                  # http://localhost:8000
```

```powershell
# terminal 2: the page
python -m http.server 8765 --directory web   # open http://localhost:8765
```

Then in `web/api.js` change `const API_BASE = null;` to `const API_BASE = "http://localhost:8000";` and reload the
page. With `API_BASE = null` the page runs on fake replies (no server, no key needed), which is handy for UI work.
Don't commit that change to `api.js`.

**5. Optional: real long-term memory.** By default memory is in-process (forgotten when the server stops). For Mem0,
set `MEMORY_BACKEND=mem0` in `.env` (uses the same OpenAI key; stored under `data/memory/`, git-ignored). Quick check:
`python -m tutor.memory demo --backend mem0`.

**Run the tests:** `pip install pytest httpx`, then `pytest`.
Known issue: run all together, 3 tests in `tests/content/test_vectors.py` fail because `tests/agent/conftest.py`
turns meaning-based search off for the whole run. `pytest tests/content`, `pytest tests/agent` and
`pytest tests/test_memory.py` each pass on their own.

**If something breaks**

| Symptom | Fix |
|---|---|
| `the model call failed: Missing credentials` | `OPENAI_API_KEY` not set in `.env` (or you ran from another folder) |
| Page shows fake answers | `API_BASE` in `web/api.js` is still `null` |
| Page says the server failed / CORS error | server not running, or the page isn't on `http://localhost:8765` (`TUTOR_WEB_ORIGINS` in `.env`) |
| Double-clicking `index.html` shows nothing | serve it with `python -m http.server` as above |
| `Activate.ps1 cannot be loaded` | run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once |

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

The original plan (Matheus's A/B/C split). The tutor loop ended up on OpenAI tool calling instead of Claude.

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

### Mentee A: content pipeline (data in)  ·  owner: Alfred Navarro  ·  `tutor/content/`

- Builds the **per-course stores**: PDFs (notes/slides), video transcripts **with timestamps**, slide frames, then
  chunking + embeddings.
- Implements `search_course_content` and `get_material` (see contract 1).
- Note: OCW transcript PDFs don't carry timestamps. Get them by running speech-to-text with timestamps on the video
  (e.g. Whisper), or from the YouTube captions, then line them up with the transcript text.
- **Done when:** both test courses are searchable and **every result carries a `lesson_id` plus a timestamp or
  page**.

### Mentee B: agent backend (the brain)  ·  built by: Luana Kunzler Maldaner  ·  `tutor/agent/`

- Writes the **system prompt**, the **tool-use loop** (OpenAI) (pattern: `agent/loop.py` in the reference repo below)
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
  memories live in Mem0; quiz mastery lives in our own table because it needs exact counts. New memories replace the older ones
  they contradict (see the memory README).
- **Done when:** a CLI **or** one HTTP endpoint answers questions **with citations** and **remembers preferences
  across sessions**.

### Mentee C: Canvas page (the face)  ·  owner: Luana Kunzler Maldaner  ·  `web/`

- Builds the HTML/JS/CSS chat that will live inside Canvas. **Start standalone**, move to an **LTI launch** later.
- Renders citations as **"jump to 4:32"** links (open the video at that time) or "notes p.3" links, quizzes and
  flashcards as **interactive cards**, and a **course picker**.
- **Done when:** the page works end to end against B's endpoint.

---

## Contracts

Two shapes, agreed on day one. The page still has its fake endpoint (`web/fake-endpoint.json`, used when
`API_BASE = null`). The real versions are documented in each part's README.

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
  content/        Alfred: build the course stores, search_course_content, get_material, content tools
  agent/          Luana: prompts.py, loop.py (tutor), tools.py (quiz, flashcards, mock grades), server.py, CLI
  memory/         Alex: student memory (Mem0 profile + progress table), memory tools
web/              Luana: chat page (index.html, app.js, api.js, styles.css), fake-endpoint.json
data/
  courses/
    mit-6006-s20/lec01/   captions, chunks.jsonl, notes.pdf, transcript.pdf, source.md
    mit-913-s19/lec02/    captions, chunks.jsonl, slides.pdf, transcript.pdf, source.md
  memory/         local Mem0 store (git-ignored)
logs/             chat logs (git-ignored)
tests/            agent/, content/, test_memory.py
docs/
  browser-agent-guide.html
```

## Stack

Python 3.11+, `uv` or pip, OpenAI API (tool calling), Mem0 for student memory, SQLite full-text search + local
fastembed embeddings for the course store, a small HTTP server (FastAPI) for the chat endpoint, plain HTML/JS/CSS for the page, `pytest` +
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

1. Real students using it? If yes, IRB / FERPA check with Prof. Aggarwal first.
2. API keys and budget: whose account?
3. Evaluation: proposal is ~20 fixed questions per course, scored for correctness and correct citation.
4. First demo date?
5. Fix the test clash above (agent tests turning off vector search for the content tests).
