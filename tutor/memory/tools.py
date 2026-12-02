"""memory tools for the agent backend's tool-use loop

the agent loop (tutor/agent/loop.py) adds MEMORY_TOOLS to the model's tools and routes these names to dispatch().
none of them take a student_id: the StudentMemory passed in is already locked to one student and course.
"""

from .scoped import KINDS, StudentMemory

MEMORY_TOOLS = [
    {
        "name": "recall_student",
        "description": (
            "Look up what we remember about the current student that is relevant to a topic: preferences, "
            "background, past confusions, goals. Use it before explaining something they may have struggled with."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Topic or question to look up"}},
            "required": ["query"],
        },
    },
    {
        "name": "save_student_note",
        "description": (
            "Save one short sentence about the current student that will help teach them later, e.g. "
            "'Wants a worked example before the formal definition'. Only save what the student said or clearly "
            "showed. Never save lecture content, quiz answers, or sensitive personal details."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "note": {"type": "string"},
                "kind": {"type": "string", "enum": list(KINDS)},
                "this_course_only": {
                    "type": "boolean",
                    "description": (
                        "true if it only applies to this course; "
                        "false (default) if it follows the student everywhere"
                    ),
                },
            },
            "required": ["note", "kind"],
        },
    },
    {
        "name": "record_result",
        "description": (
            "Record whether the student answered a question on a concept correctly. Call after check_answer."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "concept": {"type": "string", "description": "Concept name, e.g. 'asymptotic notation'"},
                "correct": {"type": "boolean"},
                "question_id": {"type": "string"},
            },
            "required": ["concept", "correct"],
        },
    },
    {
        "name": "get_progress",
        "description": (
            "See which concepts in this course the student has mastered and which they are still working on."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
]

MEMORY_TOOL_NAMES = {t["name"] for t in MEMORY_TOOLS}


def dispatch(name: str, args: dict, mem: StudentMemory) -> str:
    """run one memory tool and return the text the model sees"""
    if name == "recall_student":
        items = mem.recall(args["query"])
        if not items:
            return "nothing remembered about this yet"
        return "\n".join(f"- [{i.kind}] {i.text}" for i in items)

    if name == "save_student_note":
        mem.save_note(args["note"], args.get("kind", "preference"), bool(args.get("this_course_only", False)))
        return "saved"

    if name == "record_result":
        mem.record_result(args["concept"], bool(args["correct"]), args.get("question_id"))
        p = mem.progress().get(" ".join(args["concept"].lower().split()))
        return f"recorded: {p.correct}/{p.attempts} correct on {p.concept}" + (" (mastered)" if p.mastered else "")

    if name == "get_progress":
        progress = mem.progress()
        if not progress:
            return "no quiz results in this course yet"
        return "\n".join(
            f"- {p.concept}: {p.correct}/{p.attempts} correct" + (" (mastered)" if p.mastered else "")
            for p in sorted(progress.values(), key=lambda p: p.concept)
        )

    raise KeyError(f"not a memory tool: {name}")
