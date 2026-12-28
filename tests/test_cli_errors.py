"""Unit tests for clean user errors vs crash banner/logging in qrag.cli.main() (GH#75)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import click
import pytest

import qrag.cli as cli_mod


def _run_main(monkeypatch, tmp_path: Path, args: list[str], capsys):
    """Run cli.main() with isolated log dir and return (exit_code, out, err, log_files)."""
    log_dir = tmp_path / "logs"
    monkeypatch.setattr(cli_mod, "_log_dir", lambda: log_dir)
    monkeypatch.setattr(cli_mod, "_apply_system_certs", lambda: None)
    monkeypatch.setattr(sys, "argv", ["qrag", *args])
    with pytest.raises(SystemExit) as exc_info:
        cli_mod.main()
    captured = capsys.readouterr()
    logs = list(log_dir.glob("*.log")) if log_dir.exists() else []
    return exc_info.value.code, captured.out, captured.err, logs


def _assert_no_crash_banner(err: str, logs: list[Path]) -> None:
    assert "Something went wrong" not in err
    assert "log file has been saved" not in err
    assert "report this issue" not in err
    assert logs == []


def test_explore_stats_missing_version_no_banner(isolated_qrag, tmp_path, monkeypatch, capsys):
    code, out, err, logs = _run_main(monkeypatch, tmp_path, ["explore", "stats", "bogus"], capsys)
    assert code == 1
    assert "bogus" in err
    assert "not found" in err
    _assert_no_crash_banner(err, logs)


def test_hub_list_no_repo_url_no_banner(isolated_qrag, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli_mod, "repo_url", lambda: None)
    code, out, err, logs = _run_main(monkeypatch, tmp_path, ["hub", "list"], capsys)
    assert code == 1
    assert "No repo URL configured" in err
    _assert_no_crash_banner(err, logs)


def test_explore_push_missing_version_no_banner(isolated_qrag, tmp_path, monkeypatch, capsys):
    code, out, err, logs = _run_main(monkeypatch, tmp_path, ["explore", "push", "bogus"], capsys)
    assert code == 1
    assert "bogus" in err
    assert "not found" in err
    _assert_no_crash_banner(err, logs)


def test_explore_push_no_remote_no_banner(isolated_qrag, tmp_path, monkeypatch, capsys):
    import qrag.explore as explore_mod

    monkeypatch.setattr(explore_mod, "CACHE_DIR", isolated_qrag)
    version_dir = isolated_qrag / "myver"
    version_dir.mkdir(parents=True)
    (version_dir / "code.db").touch()
    code, out, err, logs = _run_main(monkeypatch, tmp_path, ["explore", "push", "myver"], capsys)
    assert code == 1
    assert "no remote" in err.lower()
    _assert_no_crash_banner(err, logs)


def test_explore_push_all_remotes_empty_no_banner(isolated_qrag, tmp_path, monkeypatch, capsys):
    import qrag.explore as explore_mod

    monkeypatch.setattr(explore_mod, "CACHE_DIR", isolated_qrag)
    version_dir = isolated_qrag / "myver"
    version_dir.mkdir(parents=True)
    (version_dir / "code.db").touch()
    code, out, err, logs = _run_main(
        monkeypatch, tmp_path, ["explore", "push", "myver", "--all-remotes"], capsys
    )
    assert code == 1
    assert "no remotes configured" in err.lower()
    _assert_no_crash_banner(err, logs)


def test_info_no_active_versions_no_banner(isolated_qrag, tmp_path, monkeypatch, capsys):
    cli_mod.save_global({"active_versions": []})
    code, out, err, logs = _run_main(monkeypatch, tmp_path, ["info"], capsys)
    assert code == 1
    assert "No active versions" in err
    _assert_no_crash_banner(err, logs)


def test_ai_active_missing_version_no_banner(isolated_qrag, tmp_path, monkeypatch, capsys):
    code, out, err, logs = _run_main(monkeypatch, tmp_path, ["ai", "active", "nope"], capsys)
    assert code == 1
    assert "nope" in err
    assert "not found" in err
    _assert_no_crash_banner(err, logs)


def test_explore_remove_remote_missing_no_banner(isolated_qrag, tmp_path, monkeypatch, capsys):
    code, out, err, logs = _run_main(
        monkeypatch, tmp_path, ["explore", "remove-remote", "missing"], capsys
    )
    assert code == 1
    assert "missing" in err
    _assert_no_crash_banner(err, logs)


def test_click_exception_no_banner(tmp_path, monkeypatch, capsys):
    def fake_cli(standalone_mode=False):
        raise click.ClickException("clean click error")

    monkeypatch.setattr(cli_mod, "cli", fake_cli)
    code, out, err, logs = _run_main(monkeypatch, tmp_path, ["anything"], capsys)
    assert code == 1
    assert "Error: clean click error" in err
    _assert_no_crash_banner(err, logs)


def test_usage_error_no_banner(tmp_path, monkeypatch, capsys):
    code, out, err, logs = _run_main(monkeypatch, tmp_path, ["no-such-command"], capsys)
    assert code == 2
    assert "No such command" in err
    _assert_no_crash_banner(err, logs)


def test_clean_exit_no_banner(tmp_path, monkeypatch, capsys):
    def fake_cli(standalone_mode=False):
        click.echo(json.dumps({"error": "Symbol 'foo' not found"}))
        raise cli_mod._CleanExit(1)

    monkeypatch.setattr(cli_mod, "cli", fake_cli)
    code, out, err, logs = _run_main(monkeypatch, tmp_path, ["search", "symbol", "foo", "--json"], capsys)
    assert code == 1
    assert json.loads(out) == {"error": "Symbol 'foo' not found"}
    _assert_no_crash_banner(err, logs)


def test_unexpected_exception_writes_log_and_banner(tmp_path, monkeypatch, capsys):
    def fake_cli(standalone_mode=False):
        raise RuntimeError("boom unexpected")

    monkeypatch.setattr(cli_mod, "cli", fake_cli)
    code, out, err, logs = _run_main(monkeypatch, tmp_path, ["anything"], capsys)
    assert code == 1
    assert "Error: boom unexpected" in err
    assert "Something went wrong" in err
    assert "log file has been saved" in err
    assert "report this issue" in err
    assert len(logs) == 1
    assert "boom unexpected" in logs[0].read_text(encoding="utf-8")


def test_sys_exit_nonzero_writes_log_and_banner(tmp_path, monkeypatch, capsys):
    def fake_cli(standalone_mode=False):
        sys.exit(1)

    monkeypatch.setattr(cli_mod, "cli", fake_cli)
    code, out, err, logs = _run_main(monkeypatch, tmp_path, ["build"], capsys)
    assert code == 1
    assert "Something went wrong" in err
    assert "log file has been saved" in err
    assert len(logs) == 1
