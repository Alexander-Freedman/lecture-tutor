# tutor/memory: student memory

Owner: Alex. Used by the agent backend (Mentee B) on every turn.

What the tutor remembers about each student, in two layers:

| | Profile (mem0) | Progress (our SQLite table) |
|---|---|---|
| Holds | how they like to learn, background, misconceptions, goals (short sentences) | per concept: attempts, correct, mastered |
| Scope | the student; general notes follow them to **every course**, course notes stay in that course | student + course |
| Why here | fuzzy, free text, needs search | exact counts that update on every answer |

Every chat session gets a `StudentMemory` **locked to one student and one course** (like `LeasedVault` in the
browser-agent repo). The model never passes a `student_id`, so it can't read or write another student's memory.

## Use it from the agent loop (Mentee B)

```python
from tutor.memory import build_service, MEMORY_TOOLS, MEMORY_TOOL_NAMES, dispatch

service = build_service()                          # once at startup
mem = service.session(student_id, course_id)       # once per chat session

# each turn
system = BASE_PROMPT + "\n\n" + mem.context_block(user_message)
tools = COURSE_TOOLS + MEMORY_TOOLS
... run the tool-use loop; for a tool named in MEMORY_TOOL_NAMES: dispatch(name, args, mem) ...
mem.remember_turn(user_message, final_reply)        # mem0 pulls out anything worth keeping
```

Tools the model gets: `recall_student`, `save_student_note`, `record_result`, `get_progress`.
After `check_answer`, call `record_result(concept, correct)` so mastery stays current.

`context_block()` looks like:

```
How this student likes to learn:
- Wants a worked example before the formal definition
Relevant things we know about this student:
- Confuses big O with big Theta
Concepts they are still working on in this course:
- peak finding (0/1 correct)
Already mastered: asymptotic notation
```

Mastery rule (MVP): at least 3 attempts and the last 3 correct.

## Backends

- `memory` (default): in-memory, no keys, no downloads. For tests and for building the agent before mem0 is set up.
- `mem0`: the real one. An LLM (OpenAI by default, same key as the tutor; or Claude) extracts memories; embeddings run locally (fastembed); vectors in a local Qdrant
  folder under `data/memory/` (git-ignored). mem0's usage telemetry is turned off.

What mem0 is told to keep and skip is in `TUTOR_INSTRUCTIONS` in `backends.py` (keeps preferences, background,
misconceptions, goals; skips lecture content, quiz answers, "learning style" labels, sensitive details).

**Newer memories replace older ones.** mem0 2.x only adds (it dropped its update/delete step in
[mem0ai/mem0#4805](https://github.com/mem0ai/mem0/pull/4805)), so after every add `Mem0Backend._reconcile` looks up
the student's similar older memories and asks the LLM which ones the new memory contradicts, repeats, or makes
outdated (`RECONCILE_PROMPT`). Those are deleted with mem0's `delete()`, which keeps them in mem0's history. Example:
"Prefers long answers" is removed when "Wants short answers" arrives, and "Confuses big O and Theta" is removed
when the student says they get it now. It costs one extra LLM call only when a similar older memory exists, and
if that call fails the new memory is still kept.

## Setup

```
pip install -e ".[memory]"        # or: uv sync --extra memory
cp .env.example .env              # set OPENAI_API_KEY and MEMORY_BACKEND=mem0
python -m tutor.memory demo                    # in-memory
python -m tutor.memory demo --backend mem0     # real mem0 (first run downloads a ~130 MB embedding model)
pytest tests/test_memory.py
```

## See what it remembers

With the chat server running (`python -m tutor.agent serve`), open
**http://localhost:8000/memory/view?student_id=s123** (the page's test student is `s123`). It lists every memory
(and which courses it applies to) plus quiz progress per course. JSON version: `/memory?student_id=s123`.

## Privacy

`service.forget_student(student_id)` deletes a student's memories and progress. If real students use this, check
IRB / FERPA with Prof. Aggarwal first and keep `data/memory/` off shared drives.

## Not done yet

- mem0's automatic extraction (`remember_turn` with the mem0 backend) needs a real API key to test.
- Postgres/pgvector instead of local Qdrant + SQLite when we deploy.
- Session summaries at the end of a chat.
