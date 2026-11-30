# lecture-tutor

An MVP AI tutor grounded in **one lecture at a time**. A student chats with it, asks for quizzes and flashcards, and
it remembers how that student learns. Swap the lecture and the student keeps their profile; swap the student and the
lecture stays the same.

Research project in Prof. Ashish Aggarwal's Computational Reasoning Group (University of Florida).
Team: Alex Freedman, Luana Kunzler Maldaner, Alfred Navarro. Advising: Matheus Kunzler Maldaner.

> **Status: planning.** The work is split into three parts that can be built **independently**. Each part only
> talks to the others through the interfaces in [Contracts](#contracts), so nobody has to wait on anybody.

---

## The two test lectures

We build against two very different lectures on purpose. If the tutor works on both without code changes, the
"swap the lecture" design works.

| `lecture_id` | Lecture | Source material |
|---|---|---|
| `mit-6006-s20-l01` | MIT 6.006 Introduction to Algorithms (Spring 2020), Lecture 1: Algorithms and Computation | [lecture page](https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-spring-2020/resources/lecture-1-algorithms-and-computation/): video, transcript, lecture notes |
| `mit-7016-f18-l01` | MIT 7.016 Introductory Biology (Fall 2018), Lecture 1: Welcome; Introduction and Course Organization | [lecture page](https://ocw.mit.edu/courses/7-016-introductory-biology-fall-2018/resources/lecture-1-welcome-introduction-and-course-organization/): video ([mp4](https://archive.org/download/MIT7.016F18/MIT7_016F18_lec01_300k.mp4)), [transcript PDF](https://ocw.mit.edu/courses/7-016-introductory-biology-fall-2018/de25a64aa6719616a9435a93f9547c6e_KlVHqq38KJU.pdf); no slides |

Both are MIT OpenCourseWare, licensed **CC BY-NC-SA 4.0**: fine for non-commercial research, keep the attribution,
and don't commit the videos (too big). Transcripts and notes go in `data/lectures/<lecture_id>/`.

Note: the 7.016 lecture has **no slides**, only video + transcript. Part 1 has to handle a lecture with and without
slides/notes.

---

## How it fits together

```
                 PART 1: Lecture                         PART 3: Student memory
   transcript ─▶ ingest ─▶ LECTURE STORE                 STUDENT STORE
   notes/slides           chunks + concepts               profile (per student)
                          (per lecture)                   progress (per student × lecture)
                                │                                 ▲   │
                                │ search / concepts               │   │ recall / progress
                                ▼                                 │   ▼
                         ┌──────────────────────────────────────────────┐
              student ◀─▶│ PART 2: Tutor agent                           │
                         │ chat loop + tools (answer, quiz, flashcards)  │
                         └──────────────────────────────────────────────┘
```

Each chat session is **locked to one `student_id` and one `lecture_id`** when it starts (the "lease" idea from the
reference repo). Tools can only touch that student's memory and that lecture's content.

---

## The three parts

Each part owns its folder. Don't edit another part's folder without telling its owner; change the shared
[contracts](#contracts) only by agreement (open a PR and tag everyone).

### Part 1: Lecture ingest + lecture store  ·  owner: _____  ·  folder `tutor/lecture/`

Turn a lecture's raw files into something the tutor can search and teach from.

- **Input:** `data/lectures/<lecture_id>/` containing a transcript (PDF or text) and optionally notes/slides (PDF).
- **Do:** extract text, split into chunks (~150–400 words), keep where each chunk came from (page number, transcript
  position or timestamp if available), embed the chunks, and pull out **10–30 key concepts** per lecture with short
  definitions.
- **Output:** a lecture store that answers `search()`, `get_chunk()` and `list_concepts()` (see contracts).
- **Done when:** `python -m tutor.lecture ingest mit-7016-f18-l01` and `... mit-6006-s20-l01` both work, and a search
  for a topic from each lecture returns the right chunks with sources.

### Part 2: Tutor agent + tools  ·  owner: _____  ·  folder `tutor/agent/`

The chat itself: a plain tool-use loop (like `agent/loop.py` in the reference repo) where the model decides when to
look things up, quiz, or save something about the student.

- **Tools the model gets:** `search_lecture`, `list_concepts`, `make_quiz`, `grade_answer`, `make_flashcards`,
  `recall_student`, `save_student_note`, `record_result` (each one calls Part 1 or Part 3 through the contracts).
- **Rules:** answers come from the lecture and cite their source (page/timestamp). If the lecture doesn't cover it,
  say so. Hints before answers.
- **Also:** CLI `python -m tutor chat --student S --lecture L`, and a run log (`logs/<run>/events.jsonl`) of every
  message, tool call and result: we need this for the research side.
- **Done when:** a student can chat about either lecture, ask for a 5-question quiz and flashcards, and the answers
  cite the lecture.
- Until Parts 1 and 3 are ready, use the **fakes** in `tutor/fakes.py` (see below).

### Part 3: Student memory  ·  owner: _____  ·  folder `tutor/memory/`

Remember each student across sessions, kept in two layers:

| | Profile | Progress |
|---|---|---|
| Holds | how they like to learn (examples first, short answers), background, recurring confusions | per concept: mastered or not, quiz attempts, mistakes; short session summaries |
| Keyed by | `student_id` | `student_id` + `lecture_id` |
| New lecture | **stays** | starts fresh |

- **Option to evaluate:** [mem0](https://github.com/mem0ai/mem0) for the free-text profile side
  (`user_id` = student, `run_id` = lecture). It only *adds* memories and never overwrites, so keep **our own
  progress table** for mastery, which has to be updated.
- **Don't store "learning styles"** (visual/auditory etc.); that idea doesn't hold up in the research. Store what the
  student actually does and asks for.
- **Done when:** after a chat and a quiz, a new session for the same student recalls their preferences, and
  `get_progress()` shows which concepts they got right/wrong; a different lecture shows a fresh progress list but the
  same profile.

---

## Contracts

The only things the parts share. Build against these; anything else inside your folder is up to you.
Put them in `tutor/contracts.py` (Python dataclasses + `Protocol`s) in the first PR.

```python
# ---- shared data ----
@dataclass
class Chunk:
    id: str              # "mit-7016-f18-l01:0042"
    lecture_id: str
    text: str
    source: str          # human-readable citation: "transcript p.3" or "notes p.2" or "12:40"

@dataclass
class Concept:
    id: str              # "mit-6006-s20-l01:asymptotic-notation"
    lecture_id: str
    name: str
    summary: str         # 1-2 sentences
    chunk_ids: list[str] # where it's taught

# ---- Part 1 provides ----
class LectureStore(Protocol):
    def search(self, lecture_id: str, query: str, k: int = 5) -> list[Chunk]: ...
    def get_chunk(self, chunk_id: str) -> Chunk: ...
    def list_concepts(self, lecture_id: str) -> list[Concept]: ...

# ---- Part 3 provides ----
class StudentMemory(Protocol):
    def recall(self, student_id: str, query: str, lecture_id: str | None = None) -> list[str]: ...
    def save_note(self, student_id: str, note: str, lecture_id: str | None = None) -> None: ...
    def record_result(self, student_id: str, lecture_id: str, concept_id: str, correct: bool) -> None: ...
    def get_progress(self, student_id: str, lecture_id: str) -> dict[str, dict]: ...  # concept_id -> {attempts, correct, mastered}
    def end_session(self, student_id: str, lecture_id: str, transcript: list[dict]) -> None: ...  # summarize + save

# ---- Part 2 provides ----
# tutor.agent.chat(student_id, lecture_id, lecture: LectureStore, memory: StudentMemory)
```

**Fakes:** `tutor/fakes.py` has a `FakeLectureStore` (3 hard-coded chunks and 2 concepts) and an in-memory
`FakeStudentMemory`. Part 2 develops against them from day one; Parts 1 and 3 test that their real versions are
drop-in replacements.

---

## Repo layout

```
tutor/
  contracts.py      shared dataclasses + Protocols (everyone)
  fakes.py          fake stores for testing (everyone)
  lecture/          Part 1
  agent/            Part 2   (loop.py, tools.py, prompts.py, run_log.py, cli)
  memory/           Part 3
data/
  lectures/
    mit-6006-s20-l01/   transcript + notes + source.md (links, license)
    mit-7016-f18-l01/   transcript + source.md
tests/
docs/
  browser-agent-guide.html
```

## Stack (proposed, change by agreement)

Python 3.11+, `uv` for packages, Anthropic API for the tutor model, Postgres + pgvector (or SQLite to start) for
storage, `pytest` + `ruff`. Keys go in `.env` (copy `.env.example`); never commit `.env`.

## How we work

1. Branch per part: `part1/...`, `part2/...`, `part3/...`. Open a pull request into `main`; one teammate reviews.
2. Contract changes: separate PR, everyone approves.
3. Keep `main` runnable: tests pass before merging.
4. Write down decisions and open questions in GitHub Issues so all three of us see them.

## Design reference

Code structure is modeled on
[matheusmaldaner/browser-agent](https://github.com/matheusmaldaner/browser-agent): a plain tool-use loop, one
`tools.py` listing everything the agent can do, a per-run lease limiting what data it can touch, JSONL run logs, and
a demo fixture. Study guide: [docs/browser-agent-guide.html](docs/browser-agent-guide.html) (download and open in a
browser).

## Open questions

1. Who owns which part? (fill in the owners above)
2. Is this standalone or will it plug into Cipher (Canvas) later?
3. Will real students use it? If yes, check IRB / FERPA with Prof. Aggarwal first.
4. API keys and budget: whose account?
5. How do we evaluate it? Proposal: 20 fixed questions per lecture, scored for correctness and correct citation.
6. Deadline / first demo date?
