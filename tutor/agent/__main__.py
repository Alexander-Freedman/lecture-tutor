"""python -m tutor.agent serve [port]        run the server for the chat page
python -m tutor.agent chat <course_id>      chat in the terminal
"""

import sys

from dotenv import load_dotenv

load_dotenv()

if len(sys.argv) > 1 and sys.argv[1] == "serve":
    import uvicorn

    uvicorn.run("tutor.agent.server:app", port=int(sys.argv[2]) if len(sys.argv) > 2 else 8000)
elif len(sys.argv) > 2 and sys.argv[1] == "chat":
    from .loop import Tutor

    tutor, course = Tutor(), sys.argv[2]
    print("type 'quit' to stop")
    while (msg := input("you: ").strip()) not in {"quit", "exit"}:
        out = tutor.chat("terminal", course, msg)
        print("\ntutor:", out["reply"])
        for c in out["citations"]:
            print("  source:", c["label"], c["url"])
        print()
else:
    print(__doc__)
