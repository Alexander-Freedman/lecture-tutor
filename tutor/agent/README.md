# tutor/agent: the tutor loop and the chat server

Connects the parts. The chat page (`web/`) talks to this server, which asks an OpenAI model, gives it course search
(`tutor/content`) and student memory (`tutor/memory`) as tools, and sends back replies in the shape documented in the
root README.

Files:

- `prompts.py`: the tutor's rules. Search before explaining and cite the passage label, keep replies short, give
  hints rather than answers on graded work, save lasting facts about the student.
- `tools.py`: `create_quiz`, `create_flashcards`, `show_video`, mock `get_grades`, `get_upcoming_deadlines` and
  `list_my_courses`, and the quiz answer keys.
- `loop.py`: `Tutor`, the OpenAI tool-calling loop. One conversation per student and course; builds the `/chat`
  response.
- `server.py`: the HTTP routes. `GET /courses`, `POST /chat`, `POST /check_answer`, `POST /feedback`, `GET /memory`
  and `GET /memory/view`.
- `__main__.py`: the `serve` and `chat` commands.

## Run it

```
pip install -e ".[agent,memory,content]"   # or: uv sync --extra agent --extra memory --extra content
cp .env.example .env                        # set OPENAI_API_KEY
python -m tutor.agent serve                 # http://localhost:8000 (python -m tutor.agent serve 9000 for another port)
python -m tutor.agent chat mit-6006-s20     # or chat in the terminal
```

Then open http://localhost:8000: the server also serves the page, the student picker (`/students`) and `/admin`
(see `site.py` and the hosted demo section of the root README).

## How a message is answered

1. The page posts `{student_id, course_id, message}` to `/chat`.
2. Memory for that student and course goes into the system prompt (`context_block`).
3. The model calls tools until it is done: `search_course_content` (its hits become citations), memory tools,
   `create_quiz`, `create_flashcards`, `show_video` (the page opens the video at that moment) and the mock Canvas
   tools.
4. The reply, citations (only passages the model read), quiz (without answers), flashcards, `open`, `suggestions`
   and a `message_id` go back to the page.
5. `remember_turn` lets memory keep anything lasting the student said. Every message, answer check and thumbs
   rating is logged to `logs/chats.jsonl`, and the turn is saved to the student's chats in the memory backend
   (`/history`, `/admin`).

Quiz answers stay on the server. `/check_answer` grades the answer (multiple choice: exact choice; short answer: any
accepted phrase), records the result in memory progress, and only works for the student who got the quiz.

## Settings (.env)

- `TUTOR_MODEL`: default `gpt-5.4-mini`
- `TUTOR_REASONING_EFFORT`: optional, passed to the model; Luna models get `none`, since they reject tool calls otherwise
- `TUTOR_MAX_TURNS`: tool rounds per message, default 12
- `TUTOR_WEB_ORIGINS`: other addresses allowed to call the server, default `http://localhost:8765,http://127.0.0.1:8765`
- `SITE_PASSWORD`: when set, every page and endpoint needs a login first
- Memory and content settings: see their READMEs

## Limits

- Quizzes live in server memory, so a restart forgets unanswered ones. Conversations come back from the saved chats
  (the last 10 turns per course), and memory and progress are kept when a lasting memory backend is set.
- Grades and deadlines are mock data until a Canvas API wrapper exists.
- `/courses` lists every built course for every student; enrollment is not checked yet.
- The student id comes from the page. It must come from the Canvas login (LTI) before real students use it.
