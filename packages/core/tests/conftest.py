from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def repo_content_dir() -> Path:
    return REPO_ROOT / "content"
