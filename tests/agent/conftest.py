import shutil
from pathlib import Path

import pytest

REPO_DATA = Path(__file__).resolve().parents[2] / "data" / "courses"


@pytest.fixture(scope="module", autouse=True)  # module scope: the env changes end with these tests
def course_data(tmp_path_factory):
    """search a copy of the lesson files so tests never write into data/"""
    dest = tmp_path_factory.mktemp("courses")
    for src in REPO_DATA.glob("*/*/*"):
        if src.name in {"lesson.json", "material.json", "chunks.jsonl"}:
            target = dest / src.relative_to(REPO_DATA)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
    mp = pytest.MonkeyPatch()
    mp.setenv("TUTOR_DATA_DIR", str(dest))
    mp.setenv("TUTOR_CONTENT_VECTORS", "0")
    yield dest
    mp.undo()
