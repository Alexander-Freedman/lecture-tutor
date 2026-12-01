# tutor/memory: student memory

What the tutor remembers about each student, in two layers:

- Profile notes: how the student likes to learn, background, misconceptions and goals, as short sentences. Stored
  with mem0 and found by search. General notes follow the student to every course; course notes stay in that course.
- Quiz progress: per student, course and concept, the attempts, correct answers and recent results. Exact numbers
  that must update in place.

Mastery is never written by an LLM. Code computes it: at least 3 attempts and the last 3 correct.

Every chat session gets a `StudentMemory` locked to one student and one course (like `LeasedVault` in
browser-agent). The model never passes a `student_id`, so it cannot read or write another student's memory.

## Use it from the agent loop

```python
from tutor.memory import build_service, MEMORY_TOOLS, MEMORY_TOOL_NAMES, dispatch

service = build_service()                          # once at startup
mem = service.session(student_id, course_id)       # once per chat session

# each turn
system = BASE_PROMPT + "\n\n" + mem.context_block(user_message)
tools = COURSE_TOOLS + MEMORY_TOOLS
... run the tool-use loop; for a tool named in MEMORY_TOOL_NAMES: dispatch(name, args, mem) ...
mem.remember_turn(user_message, final_reply)        # keeps anything lasting the student said
```

Tools the model gets: `recall_student`, `save_student_note`, `record_result`, `get_progress`. The server's
`/check_answer` records quiz results itself, so mastery stays current.

`remember_turn` sends only the student's own words to mem0, not the tutor's reply, so session events like
"Assistant created flashcards" are not saved. What mem0 is told to keep and skip is `TUTOR_INSTRUCTIONS` in
`backends.py`: it keeps preferences, background, misconceptions and goals, and skips lecture content, quiz answers,
"learning style" labels and sensitive details.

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

## Backends

`MEMORY_BACKEND` in `.env` picks one:

- `memory` (default): in-process, no keys, no downloads. Forgotten when the server stops. For tests and quick runs.
- `mem0`: open-source mem0 running locally. An LLM extracts memories (OpenAI by default, same key as the tutor);
  embeddings run locally with fastembed. The Qdrant folder, mem0's history db and a SQLite quiz progress table all
  live under `data/memory/` (git-ignored). mem0's usage telemetry is turned off.
- `mem0-platform`: hosted mem0 at app.mem0.ai, using `MEM0_API_KEY`. Memories show on the mem0 dashboard and nothing
  is stored on this machine. Quiz progress is kept as one mem0 record per concept with the counts in its metadata,
  updated in place, so there is no SQLite in this mode. Extraction runs on mem0's servers, and the code polls the
  add event for the results.

## Replacing outdated memories

mem0 2.x only ever adds memories: it removed UPDATE and DELETE in
[mem0ai/mem0#4805](https://github.com/mem0ai/mem0/pull/4805), and the hosted platform behaves the same. So after
every add, `_reconcile` in `backends.py` finds the student's similar older memories and asks an LLM
(`RECONCILE_PROMPT`) which of them the new memory contradicts, repeats or makes outdated, then deletes those. For
example, "prefers long answers" is removed when "wants short answers" arrives.

This costs one extra small LLM call, and only when a similar older memory exists. If the call fails, the new memory
is still kept. On `mem0-platform` the call goes to OpenAI with `MEMORY_LLM_MODEL`, else `TUTOR_MODEL`, else
`gpt-5.4-mini`.

## Settings (.env)

- `MEMORY_BACKEND`: `memory`, `mem0` or `mem0-platform`
- `MEMORY_LLM_PROVIDER`: `openai` (default, uses `OPENAI_API_KEY`) or `anthropic` (then set `ANTHROPIC_API_KEY` and
  `MEMORY_LLM_MODEL`)
- `MEMORY_LLM_MODEL`: blank = `TUTOR_MODEL`, else mem0's default for that provider
- `MEMORY_HOME`: where `mem0` keeps its files, default `data/memory`
- `MEM0_API_KEY`: only for `mem0-platform`

## Setup

```
pip install -e ".[memory]"        # or: uv sync --extra memory
cp .env.example .env              # set OPENAI_API_KEY and MEMORY_BACKEND
python -m tutor.memory demo                    # in-memory
python -m tutor.memory demo --backend mem0     # local mem0 (first run downloads the embedding model)
pytest tests/test_memory.py
```

The demo saves a preference in one course and shows it in another, while quiz progress stays per course.

## See what it remembers

With the chat server running (`python -m tutor.agent serve`), open
http://localhost:8000/memory/view?student_id=s123 (the page's test student is `s123`). It lists every memory, which
courses it applies to, and quiz progress per course. JSON version: `/memory?student_id=s123`. Local mem0 can only be
opened by one program at a time, so look through the server rather than a separate script.

## Privacy

`service.forget_student(student_id)` deletes a student's memories and progress. Before real students use this,
check IRB and FERPA with Prof. Aggarwal and keep `data/memory/` off shared drives.
