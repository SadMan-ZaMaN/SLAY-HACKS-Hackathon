import pytest

from app.main import app, get_store
from app.storage import Store


@pytest.fixture(autouse=True)
def store(tmp_path):
    """Every test gets its own empty database, so tests never touch backend/linesathi.db."""
    temporary = Store(tmp_path / "test.db")
    app.dependency_overrides[get_store] = lambda: temporary
    yield temporary
    app.dependency_overrides.pop(get_store, None)
