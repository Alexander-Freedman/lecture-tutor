import os
import shutil
from pathlib import Path

import pytest

REPO_DATA = Path(__file__).resolve().parents[2] / "data" / "courses"


@pytest.fixture(scope="session", autouse=True)
def built_data(tmp_path_factory):
    """Run against a copy of the built lesson files so tests never write into data/."""
    dest = tmp_path_factory.mktemp("courses")
    for src in REPO_DATA.glob("*/*/*"):
        if src.name in {"lesson.json", "material.json", "chunks.jsonl"}:
            target = dest / src.relative_to(REPO_DATA)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
    old = os.environ.get("TUTOR_DATA_DIR")
    os.environ["TUTOR_DATA_DIR"] = str(dest)
    yield dest
    if old is None:
        os.environ.pop("TUTOR_DATA_DIR", None)
    else:
        os.environ["TUTOR_DATA_DIR"] = old
