"""quick demo:  python -m tutor.memory demo  [--backend mem0]

shows the two layers working: a preference saved in one course shows up in another course,
while quiz progress stays per course.
"""

import argparse

from . import build_service


def demo(backend: str) -> None:
    service = build_service(backend)

    algo = service.session("demo-student", "mit-6006-s20")
    algo.save_note("Wants a worked example before the formal definition", kind="preference")
    algo.remember_turn(
        "I keep mixing up big O and big Theta, I have my midterm next week",
        "Big O is an upper bound; Big Theta is a tight bound. Here's an example...",
    )
    for correct in (False, True, True, True):
        algo.record_result("asymptotic notation", correct)
    algo.record_result("peak finding", False)

    print("== algorithms course ==")
    print(algo.context_block("big theta"))

    brain = service.session("demo-student", "mit-913-s19")
    print("\n== brain course, same student ==")
    print(brain.context_block("hippocampus"))

    other = service.session("someone-else", "mit-6006-s20")
    print("\n== different student, algorithms course ==")
    print(other.context_block("big theta"))


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m tutor.memory")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo", help="show profile vs per-course progress")
    d.add_argument("--backend", choices=["memory", "mem0", "mem0-platform"], default="memory")
    args = p.parse_args()
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    if args.cmd == "demo":
        demo(args.backend)


if __name__ == "__main__":
    main()
