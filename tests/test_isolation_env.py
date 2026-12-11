"""Unit tests for QRAG_HOME and QRAG_MODEL_DIR isolation hooks."""
from __future__ import annotations

import importlib
from pathlib import Path

import qrag.config as qrag_config
import qrag.embedder as qrag_embedder


def _make_fake_model(model_dir: Path) -> Path:
    (model_dir / "onnx").mkdir(parents=True, exist_ok=True)
    (model_dir / "onnx" / "model.onnx").write_bytes(b"fake-onnx")
    (model_dir / "tokenizer.json").write_text("{}", encoding="utf-8")
    return model_dir


def test_qrag_home_dynamic_resolution_and_isolation(tmp_path, monkeypatch):
    custom_home = tmp_path / "isolated-qrag"
    monkeypatch.setenv("QRAG_HOME", str(custom_home))

    assert qrag_config.get_cache_dir() == custom_home
    assert qrag_config.get_global_config() == custom_home / "config.json"
    assert qrag_config.manifest_path("v1") == custom_home / "v1" / "manifest.json"

    qrag_config.save_global({"active_versions": ["v1"], "remotes": {}})
    assert (custom_home / "config.json").is_file()

    loaded = qrag_config.load_global()
    assert loaded["active_versions"] == ["v1"]
    assert qrag_config.active_version_dirs() == [custom_home / "v1"]


def test_qrag_home_import_time_and_monkeypatch_compat(tmp_path, monkeypatch):
    custom_home = tmp_path / "env-home"
    monkeypatch.setenv("QRAG_HOME", str(custom_home))
    reloaded = importlib.reload(qrag_config)
    try:
        assert reloaded.CACHE_DIR == custom_home
        assert reloaded.GLOBAL_CONFIG == custom_home / "config.json"

        patched = tmp_path / "patched-home"
        monkeypatch.setattr(reloaded, "CACHE_DIR", patched)
        monkeypatch.setattr(reloaded, "GLOBAL_CONFIG", patched / "config.json")
        assert reloaded.get_cache_dir() == patched
        assert reloaded.get_global_config() == patched / "config.json"
    finally:
        monkeypatch.delenv("QRAG_HOME", raising=False)
        importlib.reload(qrag_config)


def test_qrag_model_dir_precedence_over_bundled_and_runtime(tmp_path, monkeypatch):
    env_model = _make_fake_model(tmp_path / "env_model")
    bundled_model = _make_fake_model(tmp_path / "bundled_model")
    runtime_home = tmp_path / "qrag_home"
    runtime_model = _make_fake_model(runtime_home / "models" / qrag_embedder.MODEL_NAME)

    monkeypatch.setenv("QRAG_HOME", str(runtime_home))
    monkeypatch.setattr(qrag_embedder, "_BUNDLED_MODEL", bundled_model)

    # Without QRAG_MODEL_DIR, bundled wins over runtime
    monkeypatch.delenv("QRAG_MODEL_DIR", raising=False)
    assert qrag_embedder._locate_model_dir() == bundled_model

    # With QRAG_MODEL_DIR set, it wins over both bundled and runtime
    monkeypatch.setenv("QRAG_MODEL_DIR", str(env_model))
    assert qrag_embedder._locate_model_dir() == env_model

    # Without bundled and without QRAG_MODEL_DIR, runtime under QRAG_HOME is used
    monkeypatch.delenv("QRAG_MODEL_DIR", raising=False)
    monkeypatch.setattr(qrag_embedder, "_BUNDLED_MODEL", tmp_path / "missing_bundled")
    assert qrag_embedder._locate_model_dir() == runtime_model
