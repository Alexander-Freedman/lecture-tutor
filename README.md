# lecture-tutor

An MVP AI tutor grounded in **one lecture**. A student chats with it, asks for quizzes and flashcards, and it
remembers how that student learns. Later the goal is to generalize it to any lecture.

Research project in Prof. Ashish Aggarwal's Computational Reasoning Group (University of Florida).
Team: Alex Freedman, Luana Kunzler Maldaner, Alfred Navarro.

> Status: **planning**. No code yet. We are reading the reference repo first (see [docs/](docs/)).

## The idea

```
            ┌──────────────┐
 lecture ──▶│   ingest     │──▶  LECTURE DB  (slides, transcript, text, key concepts)
            └──────────────┘          │  shared by every student
                                      ▼
 student ◀──▶  tutor chat (text, quizzes, flashcards)
                                      │
                                      ▼
                              STUDENT MEMORY (built up as the student talks)
```

- **Input:** a lecture broken into slides, transcript and any written text. This becomes the **lecture database**.
- **Student side:** the student chats with the tutor. As they talk, it builds a **student memory**: how they learn
  best, what they know, what they struggle with.
- **The two stay separate.** Change the lecture and the lecture data swaps out. Change the student and the lecture
  data stays, while the student memory swaps out.

### Proposed refinement (to discuss)

Split student memory in two:

| | Student profile | Progress (student × lecture) |
|---|---|---|
| Holds | preferences (examples first, short answers), background | concepts mastered, mistakes, quiz history, session summaries |
| Keyed by | `student_id` | `student_id` + `lecture_id` |
| New lecture | stays | resets |
| New student | changes | changes |

Plus a **concept list** per lecture (10–30 key ideas with IDs) so quizzes, flashcards and progress all hang off the
same concepts. All of this can live in one Postgres database (pgvector for search) with separate tables.

## MVP scope

In:
- Chat that answers from the lecture, citing slide number and timestamp
- Quiz on request (multiple choice + short answer graded by the model)
- Flashcards on request
- Student profile + per-lecture progress

Out for now: podcast/audio generation, voice, multiple lectures in one session, web search.

## Design reference

We're modeling the code structure on
[matheusmaldaner/browser-agent](https://github.com/matheusmaldaner/browser-agent): a plain tool-use loop, a single
`tools.py` that lists everything the agent can do, a per-run "lease" that limits what data the agent can touch, run
logs as JSONL, and a demo fixture to test against.

Study guide for that repo: [docs/browser-agent-guide.html](docs/browser-agent-guide.html) (download and open in a
browser).

Planned layout (not built yet):

```
tutor/
  cli.py        ingest <lecture>; chat --student X --lecture Y
  agent/        loop.py, tools.py, prompts.py, run_log.py
  lecture/      ingest (slides + transcript -> chunks + concepts), store
  memory/       student profile + per-lecture progress, scoped to one student per chat
  demo/         one sample lecture
tests/
```

## Open questions

1. Is this part of Cipher (inside Canvas) or a standalone prototype?
2. What format is the lecture in (video recording, PDF/PPTX slides, both)? Which lecture?
3. Will real students use the MVP? If yes, check IRB / FERPA with Prof. Aggarwal first.
4. Which LLM / API do we use, and is there a budget?
5. Deadline and who owns which part (ingest + lecture DB / chat + tools / memory)?
6. How do we evaluate it (e.g. a fixed question set scored for accuracy and grounding)?

## Setup (once there is code)

```
cp .env.example .env   # add your API key
```
