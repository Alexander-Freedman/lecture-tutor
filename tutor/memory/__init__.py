"""student memory: what the tutor remembers about each student

    from tutor.memory import build_service
    service = build_service()                       # mem0 if configured, else in-memory
    mem = service.session("s123", "mit-6006-s20")  # locked to one student + course
    prompt_context = mem.context_block(user_message)
    ... reply ...
    mem.remember_turn(user_message, reply)

see tutor/memory/README.md
"""

import os

from .backends import InMemoryBackend, Mem0Backend, MemoryBackend
from .progress import ProgressStore
from .scoped import MemoryService, StudentMemory
from .tools import MEMORY_TOOL_NAMES, MEMORY_TOOLS, dispatch
from .types import ConceptProgress, MemoryItem

__all__ = [
    "build_service", "MemoryService", "StudentMemory", "MemoryItem", "ConceptProgress",
    "InMemoryBackend", "Mem0Backend", "MemoryBackend", "ProgressStore",
    "MEMORY_TOOLS", "MEMORY_TOOL_NAMES", "dispatch",
]


def build_service(backend: str | None = None) -> MemoryService:
    """backend: "mem0" or "memory". default: MEMORY_BACKEND from .env, else "memory" (no keys needed)"""
    from .config import mem0_config, memory_home

    choice = (backend or os.environ.get("MEMORY_BACKEND", "memory")).lower()
    if choice == "mem0":
        home = memory_home()
        return MemoryService(Mem0Backend(mem0_config()), ProgressStore(home / "progress.sqlite"))
    if choice == "memory":
        return MemoryService(InMemoryBackend(), ProgressStore(":memory:"))
    raise ValueError(f"MEMORY_BACKEND must be 'mem0' or 'memory', not {choice!r}")
