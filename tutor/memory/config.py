"""mem0 settings, read from the environment (.env)

defaults keep everything on this machine except the LLM call:
- LLM: Anthropic or OpenAI (MEMORY_LLM_PROVIDER, model id from MEMORY_LLM_MODEL in .env)
- embeddings: fastembed, runs locally, no second API key
- vector store: Qdrant in a local folder
mem0's anonymous usage telemetry is switched off: these are student conversations.
"""

import os
from pathlib import Path

DEFAULT_HOME = Path("data") / "memory"
DEFAULT_EMBED_MODEL = "BAAI/bge-small-en-v1.5"
DEFAULT_EMBED_DIMS = 384


def memory_home() -> Path:
    return Path(os.environ.get("MEMORY_HOME", DEFAULT_HOME))


def mem0_config() -> dict:
    os.environ.setdefault("MEM0_TELEMETRY", "False")

    provider = os.environ.get("MEMORY_LLM_PROVIDER", "anthropic").strip().lower()  # "anthropic" or "openai"
    model = os.environ.get("MEMORY_LLM_MODEL", "").strip()
    if not model:
        raise RuntimeError("set MEMORY_LLM_MODEL in .env (the model mem0 uses to extract memories)")
    key = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}.get(provider)
    if not key:
        raise RuntimeError("MEMORY_LLM_PROVIDER must be 'anthropic' or 'openai'")
    if not os.environ.get(key):
        raise RuntimeError(f"set {key} in .env")

    home = memory_home()
    dims = int(os.environ.get("MEMORY_EMBED_DIMS", DEFAULT_EMBED_DIMS))
    return {
        "llm": {
            "provider": provider,
            "config": {"model": model, "temperature": 0.1, "max_tokens": 1500},
        },
        "embedder": {
            "provider": "fastembed",
            "config": {
                "model": os.environ.get("MEMORY_EMBED_MODEL", DEFAULT_EMBED_MODEL),
                "embedding_dims": dims,
            },
        },
        "vector_store": {
            "provider": "qdrant",
            "config": {
                "collection_name": "student_memory",
                "path": str(home / "qdrant"),
                "on_disk": True,
                "embedding_model_dims": dims,
            },
        },
        "history_db_path": str(home / "history.db"),
    }
