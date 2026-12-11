import os
import pytest


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "integration: marks tests that require real sentence-transformers embeddings (slow)",
    )
    config.addinivalue_line(
        "markers",
        "e2e: marks live agent E2E tests (skipped unless QRAG_RUN_E2E=1)",
    )


def pytest_collection_modifyitems(config, items):
    if os.environ.get("QRAG_RUN_E2E") == "1":
        return
    skip_e2e = pytest.mark.skip(reason="Live E2E tests require QRAG_RUN_E2E=1")
    for item in items:
        if item.get_closest_marker("e2e") is not None:
            item.add_marker(skip_e2e)


@pytest.fixture
def isolated_qrag(tmp_path, monkeypatch):
    """Redirect qrag cache/config to tmp_path for full test isolation."""
    cache = tmp_path / ".qrag"
    cache.mkdir(parents=True, exist_ok=True)
    import qrag.config
    import qrag.cli
    monkeypatch.setattr(qrag.config, "CACHE_DIR", cache)
    monkeypatch.setattr(qrag.config, "GLOBAL_CONFIG", cache / "config.json")
    monkeypatch.setattr(qrag.cli, "CACHE_DIR", cache)
    return cache
