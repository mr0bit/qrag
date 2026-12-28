"""Unit tests for graceful Ctrl+C / KeyboardInterrupt shutdown (GH#40)."""
import queue
import signal
import threading
from concurrent.futures import Future
from types import SimpleNamespace

import click
import pytest

import qrag.cli as commands


@pytest.mark.parametrize("exc", [KeyboardInterrupt(), click.exceptions.Abort()])
def test_main_interrupt_skips_error_log_and_banner(monkeypatch, capsys, exc):
    write_log_calls = []

    def raise_interrupt(standalone_mode=False):
        raise exc

    monkeypatch.setattr(commands, "_apply_system_certs", lambda: None)
    monkeypatch.setattr(commands, "cli", raise_interrupt)
    monkeypatch.setattr(commands, "_write_error_log", lambda *a, **kw: write_log_calls.append(a) or True)

    with pytest.raises(SystemExit) as exc_info:
        commands.main()

    assert exc_info.value.code == 130
    captured = capsys.readouterr()
    assert "Interrupted." in captured.err
    assert "Something went wrong" not in captured.err
    assert write_log_calls == []


def test_worker_init_ignores_sigint(monkeypatch):
    calls = []
    monkeypatch.setattr(signal, "signal", lambda sig, handler: calls.append((sig, handler)))

    commands._worker_init()

    assert calls == [(signal.SIGINT, signal.SIG_IGN)]


@pytest.mark.parametrize("kind", ["code", "doc"])
@pytest.mark.parametrize("stage", ["submit", "result"])
def test_producer_handles_keyboard_interrupt_cleanly(monkeypatch, kind, stage):
    events = {}

    class InterruptPool:
        def __init__(self, **kwargs):
            events["init_kwargs"] = kwargs
            events["entered"] = False
            events["exited"] = False
            events["shutdown_calls"] = []

        def __enter__(self):
            events["entered"] = True
            return self

        def submit(self, fn, path):
            if stage == "submit":
                raise KeyboardInterrupt()
            future = Future()
            future.set_exception(KeyboardInterrupt())
            return future

        def shutdown(self, wait=True, cancel_futures=False):
            events["shutdown_calls"].append((wait, cancel_futures))

        def __exit__(self, *args):
            events["exited"] = True
            return False

    monkeypatch.setattr(commands, "ProcessPoolExecutor", InterruptPool)

    producer = commands._run_code_producer if kind == "code" else commands._run_doc_producer
    files = {("/root", "a.py" if kind == "code" else "a.pdf"): "/root/a"}
    q: queue.Queue = queue.Queue()
    errors: list = []

    commands._run_producer_safely(producer, kind, files, 1, q, errors)

    assert events["init_kwargs"]["initializer"] is commands._worker_init
    assert events["entered"] is True
    assert events["shutdown_calls"] == [(False, True)]
    assert events["exited"] is False
    assert errors == []
    assert q.get_nowait() is None
    assert q.empty()


def test_suppress_thread_keyboard_interrupt_hook():
    seen = []
    original_hook = threading.excepthook

    def fake_prev(args):
        seen.append(args.exc_type)

    threading.excepthook = fake_prev
    try:
        with commands._suppress_thread_keyboard_interrupt():
            threading.excepthook(SimpleNamespace(exc_type=KeyboardInterrupt, exc_value=KeyboardInterrupt()))
            threading.excepthook(SimpleNamespace(exc_type=RuntimeError, exc_value=RuntimeError("boom")))
            assert seen == [RuntimeError]
        assert threading.excepthook is fake_prev
    finally:
        threading.excepthook = original_hook


def test_suppress_thread_keyboard_interrupt_restores_hook_on_exception():
    original_hook = threading.excepthook

    with pytest.raises(RuntimeError, match="boom"):
        with commands._suppress_thread_keyboard_interrupt():
            assert threading.excepthook is not original_hook
            raise RuntimeError("boom")

    assert threading.excepthook is original_hook
