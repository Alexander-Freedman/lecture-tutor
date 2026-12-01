"""mem0 settings, read from the environment (.env)

defaults keep everything on this machine except the LLM call:
- LLM: OpenAI by default, same key as the tutor (MEMORY_LLM_PROVIDER=anthropic to use Claude instead).
  Model: MEMORY_LLM_MODEL, else TUTOR_MODEL, else mem0's own default for that provider.
- embeddings: fastembed, runs locally, no extra API key
- vector store: Qdrant in a local folder
mem0's anonymous usage telemetry is switched off: these are student conversations.
"""

import os
from pathlib import Path

DEFAULT_HOME = Path("data") / "memory"
DEFAULT_EMBED_MODEL = "BAAI/bge-small-en-v1.5"
DEFAULT_EMBED_DIMS = 384


def _openai_reasoning_model(model: str) -> bool:
    """blank = mem0's openai default, which is a gpt-5 model"""
    name = (model or "").lower().rsplit("/", 1)[-1]
    return not name or name.startswith(("gpt-5", "o1", "o3", "o4"))


def memory_home() -> Path:
    return Path(os.environ.get("MEMORY_HOME", DEFAULT_HOME))


def mem0_platform_key() -> str:
    """MEMORY_BACKEND=mem0-platform: hosted mem0, key from app.mem0.ai"""
    os.environ.setdefault("MEM0_TELEMETRY", "False")
    key = os.environ.get("MEM0_API_KEY", "").strip()
    if not key:
        raise RuntimeError("set MEM0_API_KEY in .env (MEMORY_BACKEND=mem0-platform)")
    if not os.environ.get("OPENAI_API_KEY"):
        raise RuntimeError("set OPENAI_API_KEY in .env (mem0-platform uses it to drop replaced memories)")
    return key


def memory_llm_model() -> str:
    """openai model for our own memory llm calls (reconcile on mem0-platform)"""
    return ((os.environ.get("MEMORY_LLM_MODEL") or "").strip() or (os.environ.get("TUTOR_MODEL") or "").strip()
            or "gpt-5.4-mini")


def mem0_config() -> dict:
    os.environ.setdefault("MEM0_TELEMETRY", "False")

    provider = os.environ.get("MEMORY_LLM_PROVIDER", "openai").strip().lower()
    key_var = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}.get(provider)
    if key_var is None:
        raise RuntimeError("MEMORY_LLM_PROVIDER must be 'openai' or 'anthropic'")
    if not os.environ.get(key_var):
        raise RuntimeError(f"set {key_var} in .env (MEMORY_BACKEND=mem0 with MEMORY_LLM_PROVIDER={provider})")

    model = (os.environ.get("MEMORY_LLM_MODEL") or "").strip()
    if not model and provider == "openai":
        model = (os.environ.get("TUTOR_MODEL") or "").strip()  # the tutor already runs on OpenAI
    if not model and provider == "anthropic":
        raise RuntimeError("set MEMORY_LLM_MODEL in .env (the Claude model mem0 uses to extract memories)")

    llm_config: dict = {"temperature": 0.1, "max_tokens": 1500}
    if model:
        llm_config["model"] = model  # empty = mem0's default model for that provider
    if provider == "openai" and _openai_reasoning_model(model):
        # gpt-5* / o-series reject temperature != 1 and max_tokens. mem0 2.2.1 only strips them for a short list of
        # model names that misses its own default (gpt-5-mini), so say so explicitly.
        llm_config = {k: v for k, v in llm_config.items() if k == "model"}
        llm_config["is_reasoning_model"] = True

    home = memory_home()
    dims = int(os.environ.get("MEMORY_EMBED_DIMS", DEFAULT_EMBED_DIMS))
    return {
        "llm": {"provider": provider, "config": llm_config},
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
