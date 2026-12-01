# web: the chat page

Plain HTML, CSS and JS, no build step. It talks to the chat server in `tutor/agent`, or runs on fake replies when no
server is set.

## Run it

From the repo folder:

```powershell
python -m http.server 8765 --directory web
```

Then open http://localhost:8765. Opening `index.html` by double-clicking won't work, because the browser blocks
loading `fake-endpoint.json` from a file.

Try "Quiz me", "Make flashcards", any other question, switching the course picker, and clicking a citation.

## Connect it to the server

1. Start the server: `python -m tutor.agent serve` (http://localhost:8000).
2. In `api.js` set `const API_BASE = "http://localhost:8000";` and reload. Don't commit that change.
3. The server only accepts requests from the addresses in `TUTOR_WEB_ORIGINS` (default `http://localhost:8765` and
   `http://127.0.0.1:8765`).

API keys live only on the server. The page never sees them.

## Files

- `index.html`: page structure. Canvas-style navigation (mockup), header with course picker and reset button, chat,
  source panel.
- `styles.css`: look and layout, including the phone layout.
- `app.js`: messages, citation links, the video and PDF panel, quiz cards, flashcards, thumbs up and down.
- `api.js`: the only file that talks to the server. `API_BASE = null` means fake data.
- `fake-endpoint.json`: made-up replies in the `/chat` shape. Timestamps and answers are fake.
- `assets/`: the UF logo slot (see `assets/README.md`).

## What it does

- Course picker from `GET /courses`. Each course keeps its own chat when you switch; "Reset chat" clears the screen
  only (memory stays on the server).
- Chat through `POST /chat`: typing indicator, Enter to send, Shift+Enter for a new line, an error message if the
  server fails.
- Replies are escaped before display (no HTML injection), with simple bold, italic and code formatting.
- Follow-up suggestions from the reply's `suggestions` appear as buttons above the input.
- Citations: video citations open a panel that plays the lecture at that second (YouTube embed, or `.mp4#t=272`).
  PDFs from other sites open on the course website through a link, since those sites block embedding; same-site
  PDFs show inline at `#page=N`.
- When the tutor calls `show_video`, the reply's `open` citation opens in the panel right away.
- Quiz cards: multiple choice and short answer. Answers go to `POST /check_answer`, so the page never holds the
  answer key. Feedback shows in green or red, with "Try again" when wrong. A right answer turns the question green
  and drops confetti, skipped when the system's reduce motion setting is on.
- Flashcards: one card at a time. Tap to flip; swipe, Previous and Next, or the arrow keys to change cards.
- Thumbs up and down on each reply go to `POST /feedback` with the reply's `message_id`.
- Works at phone width: the navigation hides and the source panel moves under the chat.

## Limits

- The student id is fixed to `s123` in `api.js`. It should come from the Canvas login (LTI launch), never from the
  page.
- Chat history is not kept across page reloads.
- Replies arrive whole; there is no streaming.
- The page name "Lecture Tutor" is a placeholder.
