# web/ — the chat page (Mentee C)

Plain HTML/CSS/JS, no build step. Runs on **fake data** until Mentee B's server exists.

## Run it

From the repo folder:

```powershell
python -m http.server 8765 --directory web
```

Then open http://localhost:8765. (Opening `index.html` by double-clicking won't work: the browser blocks
loading `fake-endpoint.json` from a file.)

Try: **Quiz me**, **Make flashcards**, any other question, switch the course picker, and click a citation chip.

## Files

| File | What it does |
|---|---|
| `index.html` | Page structure: Canvas-style navigation (mockup), header with course picker, chat, source panel |
| `styles.css` | Look and layout, light and dark mode, phone layout |
| `app.js` | Everything the page does: messages, citation chips, video/PDF panel, quiz cards, flashcards |
| `api.js` | The **only** file that talks to the backend. `API_BASE = null` means "use fake data" |
| `fake-endpoint.json` | Made-up replies in the exact shape of README contract 2. Timestamps and answers are fake |

## What works (tested in a browser)

- Course picker from `GET /courses`; each course keeps its own chat when you switch
- Chat with `POST /chat`: typing indicator, Enter to send, Shift+Enter for a new line, error message if the server fails
- Replies are escaped before display (no HTML injection), with simple **bold**, *italic* and `code`
- Canvas-style look: white pages, UF Canvas teal-blue navigation and blue accent (UF logo slot: see assets/README.md), square 4px buttons, Lato font, no emojis or pill shapes
- Citation links: video citations open a panel that plays the lecture **at that second**
  (YouTube embed or `.mp4#t=272`); PDF citations open the course site at `#page=N` in a new tab
- Quiz cards: multiple choice and short answer, "pick an answer first" check, answers go to `POST /check_answer`
  (the page never holds the answer key), feedback in green/red, "Try again" when wrong
- Right answers: the question turns green with a soft glow, the button says "Nice work!", and confetti falls
  (skipped if the computer's "reduce motion" setting is on)
- Flashcards: one card at a time; tap to flip, swipe left/right (or Previous/Next, or arrow keys) to change cards
- Works at phone width (navigation hides, the source panel moves under the chat)

## Switching to B's real server

1. B runs the server (e.g. on http://localhost:8000) with the three routes from contract 2.
2. In `api.js` set `const API_BASE = "http://localhost:8000";`
3. B's server must allow requests from the page's address (CORS), e.g. in FastAPI:
   `app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:8765"], allow_methods=["*"], allow_headers=["*"])`

The API keys (Anthropic, Mem0) live **only** on B's server. The page never sees them.

## To do / questions for the team

- [ ] **Agree on contract 2 with B.** The page follows the README version, plus three proposed additions
      (all optional, the page works without them):
  - `suggestions`: list of follow-up questions in the `/chat` response (shown as buttons above the input, like Cipher)
  - `message_id` in the `/chat` response, so thumbs up/down can point at a reply
  - `POST /feedback { student_id, course_id, message_id, rating: "up" | "down" | null }` for the thumbs
- [ ] **PDFs inside the page:** MIT's PDFs won't display inside another site, so they open in a new tab. If A serves
      lecture PDFs from our own server, the panel can show them inline (already supported for same-site PDFs).
- [ ] **Student id:** fixed to `s123` in `api.js` for the single-user mockup. Later it comes from the Canvas login
      (LTI launch), never from the page.
- [ ] **Chat history across reloads:** not kept yet. Needs a contract addition (e.g. `GET /history`) if we want it.
- [ ] **Memory panel (optional):** show "what the tutor remembers about you" from Mem0. Needs a contract addition.
- [ ] **Streaming replies** (words appearing as they're written) would need a streaming endpoint from B; not in the contract yet.
- [ ] **Name and branding:** the page says "Lecture Tutor" as a placeholder.
- [ ] **LTI launch** to run inside Canvas (later).
