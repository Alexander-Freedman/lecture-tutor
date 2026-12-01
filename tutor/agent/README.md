# tutor/agent: the tutor loop and the chat server

Connects the parts: the chat page (`web/`) talks to this server, which asks an OpenAI model, gives it the course search
(`tutor/content`) and student memory (`tutor/memory`) as tools, and sends back replies in README contract 2.

| file | what it does |
|---|---|
| `prompts.py` | the tutor's rules: cite the lecture, short answers, hints not answers on graded work |
| `tools.py` | `create_quiz`, `create_flashcards`, mock `get_grades` / `get_upcoming_deadlines` / `list_my_courses`, quiz answer keys |
| `loop.py` | `Tutor`: the OpenAI tool-calling loop, one conversation per student + course, builds the contract 2 response |
| `server.py` | http routes for the page: `GET /courses`, `POST /chat`, `POST /check_answer`, `POST /feedback` |

## Run it

```
pip install -e ".[agent,memory,content]"   # or: uv sync --extra agent --extra memory --extra content
cp .env.example .env                        # set OPENAI_API_KEY
python -m tutor.agent serve                 # http://localhost:8000
python -m tutor.agent chat mit-6006-s20     # or chat in the terminal
```

Then in `web/api.js` set `API_BASE = "http://localhost:8000"` and open the page.

## How a message is answered

1. the page posts `{student_id, course_id, message}` to `/chat`
2. memory for that student + course goes into the system prompt (`context_block`)
3. the model calls tools until it's done: `search_course_content` (hits become citations), memory tools,
   `create_quiz` / `create_flashcards`
4. the reply, citations (only the passages it read), quiz (without answers) and flashcards go back to the page
5. `remember_turn` lets memory keep anything worth keeping; everything is logged to `logs/chats.jsonl`

Quiz answers stay here. `/check_answer` grades (mcq: exact choice, short: any accepted phrase), records the result
in memory progress, and only works for the student who got the quiz.

## Settings (.env)

- `TUTOR_MODEL` (default `gpt-5-mini`), `TUTOR_MAX_TURNS` (tool rounds per message, default 12)
- `TUTOR_WEB_ORIGINS`: addresses allowed to call the server (default `http://localhost:8765`)
- memory and content settings: see their READMEs

## Not done yet

- conversations and quizzes live in server memory, so a restart forgets them (memory/progress is kept)
- grades and deadlines are mock data until a canvas api wrapper exists
- the student id comes from the page; it must come from the canvas login (lti) before real students use it
