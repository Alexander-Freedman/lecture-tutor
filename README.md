# lecture-tutor

An AI tutor grounded in a course's own lectures. A student picks a course, chats with the tutor, and asks for
quizzes and flashcards. Every answer links back to the exact spot in the lecture ("Lecture 2, 23:47" opens the video
at that second, "Lecture 2 slides, p.9" opens the PDF at that page). The tutor remembers each student's preferences
and quiz progress across sessions. It runs as a standalone page today; a Canvas (LTI) launch is planned.

Built in Prof. Ashish Aggarwal's Computational Reasoning Group, University of Florida, by Alex Freedman, Luana
Kunzler Maldaner and Alfred Navarro, mentored by Matheus Kunzler Maldaner.

Parts:

- Content search: [`tutor/content/`](tutor/content/README.md)
- Tutor loop and chat server: [`tutor/agent/`](tutor/agent/README.md)
- Student memory: [`tutor/memory/`](tutor/memory/README.md)
- Chat page: [`web/`](web/README.md)

## Run it

You need Python 3.11+, git and an OpenAI API key. Commands below are for Windows PowerShell; on Mac or Linux use
`source .venv/bin/activate` instead of the `Activate.ps1` line and `cp` instead of `copy`.

1. Install (once):

   ```powershell
   git clone https://github.com/Alexander-Freedman/lecture-tutor.git
   cd lecture-tutor
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -e ".[agent,memory,content]"
   ```

   With `uv`: `uv sync --extra agent --extra memory --extra content`. The first search downloads a small local
   embedding model, once.

2. Add your key: `copy .env.example .env`, then set `OPENAI_API_KEY=...` in `.env`. The rest can stay as is for a
   first run. `.env` is git-ignored; never commit it.

3. Chat in the terminal (quickest check):

   ```powershell
   python -m tutor.agent chat mit-6006-s20      # or mit-913-s19
   ```

   Ask a question, then "quiz me" or "make flashcards". Answers should cite the lecture.

4. Run the full app:

   ```powershell
   python -m tutor.agent serve                  # http://localhost:8000
   ```

   Open http://localhost:8000, pick or create a student, and chat. The server serves the page and points it at
   itself. For UI work without a server or key, serve the folder instead
   (`python -m http.server 8765 --directory web`): the page then uses fake replies from `web/fake-endpoint.json`.

5. Optional, lasting memory. By default memory lives in the server process and is lost on restart. Set
   `MEMORY_BACKEND` in `.env` to `mem0` (open-source mem0 on this machine, stored under `data/memory/`) or
   `mem0-platform` (hosted mem0, needs `MEM0_API_KEY`). See [`tutor/memory/`](tutor/memory/README.md).

## Settings (.env)

Copy `.env.example` to `.env`. Keys:

- `OPENAI_API_KEY`: the tutor, and memory extraction with the default settings
- `TUTOR_MODEL`: the tutor's model (blank = `gpt-5.4-mini`; Luna models such as `gpt-5.6-luna` also work)
- `TUTOR_REASONING_EFFORT`: optional; Luna models get `none` automatically
- `TUTOR_MAX_TURNS`: tool rounds per message (blank = 12; `.env.example` sets 50)
- `MEMORY_BACKEND`: `memory` (default), `mem0` or `mem0-platform`
- `MEMORY_LLM_PROVIDER`, `MEMORY_LLM_MODEL`, `MEMORY_HOME`: memory settings, see the memory README
- `MEM0_API_KEY`: only for `mem0-platform`
- `TUTOR_WEB_ORIGINS`: other page addresses allowed to call the server (the fake-reply page on port 8765)
- `SITE_PASSWORD`: one password for the whole site, `/admin` included. Blank means no login, for local work

## How it fits together

```
lecture PDFs, transcripts,          tutor loop (tutor/agent)                chat page (web/)
timed captions                      OpenAI tool calling              /chat  course picker
      |                             system prompt + memory    <-----------> citation links
      v                             content, memory, quiz and        JSON   quiz and flashcard cards
chunks + index  --- search ---->    flashcard tools                         video / PDF panel
(tutor/content)                            |
                                           v
                                    student memory (tutor/memory)
                                    profile notes + quiz progress
```

1. The page posts a message to `/chat`.
2. The tutor puts what memory knows about the student into the system prompt, then lets the model call tools:
   course search, memory tools, `create_quiz`, `create_flashcards`, `show_video` and mock Canvas tools.
3. The reply goes back with citations, a quiz (without answers) and flashcards. Quiz answers are checked on the
   server through `/check_answer`.
4. After each reply, memory keeps anything lasting the student said about themselves.

Memory has two layers. Profile notes (preferences, background, misconceptions, goals) are free text stored with
mem0. Quiz progress is exact counts per concept, and mastery (at least 3 attempts, the last 3 correct) is computed by
code, never written by an LLM. mem0 2.x only ever adds memories, so after every add the code deletes older memories
that the new one contradicts or repeats. Details in the [memory README](tutor/memory/README.md).

## Data contracts

### Search result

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
    "label": "Lecture 2, 4:32",
    "url": "https://archive.org/download/MIT9.13S19/MIT9_13S19_lec02_300k.mp4",
    "start_sec": 272,                // video only
    "end_sec": 318,
    "page": null                     // pdf and slide only
  },
  "score": 0.83                      // 1.0 = top hit
}

// get_material(course_id, lesson_id) -> the lesson's metadata and its ordered chunk_ids
```

### Chat server

```jsonc
// POST /chat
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
      { "id": "q2", "type": "short", "prompt": "...", "choices": null, "citation_index": 0 }
    ]
  },
  "flashcards": [                    // empty unless flashcards were made
    { "front": "What does O(n) mean?", "back": "...", "citation_index": 0 }
  ],
  "open": null,                      // a citation the page opens right away (show_video)
  "suggestions": ["Explain that with an example", "Quiz me on this", "Make flashcards"],
  "message_id": "m_1a2b3c4d5e"
}

// POST /check_answer  { "student_id", "quiz_id", "question_id", "answer" }
//   -> { "correct": true|false, "feedback": "...", "citations": [...] }
// GET  /courses?student_id=s123  -> [{ "course_id": "...", "title": "..." }]
// POST /feedback  { "student_id", "course_id", "message_id", "rating": "up" | "down" | null }  -> { "ok": true }
// GET  /memory?student_id=s123       what the tutor remembers, as JSON
// GET  /memory/view?student_id=s123  the same as a small HTML page
```

Quiz answers stay on the server: the page sends the student's answer to `/check_answer` instead of receiving the
answer key.

## Test courses

Two very different subjects, so the design is checked on both without code changes.

- `mit-6006-s20` / `lec01`: MIT 6.006 Introduction to Algorithms (Spring 2020), Lecture 1: Algorithms and
  Computation. [Lecture page](https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-spring-2020/resources/lecture-1-algorithms-and-computation/)
  with video, transcript and lecture notes.
- `mit-913-s19` / `lec02`: MIT 9.13 The Human Brain (Spring 2019), Lecture 2: Neuroanatomy (Prof. Nancy Kanwisher).
  [Lecture page](https://ocw.mit.edu/courses/9-13-the-human-brain-spring-2019/resources/lecture-2-neuroanatomy/),
  [video mp4](https://archive.org/download/MIT9.13S19/MIT9_13S19_lec02_300k.mp4),
  [transcript PDF](https://ocw.mit.edu/courses/9-13-the-human-brain-spring-2019/2e0ce075c0db01906a42a477ea5c85a9_bAkuNXtgrLA.pdf),
  [lecture notes page](https://ocw.mit.edu/courses/9-13-the-human-brain-spring-2019/pages/lecture-notes/).

Both are MIT OpenCourseWare, licensed [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/): fine for
non-commercial research, keep the attribution. Videos are not committed (`*.mp4` is git-ignored); links, PDFs and
captions live in `data/courses/<course_id>/<lesson_id>/`.

## Repo layout

```
tutor/
  content/        course chunks, search index, search_course_content, get_material, content tools
  agent/          prompts.py, loop.py (tutor), tools.py (quiz, flashcards, show_video, mock grades), server.py, CLI
  memory/         student memory: backends, progress, memory tools, /memory view
web/              chat page: index.html, app.js, api.js, styles.css, fake-endpoint.json
data/
  courses/
    mit-6006-s20/lec01/   captions, chunks.jsonl, notes.pdf, transcript.pdf, lesson.json, source.md
    mit-913-s19/lec02/    captions, chunks.jsonl, slides.pdf, transcript.pdf, lesson.json, source.md
  memory/         local mem0 store and progress db (git-ignored)
logs/             chat logs (git-ignored)
tests/            agent/, content/, test_memory.py
docs/             browser-agent-guide.html
```

## Stack

Python 3.11+, `uv` or pip, OpenAI API (tool calling), mem0 for student memory, SQLite full-text search plus local
fastembed embeddings for course search, FastAPI and uvicorn for the chat server, plain HTML, CSS and JS for the page,
`pytest` and `ruff`.

The backend structure follows [matheusmaldaner/browser-agent](https://github.com/matheusmaldaner/browser-agent): a
plain tool-use loop, one `tools.py` listing what the agent can do, sessions locked to the data they may touch, and
JSONL run logs. Study guide: [docs/browser-agent-guide.html](docs/browser-agent-guide.html) (download and open in a
browser).

## Hosted demo

The same server runs the shareable demo:

- `SITE_PASSWORD` in `.env` puts a login in front of every page and endpoint.
- After logging in, `/students` lets you start a new student or continue as an existing one. The list and everything
  about each student (memories, quiz progress, chats) come from the memory backend, so use
  `MEMORY_BACKEND=mem0-platform` to keep it all in hosted mem0.
- Returning students see their earlier chats, and the tutor picks the conversation back up after a restart.
- `/admin` lists every student; each one shows what the tutor remembers, quiz progress and every chat.

To put it on a public address, run a Cloudflare Tunnel next to the server (once: `cloudflared tunnel login`,
`cloudflared tunnel create <name>`, `cloudflared tunnel route dns <name> <hostname>`, and a config whose ingress
sends `<hostname>` to `http://localhost:8000`):

```
scripts/demo.sh <name> https://<hostname>
```

It starts the server and the tunnel, checks the public `/healthz` every 20 seconds, and restarts whichever stopped
answering, for example after the laptop sleeps or the network changes. The site is up only while that machine is
awake. Logs go to `logs/server.log` and `logs/tunnel.log`. Add `protocol: http2` to the tunnel config if its
connections keep dropping on WSL.

## Tests

`uv sync --extra agent --extra memory --extra content --group dev`, then `pytest`. Tests that need real keys are
skipped unless `MEMORY_BACKEND=mem0` or `MEM0_API_KEY` is set.

## Troubleshooting

- `the model call failed: Missing credentials`: `OPENAI_API_KEY` is not set in `.env`, or the server was started from
  another folder.
- The page shows fake answers: it was opened from `python -m http.server` (port 8765). Open the server's address
  (http://localhost:8000) instead.
- Double-clicking `index.html` shows nothing: open it through the server as above.
- The public address shows Cloudflare's 502 page: the tunnel lost its connection (often after a VPN or network
  change) or the server is down. Restart the tunnel, and the server if http://localhost:8000 does not load.
- `Activate.ps1 cannot be loaded`: run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.
