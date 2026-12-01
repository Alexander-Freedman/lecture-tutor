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

from .backends import InMemoryBackend, Mem0Backend, Mem0PlatformBackend, MemoryBackend
from .chats import InMemoryChats, JsonlChats, Mem0Chats
from .progress import Mem0ProgressStore, ProgressStore
from .scoped import MemoryService, StudentMemory
from .tools import MEMORY_TOOL_NAMES, MEMORY_TOOLS, dispatch
from .types import ConceptProgress, MemoryItem

__all__ = [
    "build_service", "MemoryService", "StudentMemory", "MemoryItem", "ConceptProgress",
    "InMemoryBackend", "Mem0Backend", "Mem0PlatformBackend", "MemoryBackend", "ProgressStore",
    "Mem0ProgressStore", "InMemoryChats", "JsonlChats", "Mem0Chats",
    "MEMORY_TOOLS", "MEMORY_TOOL_NAMES", "dispatch",
]


def build_service(backend: str | None = None) -> MemoryService:
    """backend: "memory" (no keys), "mem0" (local mem0 + sqlite) or "mem0-platform" (hosted mem0, nothing stored
    locally). default: MEMORY_BACKEND from .env, else memory"""
    from .config import mem0_config, mem0_platform_key, memory_home

    choice = (backend or os.environ.get("MEMORY_BACKEND", "memory")).lower()
    if choice == "mem0":
        home = memory_home()
        return MemoryService(Mem0Backend(mem0_config()), ProgressStore(home / "progress.sqlite"),
                             JsonlChats(home / "chats.jsonl"))
    if choice == "mem0-platform":
        from mem0 import MemoryClient

        client = MemoryClient(api_key=mem0_platform_key())  # one client for memories and progress
        return MemoryService(Mem0PlatformBackend(client), Mem0ProgressStore(client), Mem0Chats(client))
    if choice == "memory":
        return MemoryService(InMemoryBackend(), ProgressStore(":memory:"))
    raise ValueError(f"MEMORY_BACKEND must be 'memory', 'mem0' or 'mem0-platform', not {choice!r}")
