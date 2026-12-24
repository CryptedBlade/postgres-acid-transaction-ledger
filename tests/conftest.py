import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from db import reset_db  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_database():
    reset_db()
