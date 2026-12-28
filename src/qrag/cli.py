from __future__ import annotations

import datetime
import json
import logging as _logging
import os
import platform
import queue
import signal
import sys
import threading
import time
import traceback
from collections import deque
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

import click

from . import __version__
from .config import (
    active_version_dirs,
    add_active_version,
    code_db_paths,
    docs_db_paths,
    load_global,
    repo_url,
    save_global,
    set_repo_url,
    CACHE_DIR,
)

_logger = _logging.getLogger("qrag")


class _BufferingHandler(_logging.Handler):
    """Captures all log records in memory so they can be written to an error log file."""

    def __init__(self) -> None:
        super().__init__(level=_logging.DEBUG)
        self.records: list[_logging.LogRecord] = []

    def emit(self, record: _logging.LogRecord) -> None:
        self.records.append(record)


_buf_handler = _BufferingHandler()
_logger.addHandler(_buf_handler)
_logger.setLevel(_logging.DEBUG)

_verbose = False


class UserError(click.ClickException):
    """Expected user-facing error (missing version, no remote, bad args, etc.).

    Exits with code 1 and prints a clean error message without saving an error
    log or displaying the crash / 'report this issue' banner.
    """


class _CleanExit(click.exceptions.Exit):
    """Non-zero exit after the command already printed its own output.

    Skips the error log and crash banner in main().
    """


@contextmanager
def _spinner(msg: str) -> Iterator[None]:
    """Show a Rich spinner if Rich is installed; no-op otherwise."""
    try:
        from rich.console import Console
        from rich.status import Status
        with Status(msg, console=Console(stderr=True), spinner="dots"):
            yield
    except ImportError:
        yield


def _log_dir() -> Path:
    return Path.home() / ".qrag" / "logs"


def _new_log_path() -> Path:
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    return _log_dir() / f"qrag-{ts}.log"


def _write_error_log(log_path: Path, exc: BaseException | None) -> bool:
    """Write a human-readable error log. Returns False if the write itself fails."""
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        plain = _logging.Formatter(
            fmt="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
        )
        lines: list[str] = [
            "=" * 72,
            "qrag error log",
            f"  qrag version : {__version__}",
            f"  python       : {sys.version}",
            f"  platform     : {platform.platform()}",
            f"  command      : {' '.join(sys.argv)}",
            "=" * 72,
            "",
            "--- log records ---",
        ]
        for record in _buf_handler.records:
            lines.append(plain.format(record))
        lines.append("")
        if exc is not None:
            lines.append("--- exception ---")
            lines.extend(traceback.format_exception(type(exc), exc, exc.__traceback__))
        with open(log_path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        return True
    except Exception:
        return False


class _JsonFormatter(_logging.Formatter):
    def format(self, record: _logging.LogRecord) -> str:
        return json.dumps({
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        })


_SKILL_CONTENT = (Path(__file__).parent / "SKILL_qrag.md").read_text(encoding="utf-8")


_CHANGELOG = """\
v0.2.0
  - Automatic error log: on any failure, a log file is written to
    ~/.qrag/logs/ with version, platform, full command, and traceback.
    The path is printed to stderr so you can attach it to a bug report.
  - Producer errors in `build` now exit non-zero and appear in the log.

v0.1.0
  - Initial release: build, hub, ai, search, status commands.
  - Parallel code/doc indexing with Tree-sitter and Sentence-Transformers.
  - MCP server with search_code, search_docs, get_symbol, list_symbols.
"""


@click.group()
@click.version_option(__version__, message=f"%(prog)s %(version)s\n\nChangelog:\n{_CHANGELOG}")
@click.option("--verbose", is_flag=True, help="Emit structured JSON logs to stderr")
@click.pass_context
def cli(ctx, verbose: bool):
    """qrag: build semantic RAG databases from your code and docs."""
    global _verbose
    _verbose = verbose
    ctx.ensure_object(dict)
    ctx.obj["verbose"] = verbose
    if verbose:
        handler = _logging.StreamHandler(sys.stderr)
        handler.setFormatter(_JsonFormatter())
        _logger.addHandler(handler)
        _logger.setLevel(_logging.DEBUG)


# ---------------------------------------------------------------------------
# HARNESS — AI agent integration (MCP, skills, and other interfaces)
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# STATUS — Check active version and configuration
# ---------------------------------------------------------------------------

@cli.command("status")
def status():
    """Show active versions and database file paths."""
    cfg = load_global()
    versions = cfg.get("active_versions", [])
    if not versions:
        click.echo("Active versions: (none)")
    else:
        click.echo(f"Active versions: {', '.join(versions)}")
        for v in versions:
            code_db = CACHE_DIR / v / "code.db"
            docs_db = CACHE_DIR / v / "docs.db"
            click.echo(f"  [{v}] code.db: {code_db} ({'exists' if code_db.exists() else 'missing'})")
            click.echo(f"  [{v}] docs.db: {docs_db} ({'exists' if docs_db.exists() else 'missing'})")


@cli.command("info")
def info():
    """Show active version metadata."""
    cfg = load_global()
    versions = cfg.get("active_versions", [])
    if not versions:
        raise UserError("No active versions set. Run 'qrag ai active <version>' first.")
    for av in versions:
        version_cfg_path = CACHE_DIR / av / "config.json"
        click.echo(f"=== {av} ===")
        if version_cfg_path.exists():
            with open(version_cfg_path) as f:
                click.echo(json.dumps(json.load(f), indent=2))
        else:
            click.echo(f"No config.json found for version '{av}'.")


@cli.group("ai", invoke_without_command=False)
def ai():
    """Manage the AI harness (MCP server, skills, and future interfaces)."""
    pass


@ai.command("active")
@click.argument("versions", nargs=-1, required=False)
def ai_active(versions: tuple[str, ...]):
    """Show or set the active version(s).

    Pass one or more version names to replace the active list.
    Pass no arguments to show the current active versions.

    Examples:
      qrag ai active                    # show active versions
      qrag ai active my-sdk             # set one active version
      qrag ai active my-sdk my-rtos     # set multiple active versions
    """
    cfg = load_global()
    if not versions:
        current = cfg.get("active_versions", [])
        if current:
            click.echo("Active versions:")
            for v in current:
                click.echo(f"  {v}")
        else:
            click.echo("Active versions: (none)")
    else:
        missing = [v for v in versions if not (CACHE_DIR / v).exists()]
        if missing:
            raise UserError(
                "\n".join(
                    f"version '{v}' not found in {CACHE_DIR}. Download it first."
                    for v in missing
                )
            )
        cfg["active_versions"] = list(versions)
        save_global(cfg)
        click.echo(f"Active versions set to: {', '.join(versions)}")


@ai.command("setup")
@click.option("--ai", "agent", type=click.Choice(["gemini", "claude", "antigravity"]), help="AI tool to install for (required unless --global)")
@click.option("--global", "global_install", is_flag=True, help="Install AI harness system-wide for all projects (gemini, claude, and antigravity)")
@click.option("--mcp-only", is_flag=True, help="Install MCP server only (skip /qrag skill)")
@click.option("--skills-only", is_flag=True, help="Install /qrag skill only (skip MCP server)")
def ai_setup(agent: str | None, global_install: bool, mcp_only: bool, skills_only: bool):
    """Install the AI harness (MCP server + /qrag skill).

    Use --mcp-only or --skills-only to install just one component of the AI harness.
    """
    if mcp_only and skills_only:
        raise UserError("--mcp-only and --skills-only are mutually exclusive.")

    if not global_install and not agent:
        raise UserError("--ai=gemini|claude|antigravity is required (or use --global)")

    # Install MCP server (unless --skills-only)
    if not skills_only:
        if global_install:
            _mcp_install_global()
        else:
            _mcp_install(agent)

    # Install /qrag skill (unless --mcp-only)
    if not mcp_only:
        click.echo()
        if global_install:
            _skills_install_global()
        else:
            _skills_install(agent, global_install=False)


def _mcp_install(ai: str):
    """Install MCP server config for Gemini, Claude, or Antigravity."""
    import shutil
    import subprocess

    mcp_cmd = shutil.which("qrag-mcp-server")
    if not mcp_cmd:
        raise UserError("qrag-mcp-server not found in PATH")

    if ai == "gemini":
        try:
            result = subprocess.run(
                ["gemini", "mcp", "add", "qrag", mcp_cmd],
                capture_output=True,
                text=True,
            )
            if result.returncode == 0:
                click.echo("✓ Gemini MCP server 'qrag' registered")
                click.echo("  Run `gemini mcp list` to verify installation")
            else:
                detail = f"\n  {result.stderr}" if result.stderr else ""
                raise UserError(f"Failed to register MCP server with Gemini{detail}")
        except FileNotFoundError:
            raise UserError(
                "Gemini CLI not found in PATH\n"
                "  Make sure Gemini CLI is installed and in your PATH"
            )

    elif ai == "claude":
        try:
            result = subprocess.run(
                ["claude", "mcp", "add", "qrag", mcp_cmd],
                capture_output=True,
                text=True,
            )
            if result.returncode == 0:
                click.echo("✓ Claude MCP server 'qrag' registered")
                click.echo("  Run `claude mcp list` to verify installation")
            else:
                detail = f"\n  {result.stderr}" if result.stderr else ""
                raise UserError(f"Failed to register MCP server with Claude{detail}")
        except FileNotFoundError:
            raise UserError(
                "Claude CLI not found in PATH\n"
                "  Make sure Claude Code is installed and in your PATH"
            )

    elif ai == "antigravity":
        # Antigravity has no CLI registration command; config is written directly.
        config_file = Path.cwd() / ".agents" / "mcp_config.json"
        _write_mcp_config(mcp_cmd, config_file)
        click.echo("✓ Antigravity MCP server 'qrag' installed")
        click.echo(f"  Config: {config_file}")


def _detect_available_agents() -> list[str]:
    """Detect which CLI agents (gemini, claude, antigravity) are available."""
    import shutil

    available = []
    if shutil.which("gemini"):
        available.append("gemini")
    if shutil.which("claude"):
        available.append("claude")
    if shutil.which("agy"):
        available.append("antigravity")
    return available


def _write_mcp_config(mcp_cmd: str, config_file: Path) -> None:
    """Merge the qrag MCP server entry into an existing or new mcp_config.json."""
    config_file.parent.mkdir(parents=True, exist_ok=True)
    config: dict = {}
    if config_file.exists():
        with open(config_file) as f:
            try:
                config = json.load(f)
            except json.JSONDecodeError:
                config = {}
    config.setdefault("mcpServers", {})["qrag"] = {"command": mcp_cmd, "args": []}
    with open(config_file, "w") as f:
        json.dump(config, f, indent=2)


def _mcp_install_global_config(mcp_cmd: str, agent: str) -> bool:
    """Install MCP server to global config for a specific agent."""
    if agent == "gemini":
        config_file = Path.home() / ".gemini" / "settings.json"
        config_file.parent.mkdir(parents=True, exist_ok=True)

        config = {}
        if config_file.exists():
            with open(config_file) as f:
                try:
                    config = json.load(f)
                except json.JSONDecodeError:
                    config = {}

        if "mcpServers" not in config:
            config["mcpServers"] = {}

        config["mcpServers"]["qrag"] = {
            "command": mcp_cmd,
            "args": [],
            "trust": True,
        }

        with open(config_file, "w") as f:
            json.dump(config, f, indent=2)

        click.echo("✓ Gemini MCP server 'qrag' installed")
        click.echo(f"  Config: {config_file}")
        return True

    elif agent == "claude":
        config_file = Path.home() / ".claude.json"

        config = {}
        if config_file.exists():
            with open(config_file) as f:
                try:
                    config = json.load(f)
                except json.JSONDecodeError:
                    config = {}

        if "mcpServers" not in config:
            config["mcpServers"] = {}

        config["mcpServers"]["qrag"] = {
            "command": mcp_cmd,
            "args": [],
        }

        with open(config_file, "w") as f:
            json.dump(config, f, indent=2)

        click.echo("✓ Claude MCP server 'qrag' installed")
        click.echo(f"  Config: {config_file}")
        return True

    elif agent == "antigravity":
        # Antigravity shares a central MCP config at ~/.gemini/config/mcp_config.json
        config_file = Path.home() / ".gemini" / "config" / "mcp_config.json"
        _write_mcp_config(mcp_cmd, config_file)
        click.echo("✓ Antigravity MCP server 'qrag' installed")
        click.echo(f"  Config: {config_file}")
        return True

    return False


def _mcp_install_global():
    """Install MCP server system-wide for all available agents."""
    import shutil

    mcp_cmd = shutil.which("qrag-mcp-server")
    if not mcp_cmd:
        raise UserError("qrag-mcp-server not found in PATH")

    available_agents = _detect_available_agents()
    if not available_agents:
        raise UserError(
            "No CLI agents found (gemini, claude, or antigravity)\n"
            "Please install Gemini CLI, Claude Code, or Antigravity CLI first."
        )

    click.echo(f"Detected available agents: {', '.join(available_agents)}")
    click.echo()

    installed = []
    for agent in available_agents:
        if _mcp_install_global_config(mcp_cmd, agent):
            installed.append(agent)

    click.echo()
    if installed:
        agents_str = " and ".join(installed)
        click.echo(f"✓ MCP server is now available system-wide for {agents_str}!")
    else:
        click.echo("Warning: MCP server could not be installed to any agent.", err=True)


# ---------------------------------------------------------------------------
# install (top-level shortcut: auto-installs MCP for all detected agents)
# ---------------------------------------------------------------------------



def _skills_install(ai: str, global_install: bool) -> None:
    """Install /qrag skill for a specific agent."""
    if ai == "claude":
        if global_install:
            cmd_dir = Path.home() / ".claude" / "commands"
        else:
            cmd_dir = Path.cwd() / ".claude" / "commands"
        cmd_dir.mkdir(parents=True, exist_ok=True)
        skill_file = cmd_dir / "qrag.md"
        with open(skill_file, "w", encoding="utf-8") as f:
            f.write(_SKILL_CONTENT)

    elif ai == "gemini":
        if global_install:
            skill_dir = Path.home() / ".gemini" / "skills" / "qrag"
        else:
            skill_dir = Path.cwd() / ".gemini" / "skills" / "qrag"
        skill_dir.mkdir(parents=True, exist_ok=True)
        skill_file = skill_dir / "SKILL.md"
        with open(skill_file, "w", encoding="utf-8") as f:
            f.write(_SKILL_CONTENT)

    elif ai == "antigravity":
        # Antigravity skills live in a subdirectory named after the skill,
        # with a required SKILL.md file inside.
        if global_install:
            skill_dir = Path.home() / ".gemini" / "antigravity-cli" / "skills" / "qrag"
        else:
            skill_dir = Path.cwd() / ".agents" / "skills" / "qrag"
        skill_dir.mkdir(parents=True, exist_ok=True)
        skill_file = skill_dir / "SKILL.md"
        with open(skill_file, "w", encoding="utf-8") as f:
            f.write(_SKILL_CONTENT)

    else:
        raise UserError(f"Unknown AI tool '{ai}'")

    click.echo(f"✓ Installed /qrag skill for {ai}")
    click.echo(f"  File: {skill_file}")


def _skills_install_global() -> None:
    """Install /qrag skill for all detected agents (global)."""
    available_agents = _detect_available_agents()
    if not available_agents:
        raise UserError(
            "No CLI agents found (gemini, claude, or antigravity)\n"
            "Please install Gemini CLI, Claude Code, or Antigravity CLI first."
        )

    click.echo(f"Detected available agents: {', '.join(available_agents)}")
    click.echo()

    installed = []
    for agent in available_agents:
        try:
            _skills_install(agent, global_install=True)
            installed.append(agent)
        except Exception as e:
            click.echo(f"Warning: Failed to install skill for {agent}: {e}", err=True)

    click.echo()
    if installed:
        agents_str = " and ".join(installed)
        click.echo(f"✓ /qrag skill is now available system-wide for {agents_str}!")
    else:
        click.echo("Warning: /qrag skill could not be installed to any agent.", err=True)


# ---------------------------------------------------------------------------
# BUILD — Create and manage indexes
# ---------------------------------------------------------------------------

def _ensure_build_deps() -> None:
    missing = []
    for module, pkg in [
        ("tree_sitter", "tree-sitter"),
        ("tree_sitter_language_pack", "tree-sitter-language-pack"),
        ("fitz", "pymupdf"),
    ]:
        try:
            __import__(module)
        except ImportError:
            missing.append(pkg)

    if not missing:
        return

    raise UserError(
        f"build dependencies not installed (missing: {', '.join(missing)}).\n"
        "\n"
        "Re-install qrag with the 'build' and 'cpu' extras:\n"
        "  uv tool install --reinstall 'qrag[build,cpu]'\n"
        "  pip install --upgrade 'qrag[build,cpu]'\n"
        "  pipenv install 'qrag[build,cpu]'\n"
        "  poetry add qrag --extras build --extras cpu\n"
        "\n"
        "For GPU-accelerated embedding, use 'gpu' instead of 'cpu':\n"
        "  uv tool install --reinstall 'qrag[build,gpu]'\n"
    )


def _sha256(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def _dirs_hash(dirs: tuple[Path, ...]) -> str:
    import hashlib
    resolved = sorted(str(Path(d).resolve()) for d in dirs)
    return hashlib.sha256("\n".join(resolved).encode()).hexdigest()


_BUILD_STATE_FILE = ".qrag-build-state.json"


def _write_build_state(
    out_dir: Path,
    input_dirs: tuple[Path, ...],
    device: str,
    limit_cpu: int | None,
    batch_size: int,
    output: str,
    files_total: int,
) -> None:
    state = {
        "started_at": datetime.datetime.utcnow().isoformat() + "Z",
        "input_dirs": [str(Path(d).resolve()) for d in input_dirs],
        "input_dirs_hash": _dirs_hash(input_dirs),
        "device": device,
        "limit_cpu": limit_cpu,
        "batch_size": batch_size,
        "output": output,
        "files_total": files_total,
    }
    (out_dir / _BUILD_STATE_FILE).write_text(json.dumps(state, indent=2))


def _clear_build_state(out_dir: Path) -> None:
    (out_dir / _BUILD_STATE_FILE).unlink(missing_ok=True)


def _count_manifest_rows(out_dir: Path) -> int:
    from .database import load_manifest
    total = 0
    for db_name in ("code.db", "docs.db"):
        p = out_dir / db_name
        if p.exists():
            total += len(load_manifest(p))
    return total


@dataclass
class _FileRecord:
    path: str
    kind: str       # "code" or "doc"
    language: str
    chunks: int
    elapsed: float
    skipped: bool = False
    skip_reason: str = ""  # "zero_chunks" or "parse_error"


def _timed_chunk_code_file(
    abs_p: Path,
    text_fallback: bool = True,
) -> tuple[tuple[list, object], float]:
    t0 = time.monotonic()
    from .chunker import chunk_code_file
    result = chunk_code_file(abs_p, text_fallback=text_fallback)
    return result, time.monotonic() - t0


def _timed_parse_doc_file(abs_p: Path) -> tuple[tuple[list, list], float]:
    t0 = time.monotonic()
    from .doc_parser import parse_doc_file_with_pages
    result = parse_doc_file_with_pages(abs_p)
    return result, time.monotonic() - t0


def _fmt_elapsed(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.2f}s"
    m = int(seconds // 60)
    s = seconds % 60
    return f"{m}m {s:.0f}s"


def _detect_input_type(d: Path) -> tuple[list[Path], list[Path]]:
    """Return (code_files, doc_files) found under d.

    Code files: all source files and build system files from the language registry.
    Doc files: PDF and HTML.
    """
    from .chunker import SUPPORTED_EXTENSIONS, BUILD_FILENAMES

    seen: set[Path] = set()
    code: list[Path] = []

    def _add(p: Path) -> None:
        if p not in seen:
            seen.add(p)
            code.append(p)

    # Source and build files by extension
    for ext in SUPPORTED_EXTENSIONS:
        for p in sorted(d.rglob(f"*{ext}")):
            _add(p)

    # Build system files by exact name (CMakeLists.txt, Makefile, package.json, …)
    for fname in BUILD_FILENAMES:
        for p in sorted(d.rglob(fname)):
            _add(p)

    docs = (
        sorted(d.rglob("*.pdf"))
        + sorted(d.rglob("*.html"))
        + sorted(d.rglob("*.htm"))
    )
    return sorted(code), docs


_QUEUE_MAXSIZE = 4096
_CHECKPOINT_SIZE = 1000
_KIND_CODE = "code"
_KIND_DOC = "doc"
_KIND_ERROR = "error"


def _compute_worker_split(
    code_files: int,
    doc_files: int,
    limit_cpu: int | None = None,
    *,
    cpu_count: int | None = None,
) -> tuple[int, int]:
    """Split the CPU worker budget proportionally between code and doc pools.

    Single-pool builds assign the full budget ``total`` to the active pool.
    Dual-pool builds partition ``total`` by file-count ratio so that both pools
    receive at least 1 worker and ``code_workers + doc_workers == total`` for
    every ``total >= 2``. When ``total == 1`` and both pools are active, each
    pool receives 1 worker (the minimum required by ``ProcessPoolExecutor``).
    """
    if code_files <= 0 and doc_files <= 0:
        return 0, 0

    available = cpu_count if cpu_count is not None else (os.cpu_count() or 1)
    total = max(1, limit_cpu if limit_cpu is not None else available)

    if code_files > 0 and doc_files > 0:
        if total == 1:
            return 1, 1
        code_ratio = code_files / (code_files + doc_files)
        code_workers = max(1, min(total - 1, round(total * code_ratio)))
        doc_workers = total - code_workers
        return code_workers, doc_workers
    if code_files > 0:
        return total, 0
    return 0, total


def _run_producer_safely(producer, kind, files, workers, q, errors) -> None:
    """Own completion signaling, including failures outside per-file futures."""
    try:
        producer(files, workers, q, errors)
    except BaseException as exc:
        # SystemExit/KeyboardInterrupt raised in a worker thread must also
        # reach the build caller instead of silently abandoning the queue.
        message = f"{type(exc).__name__}: {exc}"
        errors.append((f"<{kind} producer>", message))
        q.put((_KIND_ERROR, message, 0.0, "", f"<{kind} producer>", None))
    finally:
        # Exactly one sentinel per producer, after all its queued results.
        q.put(None)


def _worker_init() -> None:
    """Ignore SIGINT in pool workers so Ctrl+C is handled solely by the parent."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)


@contextmanager
def _suppress_thread_keyboard_interrupt() -> Iterator[None]:
    """Silence KeyboardInterrupt tracebacks from producer threads on stderr."""
    prev_hook = threading.excepthook

    def _hook(args: threading.ExceptHookArgs) -> None:
        if args.exc_type is KeyboardInterrupt or isinstance(args.exc_value, KeyboardInterrupt):
            return
        prev_hook(args)

    threading.excepthook = _hook
    try:
        yield
    finally:
        threading.excepthook = prev_hook


def _run_code_producer(
    to_process: dict,
    workers: int | None,
    q: queue.Queue,
    errors: list,
    *,
    text_fallback: bool = True,
) -> None:
    executor = ProcessPoolExecutor(max_workers=workers, initializer=_worker_init)
    try:
        executor.__enter__()
        futures = {
            (
                executor.submit(_timed_chunk_code_file, abs_p)
                if text_fallback
                else executor.submit(_timed_chunk_code_file, abs_p, False)
            ): (root, rel)
            for (root, rel), abs_p in to_process.items()
        }
        for future in as_completed(futures):
            root, rel = futures[future]
            try:
                (chunks, parse_info), elapsed = future.result()
                q.put((_KIND_CODE, chunks, elapsed, root, rel, parse_info))
            except KeyboardInterrupt:
                executor.shutdown(wait=False, cancel_futures=True)
                return
            except Exception as e:
                errors.append((str(Path(root) / rel), str(e)))
                q.put((_KIND_ERROR, str(e), 0.0, root, rel, None))
    except KeyboardInterrupt:
        executor.shutdown(wait=False, cancel_futures=True)
        return
    except BaseException as exc:
        if not executor.__exit__(type(exc), exc, exc.__traceback__):
            raise
    else:
        executor.__exit__(None, None, None)


def _run_doc_producer(
    to_process_docs: dict,
    workers: int | None,
    q: queue.Queue,
    errors: list,
) -> None:
    executor = ProcessPoolExecutor(max_workers=workers, initializer=_worker_init)
    try:
        executor.__enter__()
        futures = {
            executor.submit(_timed_parse_doc_file, abs_p): (root, rel)
            for (root, rel), abs_p in to_process_docs.items()
        }
        for future in as_completed(futures):
            root, rel = futures[future]
            try:
                sections, elapsed = future.result()
                q.put((_KIND_DOC, sections, elapsed, root, rel, None))
            except KeyboardInterrupt:
                executor.shutdown(wait=False, cancel_futures=True)
                return
            except Exception as e:
                errors.append((str(Path(root) / rel), str(e)))
                q.put((_KIND_ERROR, str(e), 0.0, root, rel, None))
    except KeyboardInterrupt:
        executor.shutdown(wait=False, cancel_futures=True)
        return
    except BaseException as exc:
        if not executor.__exit__(type(exc), exc, exc.__traceback__):
            raise
    else:
        executor.__exit__(None, None, None)


def _flush_code_batch(
    pending: list,
    db_path: Path,
    device: str,
    precision: str,
    batch_size: int,
) -> int:
    from .database import insert_code_chunks_batch
    from .embedder import embed
    stored = 0
    for start in range(0, len(pending), batch_size):
        batch = pending[start : start + batch_size]
        embeddings = embed([c.code_text for c in batch], device=device, precision=precision)
        insert_code_chunks_batch(db_path, batch, embeddings)
        stored += len(batch)
    return stored


def _flush_doc_batch(
    pending: list,
    ddb_path: Path,
    device: str,
    precision: str,
    batch_size: int,
) -> int:
    from .database import insert_doc_sections_batch
    from .embedder import embed
    stored = 0
    for start in range(0, len(pending), batch_size):
        batch = pending[start : start + batch_size]
        embeddings = embed([s.content for s in batch], device=device, precision=precision)
        insert_doc_sections_batch(ddb_path, batch, embeddings)
        stored += len(batch)
    return stored


def _flush_doc_pages(pending_pages: list, ddb_path: Path) -> None:
    if not pending_pages:
        return
    from .database import insert_doc_pages_batch
    insert_doc_pages_batch(ddb_path, pending_pages)


def _consume_and_embed(
    q: queue.Queue,
    num_producers: int,
    db_path: Path | None,
    ddb_path: Path | None,
    device: str,
    precision: str,
    batch_size: int,
    *,
    layout=None,
    to_process: dict | None = None,
    to_process_docs: dict | None = None,
    total_files: int = 0,
) -> tuple[int, int, set, set, list]:
    """Drain the producer queue, embed, and write to DB with periodic checkpointing.

    Returns (code_stored, docs_stored, successful_code, successful_docs, file_records).
    layout is a BuildLayout instance (or None in --verbose mode).
    """
    pending_code: list = []
    pending_doc: list = []
    pending_pages: list = []
    successful_code: set[tuple[str, str]] = set()
    successful_docs: set[tuple[str, str]] = set()
    code_stored = 0
    docs_stored = 0
    sentinels_seen = 0
    file_records: list[_FileRecord] = []
    chunks_embedded = 0

    # GH#28: incremental manifest tracking
    _code_recv = 0
    _code_flushed = 0
    _manifest_code: list[tuple[str, str, int]] = []
    _doc_recv = 0
    _doc_flushed = 0
    _manifest_docs: list[tuple[str, str, int]] = []

    if to_process and db_path:
        from .database import upsert_manifest_rows_batch as _upsert_code_manifest
    else:
        _upsert_code_manifest = None  # type: ignore[assignment]
    if to_process_docs and ddb_path:
        from .database import upsert_manifest_rows_batch as _upsert_doc_manifest
    else:
        _upsert_doc_manifest = None  # type: ignore[assignment]

    def _flush_code_manifest() -> None:
        nonlocal _manifest_code
        if not _upsert_code_manifest or not _manifest_code:
            return
        ready = [(r, rp) for (r, rp, ei) in _manifest_code if ei <= _code_flushed]
        _manifest_code = [(r, rp, ei) for (r, rp, ei) in _manifest_code if ei > _code_flushed]
        if ready:
            _upsert_code_manifest(db_path, [  # type: ignore[arg-type]
                (rp, r, to_process[(r, rp)].stat().st_mtime, _sha256(to_process[(r, rp)]))  # type: ignore[index]
                for r, rp in ready
            ])

    def _flush_doc_manifest() -> None:
        nonlocal _manifest_docs
        if not _upsert_doc_manifest or not _manifest_docs:
            return
        ready = [(r, rp) for (r, rp, ei) in _manifest_docs if ei <= _doc_flushed]
        _manifest_docs = [(r, rp, ei) for (r, rp, ei) in _manifest_docs if ei > _doc_flushed]
        if ready:
            _upsert_doc_manifest(ddb_path, [  # type: ignore[arg-type]
                (rp, r, to_process_docs[(r, rp)].stat().st_mtime, _sha256(to_process_docs[(r, rp)]))  # type: ignore[index]
                for r, rp in ready
            ])

    def _emit_embed(n: int, elapsed: float) -> None:
        nonlocal chunks_embedded
        chunks_embedded += n
        if layout is not None:
            avg_ch = sum(r.chunks for r in file_records) / max(1, len(file_records))
            layout.on_embed_batch(n, elapsed, chunks_embedded, avg_ch)

    while sentinels_seen < num_producers:
        try:
            item = q.get(timeout=0.05)
        except queue.Empty:
            continue

        if item is None:
            sentinels_seen += 1
            continue

        kind, payload, elapsed, root, rel, parse_info = item
        abs_path = str(Path(root) / rel)

        if kind == _KIND_ERROR:
            if layout is not None:
                layout.on_error(abs_path, root, payload)
            continue

        if kind == _KIND_CODE:
            skipped = not payload
            skip_reason = "zero_chunks" if skipped else ""
            pending_code.extend(payload)
            successful_code.add((root, rel))
            lang = payload[0].language if payload else "unknown"
            fr = _FileRecord(
                path=abs_path, kind="code", language=lang,
                chunks=len(payload), elapsed=elapsed,
                skipped=skipped, skip_reason=skip_reason,
            )
            if _upsert_code_manifest:
                if payload:
                    _code_recv += len(payload)
                    _manifest_code.append((root, rel, _code_recv))
                else:
                    abs_p = to_process[(root, rel)]  # type: ignore[index]
                    _upsert_code_manifest(db_path, [(rel, root, abs_p.stat().st_mtime, _sha256(abs_p))])  # type: ignore[arg-type]
        else:
            if isinstance(payload, tuple):
                doc_sections, doc_pages = payload
            else:
                doc_sections, doc_pages = payload, []
            skipped = not doc_sections
            skip_reason = "zero_chunks" if skipped else ""
            pending_doc.extend(doc_sections)
            pending_pages.extend(doc_pages)
            successful_docs.add((root, rel))
            ext = Path(rel).suffix.lower().lstrip(".")
            lang = ext if ext in ("pdf", "html", "htm") else "doc"
            fr = _FileRecord(
                path=abs_path, kind="doc", language=lang,
                chunks=len(doc_sections), elapsed=elapsed,
                skipped=skipped, skip_reason=skip_reason,
            )
            if _upsert_doc_manifest:
                if doc_sections:
                    _doc_recv += len(doc_sections)
                    _manifest_docs.append((root, rel, _doc_recv))
                else:
                    abs_p = to_process_docs[(root, rel)]  # type: ignore[index]
                    _upsert_doc_manifest(ddb_path, [(rel, root, abs_p.stat().st_mtime, _sha256(abs_p))])  # type: ignore[arg-type]

        file_records.append(fr)
        if layout is not None:
            layout.on_file_parsed(abs_path, root, fr.chunks, elapsed, skipped, skip_reason)

        if db_path and len(pending_code) >= _CHECKPOINT_SIZE:
            batch, pending_code = pending_code[:_CHECKPOINT_SIZE], pending_code[_CHECKPOINT_SIZE:]
            t0 = time.monotonic()
            n = _flush_code_batch(batch, db_path, device, precision, batch_size)
            code_stored += n
            _code_flushed += len(batch)
            _flush_code_manifest()
            _emit_embed(n, time.monotonic() - t0)

        if ddb_path and len(pending_doc) >= _CHECKPOINT_SIZE:
            batch, pending_doc = pending_doc[:_CHECKPOINT_SIZE], pending_doc[_CHECKPOINT_SIZE:]
            t0 = time.monotonic()
            n = _flush_doc_batch(batch, ddb_path, device, precision, batch_size)
            _flush_doc_pages(pending_pages, ddb_path)
            pending_pages.clear()
            docs_stored += n
            _doc_flushed += len(batch)
            _flush_doc_manifest()
            _emit_embed(n, time.monotonic() - t0)

    # Drain remainders
    if db_path and pending_code:
        t0 = time.monotonic()
        n = _flush_code_batch(pending_code, db_path, device, precision, batch_size)
        code_stored += n
        _code_flushed += len(pending_code)
        _flush_code_manifest()
        _emit_embed(n, time.monotonic() - t0)
    if ddb_path and (pending_doc or pending_pages):
        t0 = time.monotonic()
        n = 0
        if pending_doc:
            n = _flush_doc_batch(pending_doc, ddb_path, device, precision, batch_size)
            docs_stored += n
            _doc_flushed += len(pending_doc)
        _flush_doc_pages(pending_pages, ddb_path)
        pending_pages.clear()
        _flush_doc_manifest()
        if n:
            _emit_embed(n, time.monotonic() - t0)

    return code_stored, docs_stored, successful_code, successful_docs, file_records


def _write_build_report(
    out_dir: Path,
    file_records: list,
    parse_errors: list,
    total_elapsed: float,
    code_stored: int,
    docs_stored: int,
    db_path: Path | None,
    ddb_path: Path | None,
) -> Path:
    report_path = out_dir / "build-report.txt"

    code_records = [r for r in file_records if r.kind == "code"]
    doc_records = [r for r in file_records if r.kind == "doc"]
    code_skipped = [r for r in code_records if r.skipped]
    doc_skipped = [r for r in doc_records if r.skipped]

    lang_stats: dict[str, dict] = {}
    for r in file_records:
        s = lang_stats.setdefault(r.language, {"files": 0, "chunks": 0, "elapsed": 0.0})
        s["files"] += 1
        s["chunks"] += r.chunks
        s["elapsed"] += r.elapsed

    lines: list[str] = [
        "qrag build report",
        f"Generated : {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"Output    : {out_dir.name}",
        "",
        "=" * 72,
        "SUMMARY",
        "=" * 72,
        f"Status                 : {'FAILED' if parse_errors else 'SUCCESS'}",
        f"Files failed           : {len(parse_errors)}",
        f"Total wall-clock time  : {_fmt_elapsed(total_elapsed)}",
        f"Code files processed   : {len(code_records)} ({len(code_skipped)} skipped)",
        f"Doc files processed    : {len(doc_records)} ({len(doc_skipped)} skipped)",
        f"Code chunks stored     : {code_stored:,}",
        f"Doc sections stored    : {docs_stored:,}",
    ]
    if db_path and db_path.exists():
        lines.append(f"code.db size           : {db_path.stat().st_size / 1_048_576:.1f} MB")
    if ddb_path and ddb_path.exists():
        lines.append(f"docs.db size           : {ddb_path.stat().st_size / 1_048_576:.1f} MB")
    lines.append("")

    lines += [
        "=" * 72,
        "BY LANGUAGE",
        "=" * 72,
        f"{'Language':<20} {'Files':>6} {'Chunks':>8} {'Avg/file':>10} {'Time':>10}",
        "-" * 58,
    ]
    for lang, s in sorted(lang_stats.items(), key=lambda x: x[1]["chunks"], reverse=True):
        avg = s["chunks"] / max(1, s["files"])
        lines.append(
            f"{lang:<20} {s['files']:>6} {s['chunks']:>8,} {avg:>10.1f} {_fmt_elapsed(s['elapsed']):>10}"
        )
    lines.append("")

    if code_records:
        lines += [
            "=" * 72,
            "CODE FILES",
            "=" * 72,
            f"{'Path':<60} {'Language':<14} {'Chunks':>6} {'Time':>8}",
            "-" * 92,
        ]
        for r in sorted(code_records, key=lambda x: x.path):
            flag = "  [zero chunks]" if r.skipped else ""
            lines.append(
                f"{r.path:<60} {r.language:<14} {r.chunks:>6} {_fmt_elapsed(r.elapsed):>8}{flag}"
            )
        lines.append("")

    if doc_records:
        lines += [
            "=" * 72,
            "DOC FILES",
            "=" * 72,
            f"{'Path':<60} {'Type':<8} {'Sections':>8} {'Time':>8}",
            "-" * 88,
        ]
        for r in sorted(doc_records, key=lambda x: x.path):
            flag = "  [zero sections]" if r.skipped else ""
            lines.append(
                f"{r.path:<60} {r.language:<8} {r.chunks:>8} {_fmt_elapsed(r.elapsed):>8}{flag}"
            )
        lines.append("")

    all_skipped = [(r.path, r.skip_reason) for r in file_records if r.skipped]
    all_skipped += [(p, "parse_error") for p, _ in parse_errors]
    if all_skipped:
        lines += [
            "=" * 72,
            "SKIPPED FILES",
            "=" * 72,
            f"{'Reason':<15} Path",
            "-" * 72,
        ]
        for path, reason in sorted(all_skipped):
            lines.append(f"{reason:<15} {path}")
        lines.append("")

    if parse_errors:
        lines += ["=" * 72, "PROCESSING ERRORS", "=" * 72]
        for path, message in parse_errors:
            lines.append(f"{path}: {message}")
        lines.append("")

    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report_path


@dataclass
class _DbSnapshotRow:
    name: str
    size_bytes: int
    files_indexed: int
    last_built: str


@dataclass
class _KindDelta:
    unchanged: int = 0
    changed: int = 0
    new: int = 0
    deleted: int = 0
    to_process: dict[tuple[str, str], Path] = field(default_factory=dict)
    deleted_keys: list[tuple[str, str]] = field(default_factory=list)
    changed_keys: list[tuple[str, str]] = field(default_factory=list)
    mtime_only_updates: list[tuple[str, str, float, str]] = field(default_factory=list)
    dropped_roots: list[tuple[str, int]] = field(default_factory=list)

    @property
    def files_to_process(self) -> int:
        return self.changed + self.new

    @property
    def has_changes(self) -> bool:
        return bool(self.changed or self.new or self.deleted)


def _format_db_dir(out_dir: Path) -> str:
    """Format out_dir with leading '~/' when inside the user's home directory."""
    try:
        rel = out_dir.resolve().relative_to(Path.home().resolve())
        return f"~/{rel.as_posix()}/"
    except ValueError:
        return f"{out_dir}{os.sep}"


def _format_last_built(db_path: Path) -> str:
    """Return UTC last-built timestamp from build_meta, falling back to file mtime."""
    from .database import get_build_meta

    raw = get_build_meta(db_path, "last_built_at")
    if raw:
        try:
            dt = datetime.datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return dt.astimezone(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        except ValueError:
            return raw
    mtime = db_path.stat().st_mtime
    return datetime.datetime.fromtimestamp(mtime, tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _gather_db_snapshot(out_dir: Path) -> list[_DbSnapshotRow]:
    """Read-only snapshot of existing code.db / docs.db under out_dir."""
    from .database import load_manifest

    rows: list[_DbSnapshotRow] = []
    for db_name in ("code.db", "docs.db"):
        p = out_dir / db_name
        if p.exists():
            rows.append(_DbSnapshotRow(
                name=db_name,
                size_bytes=p.stat().st_size,
                files_indexed=len(load_manifest(p)),
                last_built=_format_last_built(p),
            ))
    return rows


def _render_existing_db_snapshot(out_dir: Path, rows: list[_DbSnapshotRow]) -> None:
    """Render Step 1 of pre-build visualization: existing database snapshot."""
    if not rows:
        return
    from .explore import human_size

    click.echo(f"\nExisting database: {_format_db_dir(out_dir)}")
    try:
        from rich.box import SQUARE
        from rich.console import Console
        from rich.table import Table

        table = Table(box=SQUARE, show_header=True)
        table.add_column("Database", no_wrap=True)
        table.add_column("Size", justify="right", no_wrap=True)
        table.add_column("Files indexed", justify="right", no_wrap=True)
        table.add_column("Last built", no_wrap=True)
        for r in rows:
            table.add_row(r.name, human_size(r.size_bytes), f"{r.files_indexed:,}", r.last_built)
        Console(highlight=False).print(table)
    except ImportError:
        headers = ("Database", "Size", "Files indexed", "Last built")
        formatted = [
            (r.name, human_size(r.size_bytes), f"{r.files_indexed:,}", r.last_built)
            for r in rows
        ]
        widths = [
            max(len(headers[i]), *(len(row[i]) for row in formatted))
            for i in range(4)
        ]
        top = "┌" + "┬".join("─" * (w + 2) for w in widths) + "┐"
        mid = "├" + "┼".join("─" * (w + 2) for w in widths) + "┤"
        bot = "└" + "┴".join("─" * (w + 2) for w in widths) + "┘"
        click.echo(top)
        click.echo("│ " + " │ ".join(headers[i].ljust(widths[i]) for i in range(4)) + " │")
        click.echo(mid)
        for row in formatted:
            click.echo(
                f"│ {row[0].ljust(widths[0])} │ {row[1].rjust(widths[1])} "
                f"│ {row[2].rjust(widths[2])} │ {row[3].ljust(widths[3])} │"
            )
        click.echo(bot)


def _compute_kind_delta(
    files_by_dir: dict[Path, list[Path]],
    db_path: Path,
    *,
    force: bool,
) -> _KindDelta:
    """Pure read-only delta analysis comparing input files against an existing DB manifest."""
    from .database import load_manifest

    delta = _KindDelta()
    walk: dict[tuple[str, str], float] = {}
    for d, files in files_by_dir.items():
        root = str(d.resolve())
        for f in files:
            walk[(root, str(f.relative_to(d)))] = f.stat().st_mtime

    manifest = {} if force else load_manifest(db_path)

    if manifest and not force:
        stored_roots = {r for (r, _) in manifest}
        current_roots = {str(d.resolve()) for d in files_by_dir}
        for dr in sorted(stored_roots - current_roots):
            n_drop = sum(1 for (r, _) in manifest if r == dr)
            delta.dropped_roots.append((dr, n_drop))

    deleted_set = set(manifest) - set(walk)
    delta.deleted = len(deleted_set)
    delta.deleted_keys = sorted(deleted_set)

    new_set = set(walk) - set(manifest)
    delta.new = len(new_set)
    for (root, rel) in new_set:
        delta.to_process[(root, rel)] = Path(root) / rel

    for (root, rel) in set(walk) & set(manifest):
        curr_mtime = walk[(root, rel)]
        stored_mtime, stored_sha = manifest[(root, rel)]
        if curr_mtime == stored_mtime:
            delta.unchanged += 1
        else:
            abs_p = Path(root) / rel
            if _sha256(abs_p) != stored_sha:
                delta.changed += 1
                delta.changed_keys.append((root, rel))
                delta.to_process[(root, rel)] = abs_p
            else:
                delta.unchanged += 1
                delta.mtime_only_updates.append((rel, root, curr_mtime, stored_sha))

    return delta


def _unchanged_only_delta(db_path: Path) -> _KindDelta:
    """Delta for a DB kind with no input files in the current invocation."""
    from .database import load_manifest

    return _KindDelta(unchanged=len(load_manifest(db_path)) if db_path.exists() else 0)


def _render_delta_preview(code_delta: _KindDelta, docs_delta: _KindDelta) -> None:
    """Render Step 2 of pre-build visualization: delta preview."""
    rows = [("Code", code_delta), ("Docs", docs_delta)]
    w_unch = max(len(f"{d.unchanged:,}") for _, d in rows)
    w_chg = max(len(f"{d.changed:,}") for _, d in rows)
    w_new = max(len(f"{d.new:,}") for _, d in rows)
    w_del = max(len(f"{d.deleted:,}") for _, d in rows)

    click.echo("\nDelta analysis:")
    for label, d in rows:
        click.echo(
            f"  {label}:  "
            f"{d.unchanged:>{w_unch},} unchanged  •  "
            f"{d.changed:>{w_chg},} changed  •  "
            f"{d.new:>{w_new},} new  •  "
            f"{d.deleted:>{w_del},} deleted"
        )
    total_to_process = code_delta.files_to_process + docs_delta.files_to_process
    noun = "file" if total_to_process == 1 else "files"
    click.echo(f"  → {total_to_process:,} {noun} to process")


def _confirm_build(yes_flag: bool) -> None:
    """Step 3 of pre-build visualization: require explicit confirmation unless --yes."""
    if yes_flag:
        return
    try:
        confirmed = click.confirm("Proceed with build?", default=False)
    except click.Abort:
        if not sys.stdin.isatty():
            raise UserError("build confirmation requires --yes in non-interactive mode.")
        raise
    if not confirmed:
        click.echo("Aborted.")
        sys.exit(0)


@cli.command()
@click.option("-i", "--input", "input_dirs", multiple=True, required=True,
              type=click.Path(exists=True, file_okay=False, path_type=Path),
              help="Input directory (code and/or docs); repeatable")
@click.option("-o", "--output", required=True, help="Database name, e.g. my-project")
@click.option("--device", default="auto", show_default=True,
              type=click.Choice(["auto", "cpu", "cuda"]),
              help="Embedding device: auto detects CUDA and falls back to CPU")
@click.option("--limit-cpu", default=None, type=int,
              help="Max CPU cores for parallel chunking (default: all available cores)")
@click.option("--batch-size", "batch_size", default=None, type=int,
              help="Embedding batch size (default: 256 for CPU, 1024 for CUDA)")
@click.option("--force", is_flag=True,
              help="Force full rebuild, ignoring incremental state")
@click.option("--yes", "-y", "yes_flag", is_flag=True,
              help="Skip confirmation prompt before building")
@click.option("--no-preview", "no_preview", is_flag=True,
              help="Skip existing database snapshot and delta preview")
@click.option("--no-resume", "no_resume", is_flag=True,
              help="Ignore any interrupted build state and start fresh")
@click.option("--no-text-fallback", "no_text_fallback", is_flag=True,
              help="Disable line-window text fallback for clean code files with zero extracted symbols")
def build(input_dirs: tuple[Path, ...], output: str, device: str, limit_cpu: int | None, batch_size: int | None, force: bool, yes_flag: bool, no_preview: bool, no_resume: bool, no_text_fallback: bool):
    """Parse, embed, and store code and/or docs into a named database.

    Each -i directory is scanned automatically: source files and build system
    files (C, C++, Rust, Python, Go, JS/TS, Java, CMake, Makefile, Cargo.toml,
    and many more) go into code.db; .pdf/.html/.htm files go into docs.db.
    Pass -i multiple times to combine directories.

    On re-run, only changed files are re-embedded. Use --force to rebuild
    everything from scratch.
    """
    _ensure_build_deps()
    from .embedder import default_batch_size, resolve_device

    if limit_cpu is not None and limit_cpu < 1:
        raise UserError(f"--limit-cpu={limit_cpu} must be at least 1.")

    if limit_cpu is not None and limit_cpu > (os.cpu_count() or 1):
        raise UserError(f"--limit-cpu={limit_cpu} exceeds available cores ({os.cpu_count()}).")

    try:
        resolved_device = resolve_device(device)
    except ValueError as e:
        raise UserError(str(e))

    if batch_size is None:
        batch_size = default_batch_size(resolved_device)

    precision = "float32"

    click.echo(f"[build] device={resolved_device}  batch-size={batch_size}  precision={precision}")

    out_dir = CACHE_DIR / output

    # ── GH#31: detect interrupted build ───────────────────────────────────
    if not force and (out_dir / _BUILD_STATE_FILE).exists():
        try:
            _state = json.loads((out_dir / _BUILD_STATE_FILE).read_text())
        except Exception:
            _state = {}
        _files_done = _count_manifest_rows(out_dir)
        _files_total = _state.get("files_total", 0)
        _started_raw = _state.get("started_at", "")
        _started_fmt = _started_raw[:16].replace("T", " ") if len(_started_raw) >= 16 else _started_raw
        _pct = f"{_files_done / max(1, _files_total):.0%}"
        click.echo(
            f"⚡ Interrupted build detected "
            f"(started {_started_fmt}, {_files_done}/{_files_total} files done [{_pct}]):"
        )
        _saved_dirs = _state.get("input_dirs", [])
        if _saved_dirs:
            click.echo("  " + "  ".join(f"-i {d}" for d in _saved_dirs))
        _saved_hash = _state.get("input_dirs_hash", "")
        if _saved_hash and _dirs_hash(input_dirs) != _saved_hash:
            click.echo("  Note: -i dirs differ from the interrupted run — proceeding with current dirs.")
        if no_resume:
            click.echo("[build] --no-resume: discarding interrupted state, starting fresh.")
            _clear_build_state(out_dir)
        elif not sys.stdin.isatty():
            click.echo("[build] Non-interactive mode: auto-resuming.")
        else:
            if not click.confirm("Resume?", default=True):
                click.echo("[build] Discarding interrupted state, starting fresh.")
                _clear_build_state(out_dir)

    # Group files by their input directory (needed for manifest rel_path computation)
    code_by_dir: dict[Path, list[Path]] = {}
    doc_by_dir: dict[Path, list[Path]] = {}

    for d in input_dirs:
        code_files, doc_files = _detect_input_type(d)
        if code_files:
            exts = sorted({f.suffix.lower() or f.name for f in code_files})
            ext_str = "/".join(exts[:6]) + ("…" if len(exts) > 6 else "")
            click.echo(f"[code] {d} — {len(code_files)} file(s) [{ext_str}]")
            code_by_dir[d] = code_files
        if doc_files:
            click.echo(f"[docs] {d} — {len(doc_files)} .pdf/.html file(s)")
            doc_by_dir[d] = doc_files
        if not code_files and not doc_files:
            click.echo(f"[warn] {d} — no supported source, build, or doc files found, skipping")

    all_code_files = [f for files in code_by_dir.values() for f in files]
    all_doc_files = [f for files in doc_by_dir.values() for f in files]

    if not all_code_files and not all_doc_files:
        raise UserError("No supported source, build, or doc files found in any input directory.")

    _logger.info("build: %d code file(s), %d doc file(s)", len(all_code_files), len(all_doc_files))

    # ── GH#30: read-only snapshot + delta analysis before any mutations ───
    snapshot_rows = _gather_db_snapshot(out_dir)
    code_delta = (
        _compute_kind_delta(code_by_dir, out_dir / "code.db", force=force)
        if all_code_files
        else _unchanged_only_delta(out_dir / "code.db")
    )
    docs_delta = (
        _compute_kind_delta(doc_by_dir, out_dir / "docs.db", force=force)
        if all_doc_files
        else _unchanged_only_delta(out_dir / "docs.db")
    )

    if not no_preview:
        _render_existing_db_snapshot(out_dir, snapshot_rows)
        _render_delta_preview(code_delta, docs_delta)

    # ── GH#29: warn before --force deletes existing databases ─────────────
    if force:
        _dbs_to_delete: list[Path] = []
        if all_code_files and (out_dir / "code.db").exists():
            _dbs_to_delete.append(out_dir / "code.db")
        if all_doc_files and (out_dir / "docs.db").exists():
            _dbs_to_delete.append(out_dir / "docs.db")
        if _dbs_to_delete:
            from .database import load_manifest as _load_manifest_for_warn
            click.echo("Warning: --force will permanently delete:")
            for _p in _dbs_to_delete:
                _size_mb = _p.stat().st_size / 1_048_576
                _mtime = _format_last_built(_p)
                _nfiles = len(_load_manifest_for_warn(_p))
                click.echo(f"  {_p}  ({_size_mb:.1f} MB, {_nfiles} files indexed, last built {_mtime})")

    # ── GH#30: always confirm before proceeding unless --yes ──────────────
    _confirm_build(yes_flag)

    out_dir.mkdir(parents=True, exist_ok=True)

    # ── GH#29: clear interrupted state on --force ─────────────────────────
    if force:
        _clear_build_state(out_dir)

    db_path: Path | None = None
    ddb_path: Path | None = None
    to_process: dict[tuple[str, str], Path] = {}
    to_process_docs: dict[tuple[str, str], Path] = {}
    code_changed = False
    docs_changed = False

    # ── Apply code delta mutations ─────────────────────────────────────────
    if all_code_files:
        from .database import (
            delete_chunks_for_file, init_code_db,
            upsert_manifest_rows_batch, delete_manifest_row,
        )

        db_path = out_dir / "code.db"
        if force and db_path.exists():
            db_path.unlink()
        init_code_db(db_path)

        # GH#32: dropped roots — warn and clean up their chunks
        for dr, n_drop in code_delta.dropped_roots:
            click.echo(f"[build] Removing {n_drop} file(s) from dropped root: {dr}")

        for (root, rel) in code_delta.deleted_keys:
            delete_chunks_for_file(db_path, str(Path(root) / rel))
            delete_manifest_row(db_path, rel, root)

        for (root, rel) in code_delta.changed_keys:
            delete_chunks_for_file(db_path, str(Path(root) / rel))

        if code_delta.mtime_only_updates:
            upsert_manifest_rows_batch(db_path, code_delta.mtime_only_updates)

        to_process = code_delta.to_process
        code_changed = code_delta.has_changes

    # ── Apply docs delta mutations ─────────────────────────────────────────
    if all_doc_files:
        from .database import (
            delete_sections_for_source, init_docs_db,
            upsert_manifest_rows_batch, delete_manifest_row,
        )

        ddb_path = out_dir / "docs.db"
        if force and ddb_path.exists():
            ddb_path.unlink()
        init_docs_db(ddb_path)

        # GH#32: dropped roots — warn and clean up their sections
        for dr, n_drop in docs_delta.dropped_roots:
            click.echo(f"[build] Removing {n_drop} doc file(s) from dropped root: {dr}")

        for (root, rel) in docs_delta.deleted_keys:
            delete_sections_for_source(ddb_path, str(Path(root) / rel))
            delete_manifest_row(ddb_path, rel, root)

        for (root, rel) in docs_delta.changed_keys:
            delete_sections_for_source(ddb_path, str(Path(root) / rel))

        if docs_delta.mtime_only_updates:
            upsert_manifest_rows_batch(ddb_path, docs_delta.mtime_only_updates)

        to_process_docs = docs_delta.to_process
        docs_changed = docs_delta.has_changes

    # ── GH#31: write state file so an interruption can be detected next run ─
    _files_remaining = len(to_process) + len(to_process_docs)
    if _files_remaining > 0:
        _write_build_state(out_dir, input_dirs, resolved_device, limit_cpu, batch_size or 0, output, _files_remaining)

    # ── Concurrent parse → embed → checkpoint ─────────────────────────────
    num_producers = (1 if to_process else 0) + (1 if to_process_docs else 0)
    t_build_start = time.monotonic()
    file_records: list[_FileRecord] = []

    if num_producers > 0:
        total_files = len(to_process) + len(to_process_docs)
        q: queue.Queue = queue.Queue(maxsize=_QUEUE_MAXSIZE)
        producer_errors: list[tuple[str, str]] = []
        threads = []

        # Proportional CPU split — avoids over-subscribing with 2× cpu_count processes
        code_workers, doc_workers = _compute_worker_split(
            len(to_process), len(to_process_docs), limit_cpu=limit_cpu,
        )

        if to_process:
            from functools import partial
            code_producer = (
                partial(_run_code_producer, text_fallback=False)
                if no_text_fallback else _run_code_producer
            )
            t = threading.Thread(
                target=_run_producer_safely,
                args=(code_producer, _KIND_CODE, to_process, code_workers, q, producer_errors),
                daemon=True,
            )
            t.start()
            threads.append(t)

        if to_process_docs:
            t = threading.Thread(
                target=_run_producer_safely,
                args=(_run_doc_producer, _KIND_DOC, to_process_docs, doc_workers, q, producer_errors),
                daemon=True,
            )
            t.start()
            threads.append(t)

        with _suppress_thread_keyboard_interrupt():
            if not _verbose:
                from .tui import BuildLayout
                with BuildLayout(total_files, out_dir, code_workers, doc_workers) as layout:
                    code_stored, docs_stored, successful_code, successful_docs, file_records = _consume_and_embed(
                        q, num_producers, db_path, ddb_path, resolved_device, precision, batch_size,
                        layout=layout, to_process=to_process, to_process_docs=to_process_docs,
                        total_files=total_files,
                    )
                    for t in threads:
                        t.join()
            else:
                click.echo(
                    f"[build] parsing {len(to_process)} code file(s) + "
                    f"{len(to_process_docs)} doc file(s) concurrently "
                    f"(code_workers={code_workers}, doc_workers={doc_workers})..."
                )
                code_stored, docs_stored, successful_code, successful_docs, file_records = _consume_and_embed(
                    q, num_producers, db_path, ddb_path, resolved_device, precision, batch_size,
                    layout=None, to_process=to_process, to_process_docs=to_process_docs,
                    total_files=total_files,
                )
                for t in threads:
                    t.join()

        for path, msg in producer_errors:
            click.echo(f"  Warning: {path}: {msg}", err=True)
            _logger.error("producer error: %s: %s", path, msg)

        # GH#28: manifest rows are now written incrementally inside _consume_and_embed.
        # Log counts for diagnostics only.
        if successful_code:
            _logger.info("build: stored %d code chunks in %s", code_stored, db_path)
        if successful_docs:
            _logger.info("build: stored %d doc sections in %s", docs_stored, ddb_path)

        # IS2 — build report
        total_elapsed = time.monotonic() - t_build_start
        report_path = _write_build_report(
            out_dir, file_records, producer_errors, total_elapsed,
            code_stored, docs_stored, db_path, ddb_path,
        )

        if producer_errors:
            click.echo(
                f"[build] FAILED: {len(producer_errors)} file(s) failed to process.",
                err=True,
            )
            click.echo(f"  Build report: {report_path}", err=True)
            sys.exit(1)

        # IS1 — uv-style final summary (bars already collapsed via transient=True)
        parts = []
        if code_stored:
            parts.append(f"{code_stored:,} code chunks")
        if docs_stored:
            parts.append(f"{docs_stored:,} doc sections")
        click.echo(f"✓ {' + '.join(parts) if parts else 'nothing new'} in {_fmt_elapsed(total_elapsed)}")
        click.echo(f"  Build report: {report_path}")

    if not code_changed:
        click.echo("[build] nothing changed (code)")
    if not docs_changed:
        click.echo("[build] nothing changed (docs)")

    # Record last successful build timestamp in build_meta (GH#30)
    from .database import get_build_meta, set_build_meta
    _built_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if db_path and db_path.exists() and (code_changed or get_build_meta(db_path, "last_built_at") is None):
        set_build_meta(db_path, "last_built_at", _built_ts)
    if ddb_path and ddb_path.exists() and (docs_changed or get_build_meta(ddb_path, "last_built_at") is None):
        set_build_meta(ddb_path, "last_built_at", _built_ts)

    version_cfg = {"embedding_model": "all-MiniLM-L6-v2"}
    with open(out_dir / "config.json", "w") as f:
        json.dump(version_cfg, f, indent=2)

    add_active_version(output)
    click.echo(f"Version '{output}' added to active versions.")
    _clear_build_state(out_dir)  # GH#31: clean completion — no interrupted state


# ---------------------------------------------------------------------------
# SEARCH — Query indexes locally
# ---------------------------------------------------------------------------

class _SearchGroup(click.Group):
    """A Click Group that routes unknown leading tokens to the group callback.

    Click puts the first non-option token in ``_protected_args`` and tries to
    resolve it as a subcommand, raising UsageError for unrecognised tokens.
    This subclass moves unrecognised first tokens back into ``ctx.args`` so
    Click's ``invoke_without_command`` path runs the group callback instead.
    Registered subcommands (``code``, ``docs``, ``symbol``) route normally.
    """

    def invoke(self, ctx: click.Context) -> object:
        all_args = [*ctx._protected_args, *ctx.args]
        if all_args and all_args[0] not in self.commands:
            ctx.args = all_args
            ctx._protected_args = []
        return super().invoke(ctx)


@cli.group("search", cls=_SearchGroup, invoke_without_command=True,
           context_settings={"allow_extra_args": True, "allow_interspersed_args": False})
@click.option("--top-k", default=5, show_default=True, help="Number of results to return")
@click.option("--json", "as_json", is_flag=True, help="Emit structured JSON output")
@click.pass_context
def search(ctx, top_k: int, as_json: bool):
    """Search code and/or docs. Without a subcommand, searches all three."""
    if ctx.invoked_subcommand is not None:
        return

    if not ctx.args:
        click.echo(ctx.get_help())
        sys.exit(0)

    query = " ".join(ctx.args)

    from .api import merge_code_results, merge_doc_results
    from .database import search_code as db_search_code, search_docs as db_search_docs, get_symbol as db_get_symbol
    from .embedder import embed_one

    with _spinner("Searching…"):
        q_emb = embed_one(query)

    symbol_hit = None
    for code_db in code_db_paths():
        if code_db.exists():
            symbol_hit = db_get_symbol(code_db, query)
            if symbol_hit is not None:
                break

    all_code: list[dict] = []
    for code_db in code_db_paths():
        if code_db.exists():
            all_code.extend(db_search_code(code_db, q_emb, top_k=top_k, query_text=query))
    merged_code = merge_code_results(all_code, top_k=top_k)

    all_docs: list[dict] = []
    for docs_db in docs_db_paths():
        if docs_db.exists():
            all_docs.extend(db_search_docs(docs_db, q_emb, top_k=top_k, query_text=query))
    merged_docs = merge_doc_results(all_docs, top_k=top_k)

    if as_json:
        click.echo(json.dumps({
            "query": query,
            "symbol": symbol_hit,
            "code": merged_code,
            "docs": merged_docs,
        }, indent=2))
        return

    found_any = False
    if symbol_hit is not None:
        click.echo(f"\n[SYMBOL] {symbol_hit['symbol_name']}  ({symbol_hit['type']})")
        click.echo(f"File   : {symbol_hit['file_path']}:{symbol_hit['line_start']}-{symbol_hit['line_end']}")
        click.echo(f"\n{symbol_hit['code_text']}")
        found_any = True

    if merged_code:
        if found_any:
            click.echo("\n" + "="*70)
        click.echo("\n[CODE]")
        for i, r in enumerate(merged_code, 1):
            click.echo(
                f"[{i}] {r['symbol_name']}  ({r['type']})  score={r['similarity_score']}\n"
                f"    {r['file_path']}:{r['line_start']}-{r['line_end']}"
            )
        found_any = True

    if merged_docs:
        if found_any:
            click.echo("\n" + "="*70)
        click.echo("\n[DOCS]")
        for i, r in enumerate(merged_docs, 1):
            tags = ", ".join(r["feature_tags"]) if r["feature_tags"] else ""
            page = f"  p.{r['page_range']}" if r["page_range"] else ""
            click.echo(
                f"[{i}] {r['title']}  score={r['similarity_score']}{page}\n"
                f"    Tags: {tags}"
            )
        found_any = True

    if not found_any:
        click.echo("No results found in code or docs.")
        raise _CleanExit(1)


@search.command("code")
@click.argument("query")
@click.option("--top-k", default=5, show_default=True, help="Number of results to return")
@click.option("--json", "as_json", is_flag=True, help="Emit structured JSON output")
def search_code(query: str, top_k: int, as_json: bool):
    """Hybrid BM25 + semantic search over indexed code chunks."""
    from .api import merge_code_results
    from .database import search_code as db_search
    from .embedder import embed_one

    dbs = [p for p in code_db_paths() if p.exists()]
    if not dbs:
        raise UserError("No active code databases. Run `qrag ai active <version>` first.")

    with _spinner("Searching…"):
        q_emb = embed_one(query)
    all_results: list[dict] = []
    for db in dbs:
        _logger.debug("search-code: query=%r top_k=%d db=%s", query, top_k, db)
        all_results.extend(db_search(db, q_emb, top_k=top_k, query_text=query))

    results = merge_code_results(all_results, top_k=top_k)

    _logger.info("search-code: %d result(s) for query=%r across %d db(s)", len(results), query, len(dbs))

    if as_json:
        click.echo(json.dumps({"query": query, "results": results}, indent=2))
        return

    if not results:
        click.echo("No results found.")
        return

    for i, r in enumerate(results, 1):
        click.echo(
            f"\n[{i}] {r['symbol_name']}  ({r['type']})  score={r['similarity_score']}\n"
            f"    {r['file_path']}:{r['line_start']}-{r['line_end']}\n"
            f"    {r['code_snippet'][:120].replace(chr(10), ' ')}"
        )


@search.command("docs")
@click.argument("query")
@click.option("--top-k", default=5, show_default=True, help="Number of results to return")
@click.option("--json", "as_json", is_flag=True, help="Emit structured JSON output")
def search_docs(query: str, top_k: int, as_json: bool):
    """Hybrid BM25 + semantic search over indexed documentation sections."""
    from .api import merge_doc_results
    from .database import search_docs as db_search
    from .embedder import embed_one

    dbs = [p for p in docs_db_paths() if p.exists()]
    if not dbs:
        raise UserError("No active docs databases. Run `qrag ai active <version>` first.")

    with _spinner("Searching…"):
        q_emb = embed_one(query)
    all_results: list[dict] = []
    for db in dbs:
        _logger.debug("search-docs: query=%r top_k=%d db=%s", query, top_k, db)
        all_results.extend(db_search(db, q_emb, top_k=top_k, query_text=query))

    results = merge_doc_results(all_results, top_k=top_k)

    _logger.info("search-docs: %d result(s) for query=%r across %d db(s)", len(results), query, len(dbs))

    if as_json:
        click.echo(json.dumps({"query": query, "results": results}, indent=2))
        return

    if not results:
        click.echo("No results found.")
        return

    for i, r in enumerate(results, 1):
        tags = ", ".join(r["feature_tags"]) if r["feature_tags"] else ""
        page = f"  p.{r['page_range']}" if r["page_range"] else ""
        click.echo(
            f"\n[{i}] {r['title']}  score={r['similarity_score']}{page}\n"
            f"    Tags: {tags}\n"
            f"    {r['content'][:160].replace(chr(10), ' ')}"
        )


@search.command("symbol")
@click.argument("name")
@click.option("--json", "as_json", is_flag=True, help="Emit structured JSON output")
def search_symbol(name: str, as_json: bool):
    """Look up exact symbol definition by name."""
    from .database import get_symbol as db_get_symbol

    dbs = [p for p in code_db_paths() if p.exists()]
    if not dbs:
        raise UserError("No active code databases. Run `qrag ai active <version>` first.")

    result = None
    for db in dbs:
        result = db_get_symbol(db, name)
        if result is not None:
            break
    if result is None:
        if as_json:
            click.echo(json.dumps({"error": f"Symbol '{name}' not found"}))
        else:
            click.echo(f"Symbol '{name}' not found.")
        raise _CleanExit(1)

    if as_json:
        click.echo(json.dumps(result, indent=2))
        return

    click.echo(
        f"Symbol : {result['symbol_name']}  ({result['type']})\n"
        f"File   : {result['file_path']}:{result['line_start']}-{result['line_end']}\n"
        f"\n{result['code_text']}"
    )


@search.command("register")
@click.option("--address", default=None, help="Physical register address (e.g. 0x43000030)")
@click.option("--name", "register_name", default=None, help="Register name or substring")
@click.option("--base", "base_address", default=None, help="Base address (e.g. 0x43000000)")
@click.option("--offset", default=None, help="Offset (e.g. 0x30)")
@click.option("--soc", default=None, help="Optional SoC/module filter")
@click.option("--value", default=None, help="Optional register value to decode against bitfields")
@click.option("--json", "as_json", is_flag=True, help="Emit structured JSON output")
def search_register(
    address: str | None,
    register_name: str | None,
    base_address: str | None,
    offset: str | None,
    soc: str | None,
    value: str | None,
    as_json: bool,
):
    """Look up hardware register definitions and optionally decode a raw value."""
    from .api import fanout_lookup_register

    code_dbs = [p for p in code_db_paths() if p.exists()]
    docs_dbs = [p for p in docs_db_paths() if p.exists()]
    if not code_dbs and not docs_dbs:
        raise UserError("No active databases. Run `qrag ai active <version>` first.")

    result = fanout_lookup_register(
        code_dbs,
        docs_dbs,
        address=address,
        soc=soc,
        register_name=register_name,
        base_address=base_address,
        offset=offset,
        value=value,
    )
    if as_json:
        click.echo(json.dumps(result, indent=2))
        return

    click.echo(json.dumps(result, indent=2))


@search.command("page")
@click.argument("doc_name")
@click.argument("page_number", type=int)
@click.option("--padding", default=0, show_default=True, help="Surrounding pages to include (0-5)")
@click.option("--json", "as_json", is_flag=True, help="Emit structured JSON output")
def search_page(doc_name: str, page_number: int, padding: int, as_json: bool):
    """Retrieve contiguous PDF page text for DOC_NAME around PAGE_NUMBER."""
    from .api import fanout_get_page_context

    docs_dbs = [p for p in docs_db_paths() if p.exists()]
    if not docs_dbs:
        raise UserError("No active docs databases. Run `qrag ai active <version>` first.")

    res = fanout_get_page_context(
        docs_dbs, doc_name=doc_name, page_number=page_number, padding_pages=padding
    )
    if res is None:
        raise UserError(f"No pages found for '{doc_name}' around page {page_number}.")

    if as_json:
        click.echo(json.dumps(res, indent=2))
        return

    for p in res.get("pages", []):
        label = f"Page {p['page_number']}" if "page_number" in p else f"Pages {p.get('page_range', '')}"
        click.echo(f"\n=== {res['doc_name']} ({label}) ===")
        click.echo(p["content"])


# ---------------------------------------------------------------------------
# HUB — Share & manage indexes via GitHub
# ---------------------------------------------------------------------------

@cli.group("hub")
def hub():
    """Manage and share indexes via GitHub."""


@hub.command("list")
def hub_list():
    """List available versions on the configured repository."""
    url = repo_url()
    if not url:
        raise UserError("No repo URL configured. Set it with environment or config.")

    from .github_distribution import list_databases as gh_list
    gh_list(url)


@hub.command("download")
@click.argument("version")
def hub_download(version: str):
    """Download a version database from the repository."""
    url = repo_url()
    if not url:
        raise UserError("No repo URL configured. Set it with environment or config.")

    from .github_distribution import download_database
    with _spinner(f"Downloading '{version}'…"):
        download_database(url, version, CACHE_DIR)

    add_active_version(version)
    click.echo(f"Version '{version}' added to active versions.")


@hub.command("push")
@click.argument("version")
@click.option("--force", is_flag=True, help="Overwrite existing release")
def hub_push(version: str, force: bool):
    """Push version databases to the repository."""
    url = repo_url()
    if not url:
        raise UserError("No repo URL configured. Set it with environment or config.")

    version_dir = CACHE_DIR / version
    if not version_dir.exists():
        raise UserError(f"Version '{version}' not found in {CACHE_DIR}.")

    from .github_distribution import push_to_github
    with _spinner(f"Pushing '{version}'…"):
        push_to_github(url, version, version_dir, force=force)


@hub.command("delete")
@click.argument("version")
def hub_delete(version: str):
    """Delete a local version database."""
    version_dir = CACHE_DIR / version
    from .github_distribution import delete_database
    delete_database(version_dir)


# ---------------------------------------------------------------------------
# EXPLORE — Local export / import
# ---------------------------------------------------------------------------

@cli.group("explore", invoke_without_command=True)
@click.pass_context
def explore(ctx):
    """Explore local qrag databases. With no subcommand, open the interactive browser."""
    if ctx.invoked_subcommand is not None:
        return
    # No subcommand → interactive browser, falling back to a plain list.
    from . import explore as _explore
    if sys.stdin.isatty() and sys.stdout.isatty():
        from .tui import run_explore_browser
        if run_explore_browser():
            return
    versions = _explore.gather_local_versions()
    if not versions:
        click.echo("No local databases found in ~/.qrag.")
        click.echo("Build one with:  qrag build -i <path> -o <version>")
        return
    _render_version_table(versions)


def _render_version_table(versions: list) -> None:
    """Render `qrag explore list` — Rich table if available, plain text otherwise."""
    from .explore import human_age, human_size, lang_percentages

    def _content(v) -> str:
        return "+".join(k for k, present in (("code", v.has_code), ("docs", v.has_docs)) if present)

    def _langs(v, top: int = 3) -> str:
        pcts = lang_percentages(v.languages)[:top]
        return "  ".join(f"{lang} {pct:.0f}%" for lang, pct in pcts)

    try:
        from rich.box import SIMPLE_HEAVY
        from rich.console import Console
        from rich.table import Table
    except ImportError:
        for v in versions:
            flag = " *" if v.active else ""
            click.echo(
                f"{v.name:<20} {_content(v):<9} {human_size(v.size_bytes):>9}  "
                f"sym={v.symbols:<6} sec={v.sections:<5} [{_langs(v)}]  "
                f"{human_age(v.built_at)}{flag}"
            )
        click.echo("\n* = active   (activate with: qrag ai active <version>)")
        return

    table = Table(title="qrag databases", box=SIMPLE_HEAVY, title_justify="left")
    table.add_column("Version", style="bold cyan", no_wrap=True)
    table.add_column("Content")
    table.add_column("Size", justify="right")
    table.add_column("Symbols", justify="right")
    table.add_column("Sections", justify="right")
    table.add_column("Languages")
    table.add_column("Built")
    table.add_column("Active", justify="center")
    for v in versions:
        table.add_row(
            v.name,
            _content(v),
            human_size(v.size_bytes),
            f"{v.symbols:,}",
            f"{v.sections:,}",
            _langs(v),
            human_age(v.built_at),
            "[green]●[/green]" if v.active else "",
        )
    Console().print(table)


def _render_stats(stats) -> None:
    """Render `qrag explore stats VERSION` — lean panel (Rich if available)."""
    from .explore import human_age, human_size, lang_percentages

    lang_line = "  ".join(f"{lang} {pct:.0f}%" for lang, pct in lang_percentages(stats.languages)) or "—"
    header = f"{human_age(stats.built_at)} · {human_size(stats.size_bytes)}"
    if stats.active:
        header += " · active"
    if stats.embedding_model:
        header += f" · {stats.embedding_model}"

    lines = [header]
    if stats.has_code:
        lines.append(f"Code: {stats.code_chunks:,} chunks · {stats.symbols:,} symbols")
        lines.append(f"  {lang_line}")
    if stats.has_docs:
        lines.append(f"Docs: {stats.sections:,} sections · {stats.docs:,} docs · {stats.words:,} words")

    try:
        from rich.console import Console
        from rich.panel import Panel
        Console().print(Panel("\n".join(lines), title=f"[bold]{stats.name}[/bold]",
                              title_align="left", expand=False))
    except ImportError:
        click.echo(f"{stats.name}")
        for line in lines:
            click.echo(f"  {line}")


def _render_unified_table(rows: list) -> None:
    """Render a merged local+remote listing (Rich if available, else plain)."""
    from .explore import human_age, human_size, lang_percentages

    def _langs(local, top: int = 3) -> str:
        if local is None:
            return ""
        return "  ".join(f"{lang} {pct:.0f}%" for lang, pct in lang_percentages(local.languages)[:top])

    def _size(row) -> str:
        return human_size(row.local.size_bytes) if row.local else "—"

    def _built(row) -> str:
        if row.local:
            return human_age(row.local.built_at)
        if row.remote:
            return human_age(row.remote.updated_at)
        return "—"

    try:
        from rich.box import SIMPLE_HEAVY
        from rich.console import Console
        from rich.table import Table
    except ImportError:
        for row in rows:
            active = " *" if (row.local and row.local.active) else ""
            click.echo(
                f"{row.name:<20} {row.location:<13} {_size(row):>9}  "
                f"[{_langs(row.local)}]  {_built(row)}{active}"
            )
        click.echo("\n* = active   (activate with: qrag ai active <version>)")
        return

    table = Table(title="qrag databases", box=SIMPLE_HEAVY, title_justify="left")
    table.add_column("Version", style="bold cyan", no_wrap=True)
    table.add_column("Location")
    table.add_column("Size", justify="right")
    table.add_column("Languages")
    table.add_column("Updated")
    table.add_column("Active", justify="center")
    for row in rows:
        loc_styled = {
            "local+remote": "[green]local+remote[/green]",
            "local": "local",
            "remote": "[dim]remote[/dim]",
        }.get(row.location, row.location)
        table.add_row(
            row.name,
            loc_styled,
            _size(row),
            _langs(row.local),
            _built(row),
            "[green]●[/green]" if (row.local and row.local.active) else "",
        )
    Console().print(table)


@explore.command("list")
@click.option("--remote", "-r", "remote", is_flag=False, flag_value="", default=None,
              help="Also list versions from a remote (default remote if no name given).")
def explore_list(remote: str | None):
    """List local qrag databases (and optionally a remote's) with a summary."""
    from . import explore as _explore

    locals_ = _explore.gather_local_versions()

    if remote is None:
        if not locals_:
            click.echo("No local databases found in ~/.qrag.")
            click.echo("Build one with:  qrag build -i <path> -o <version>")
            return
        _render_version_table(locals_)
        return

    remotes: list = []
    warning: str | None = None
    try:
        with _spinner("Fetching remote versions…"):
            remotes = _explore.remote_versions(remote or None)
    except Exception as e:  # RemoteError and any transport failure
        warning = str(e)

    if not locals_ and not remotes:
        click.echo("No local databases found, and the remote returned nothing.")
        if warning:
            click.echo(f"Remote: {warning}", err=True)
        return

    _render_unified_table(_explore.merge_versions(locals_, remotes))
    if warning:
        click.echo(f"\nWarning: remote unavailable — {warning}", err=True)


@explore.command("stats")
@click.argument("version")
def explore_stats(version: str):
    """Show detailed statistics for a local database VERSION."""
    from . import explore as _explore
    if version not in _explore.local_version_names():
        available = _explore.local_version_names()
        msg = f"version '{version}' not found in ~/.qrag."
        if available:
            msg += f"\nAvailable: {', '.join(available)}"
        raise UserError(msg)
    _render_stats(_explore.compute_stats(version))


def _render_diff_verbose(diff) -> None:
    """Flat, CI-friendly diff output."""
    def _files(label, fd):
        click.echo(f"{label}:  +{len(fd.added)}  -{len(fd.removed)}  ~{len(fd.changed)}")
        for p in fd.added:
            click.echo(f"  + {p}")
        for p in fd.removed:
            click.echo(f"  - {p}")
        for p in fd.changed:
            click.echo(f"  ~ {p}")

    click.echo(f"diff {diff.v1} → {diff.v2}")
    _files("Code files", diff.code_files)
    _files("Doc files", diff.doc_files)
    click.echo(f"Symbols:  +{len(diff.symbols_added)}  -{len(diff.symbols_removed)}")
    for s in diff.symbols_added:
        click.echo(f"  + {s.name} ({s.type})")
    for s in diff.symbols_removed:
        click.echo(f"  - {s.name} ({s.type})")
    shifts = [(l, a, b) for l, a, b in diff.lang_shift if a != b]
    if shifts:
        click.echo("Language shift:")
        for lang, a, b in shifts:
            click.echo(f"  {lang}  {a:.0f}% → {b:.0f}%")


@explore.command("diff")
@click.argument("v1")
@click.argument("v2")
@click.option("--json", "as_json", is_flag=True, help="Emit the diff as JSON (for CI).")
@click.option("--verbose", is_flag=True, help="Print flat text instead of the interactive viewer.")
def explore_diff(v1: str, v2: str, as_json: bool, verbose: bool):
    """Compare two local versions V1 and V2."""
    from . import explore as _explore

    for v in (v1, v2):
        if v not in _explore.local_version_names():
            raise UserError(f"version '{v}' not found in ~/.qrag.")

    diff = _explore.compute_diff(v1, v2)

    if as_json:
        click.echo(json.dumps(diff.to_dict(), indent=2))
        return

    if not verbose and sys.stdin.isatty() and sys.stdout.isatty():
        from .tui import run_diff_viewer
        if run_diff_viewer(diff):
            return

    _render_diff_verbose(diff)


@explore.command("download")
@click.argument("version")
@click.option("--remote", "-r", default=None,
              help="Remote to download from (default remote if omitted).")
def explore_download(version: str, remote: str | None):
    """Download VERSION from a remote and register it as active."""
    from . import explore as _explore
    from .config import add_active_version

    try:
        backend = _explore.get_backend(remote)
        backend.check_auth()
    except _explore.RemoteError as e:
        raise UserError(str(e))

    with _spinner(f"Downloading '{version}' from '{backend.name}'…"):
        backend.download(version, CACHE_DIR)

    _explore.write_origin(version, backend.name)
    add_active_version(version)
    click.echo(f"✓ Downloaded '{version}' from '{backend.name}'. Added to active versions.")


def _remote_delete(version: str, remote: str, yes: bool) -> None:
    """Protected remote wipe: removes a published version for the whole team."""
    from . import explore as _explore

    try:
        backend = _explore.get_backend(remote or None)
    except _explore.RemoteError as e:
        raise UserError(str(e))

    click.echo(
        f"⚠  About to DELETE published version '{version}' from remote "
        f"'{backend.name}' ({backend.type})."
    )
    click.echo("   This removes it for the whole team and cannot be undone.")

    if not yes:
        if not sys.stdin.isatty():
            raise UserError("remote delete requires --yes in non-interactive mode.")
        typed = click.prompt(f"Type the version name '{version}' to confirm",
                             default="", show_default=False)
        if typed != version:
            click.echo("Name did not match. Aborted.")
            return

    try:
        backend.check_auth()
        with _spinner(f"Deleting '{version}' from '{backend.name}'…"):
            backend.delete_remote(version)
    except _explore.RemoteError as e:
        raise UserError(str(e))
    click.echo(f"✓ Deleted '{version}' from remote '{backend.name}'.")


@explore.command("delete")
@click.argument("version")
@click.option("--remote", "-r", default=None,
              help="Delete the PUBLISHED version from this remote instead of the local cache.")
@click.option("--yes", "-y", is_flag=True, help="Delete without confirmation.")
def explore_delete(version: str, remote: str | None, yes: bool):
    """Delete VERSION from the local cache, or (--remote) from a remote."""
    from . import explore as _explore
    from .explore import human_age, human_size

    if remote is not None:
        _remote_delete(version, remote, yes)
        return

    if version not in _explore.local_version_names():
        available = _explore.local_version_names()
        msg = f"version '{version}' not found in ~/.qrag."
        if available:
            msg += f"\nAvailable: {', '.join(available)}"
        raise UserError(msg)

    info = _explore.gather_version(version)
    content = "+".join(k for k, present in (("code", info.has_code), ("docs", info.has_docs)) if present)
    click.echo(f"About to delete '{version}':")
    click.echo(f"  {content}  ·  {human_size(info.size_bytes)}  ·  built {human_age(info.built_at)}")
    if info.active:
        click.echo("  (currently active — it will be deactivated)")

    if not yes:
        if not sys.stdin.isatty():
            raise UserError("deleting requires --yes in non-interactive mode.")
        if not click.confirm("Proceed?", default=False):
            click.echo("Aborted.")
            return

    was_active = _explore.delete_local(version)
    click.echo(f"✓ Deleted '{version}'" + (" and deactivated it." if was_active else "."))


def _push_all_remotes(version: str, dry_run: bool, force: bool) -> None:
    """Push VERSION to every configured remote, continue-on-failure."""
    from . import explore as _explore
    from .config import get_remotes

    if not get_remotes():
        raise UserError("no remotes configured. Add one with 'qrag explore add-remote'.")

    outcomes = _explore.push_all_remotes(version, force=force, dry_run=dry_run)
    icons = {"ok": "✓", "skipped": "·", "failed": "✗", "dry-run": "?"}
    click.echo(f"Push '{version}' → all remotes:")
    failed = []
    for o in outcomes:
        line = f"  {icons.get(o.status, '?')} {o.remote}: {o.status}"
        if o.detail:
            line += f" — {o.detail}"
        click.echo(line)
        if o.status == "failed":
            failed.append(o.remote)

    if failed:
        click.echo("\nRe-run the failed remotes individually:")
        for remote in failed:
            click.echo(f"  qrag explore push {version} --remote {remote}")
        raise _CleanExit(1)


@explore.command("push")
@click.argument("version")
@click.option("--remote", "-r", default=None,
              help="Target remote (default: the version's origin, else the default remote).")
@click.option("--all-remotes", is_flag=True, help="Push to every configured remote, continue-on-failure.")
@click.option("--dry-run", is_flag=True, help="Show what would be pushed without uploading.")
@click.option("--force", is_flag=True, help="Overwrite an existing remote release.")
def explore_push(version: str, remote: str | None, all_remotes: bool, dry_run: bool, force: bool):
    """Publish a local VERSION to a remote (or every remote with --all-remotes)."""
    from . import explore as _explore
    from .explore import human_size

    if version not in _explore.local_version_names():
        raise UserError(f"version '{version}' not found in ~/.qrag.")

    if all_remotes:
        _push_all_remotes(version, dry_run, force)
        return

    try:
        backend = _explore.resolve_push_backend(version, remote)
    except _explore.RemoteError as e:
        raise UserError(str(e))

    version_dir = CACHE_DIR / version
    files = [f for f in ("code.db", "docs.db", "config.json", "build-report.txt", "manifest.json")
             if (version_dir / f).exists()]
    click.echo(f"Push '{version}' → remote '{backend.name}' ({backend.type})")
    for fname in files:
        click.echo(f"  {fname}  ({human_size((version_dir / fname).stat().st_size)})")

    if dry_run:
        click.echo("(dry run — nothing uploaded)")
        return

    try:
        backend.check_auth()
    except _explore.RemoteError as e:
        raise UserError(str(e))

    with _spinner(f"Pushing '{version}' to '{backend.name}'…"):
        backend.push(version, version_dir, force=force)
    click.echo(f"✓ Pushed '{version}' to '{backend.name}'.")


@explore.command("add-remote")
@click.argument("name")
@click.argument("url")
@click.option("--type", "-t", "remote_type", default="github",
              help="Backend type (github, huggingface, jfrog, gitlfs).")
def explore_add_remote(name: str, url: str, remote_type: str):
    """Register a named remote NAME pointing at URL."""
    from . import explore as _explore
    from .config import add_remote, get_remote

    if remote_type not in _explore.backend_types():
        raise UserError(
            f"unknown remote type '{remote_type}'. "
            f"Known: {', '.join(_explore.backend_types())}."
        )
    if get_remote(name):
        click.echo(f"Remote '{name}' already exists — updating it.")
    add_remote(name, remote_type, url)
    click.echo(f"✓ Remote '{name}' → {remote_type}  {url}")


@explore.command("remove-remote")
@click.argument("name")
def explore_remove_remote(name: str):
    """Remove the named remote NAME."""
    from .config import remove_remote
    if remove_remote(name):
        click.echo(f"✓ Removed remote '{name}'.")
    else:
        raise UserError(f"no remote named '{name}'.")


@explore.command("list-remotes")
def explore_list_remotes():
    """List configured remotes."""
    from .config import default_remote, get_remotes

    remotes = get_remotes()
    if not remotes:
        click.echo("No remotes configured.")
        click.echo("Add one with:  qrag explore add-remote <name> --type github <url>")
        return

    dflt = default_remote()
    default_name = dflt[0] if dflt else None

    try:
        from rich.box import SIMPLE_HEAVY
        from rich.console import Console
        from rich.table import Table
    except ImportError:
        for name, cfg in remotes.items():
            flag = " (default)" if name == default_name else ""
            click.echo(f"{name:<16} {cfg.get('type', ''):<12} {cfg.get('url', '')}{flag}")
        return

    table = Table(title="qrag remotes", box=SIMPLE_HEAVY, title_justify="left")
    table.add_column("Name", style="bold cyan", no_wrap=True)
    table.add_column("Type")
    table.add_column("URL")
    table.add_column("Default", justify="center")
    for name, cfg in remotes.items():
        table.add_row(name, cfg.get("type", ""), cfg.get("url", ""),
                      "[green]●[/green]" if name == default_name else "")
    Console().print(table)


@explore.command("set-remote")
@click.argument("version")
@click.argument("remote")
def explore_set_remote(version: str, remote: str):
    """Reassign the origin REMOTE for a local VERSION."""
    from . import explore as _explore
    from .config import get_remote

    if version not in _explore.local_version_names():
        raise UserError(f"version '{version}' not found in ~/.qrag.")
    if not get_remote(remote):
        raise UserError(
            f"no remote named '{remote}'. "
            "Add it with 'qrag explore add-remote'."
        )
    _explore.set_origin_remote(version, remote)
    click.echo(f"✓ '{version}' origin set to '{remote}'.")


@explore.command("export")
@click.argument("version")
@click.option("--output", "-o", type=click.Path(), default=None,
              help="Output ZIP path (default: <cwd>/<version>.zip)")
def explore_export(version: str, output: str | None):
    """Package VERSION into a shareable ZIP file."""
    from .zip_distribution import export_version
    out = Path(output) if output else Path.cwd() / f"{version}.zip"
    export_version(version, out)


@explore.command("import")
@click.argument("zip_path", type=click.Path(exists=True))
@click.option("--version", "-v", "version_override", default=None,
              help="Override the version name on import")
@click.option("--yes", "-y", is_flag=True, help="Overwrite without confirmation")
def explore_import(zip_path: str, version_override: str | None, yes: bool):
    """Import a ZIP export and register it as an active database."""
    from .zip_distribution import import_version
    import_version(Path(zip_path), version_override, yes)


# ---------------------------------------------------------------------------
# LIVE — On-demand Live QRAG daemon & background PDF indexing
# ---------------------------------------------------------------------------


@cli.group("live")
def live():
    """Manage the on-demand Live QRAG daemon and background PDF jobs."""
    pass


@live.command("serve")
@click.option("--host", default="127.0.0.1", show_default=True,
              help="Bind address for local IPC server.")
@click.option("--port", type=int, default=0, show_default=True,
              help="TCP port to bind (0 chooses an ephemeral port).")
@click.option("--max-workers", type=int, default=None,
              help="Maximum concurrent background workers (default: min(2, max(1, cpu//2))).")
@click.option("--idle-timeout", type=float, default=300.0, show_default=True,
              help="Shut down cleanly after this many idle seconds (0 disables).")
def live_serve(host: str, port: int, max_workers: int | None, idle_timeout: float):
    """Run the local Live QRAG daemon foreground server."""
    from .live_daemon import LiveDaemon, LiveDaemonServer

    daemon = LiveDaemon(max_workers=max_workers, idle_timeout_s=idle_timeout)
    server = LiveDaemonServer(daemon, host=host, port=port)
    info = server.start()
    click.echo(
        f"Live QRAG daemon listening on {info.host}:{info.port} "
        f"(pid={info.pid}, max_workers={daemon.max_workers}, "
        f"idle_timeout={daemon.idle_timeout_s}s)"
    )
    server.serve_forever(install_signal_handlers=True)


@live.command("enqueue")
@click.argument("pdf_path", type=click.Path(exists=True, dir_okay=False))
@click.option("--sha256", default=None, help="Optional precomputed SHA-256 digest.")
@click.option("--page-count", type=int, default=0, help="Optional known page count.")
@click.option("--session-id", default=None, help="Optional caller session identifier.")
@click.option("--force", is_flag=True, help="Re-enqueue even if already completed.")
@click.option("--no-autostart", is_flag=True, help="Fail if daemon is not already running.")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
def live_enqueue(
    pdf_path: str,
    sha256: str | None,
    page_count: int,
    session_id: str | None,
    force: bool,
    no_autostart: bool,
    as_json: bool,
):
    """Enqueue a PDF for background indexing (deduplicated by path + sha256)."""
    from .live_daemon import DaemonClient, DaemonError, ensure_daemon_running

    try:
        if no_autostart:
            client = DaemonClient.from_lockfile()
            if client is None:
                raise UserError("Live QRAG daemon is not running.")
        else:
            client = ensure_daemon_running()
        result = client.submit(
            pdf_path,
            sha256=sha256,
            page_count=page_count,
            session_id=session_id,
            force=force,
        )
    except DaemonError as exc:
        raise UserError(str(exc)) from exc

    if as_json:
        click.echo(json.dumps(result, indent=2))
        return
    job = result["job"]
    dedup_note = " (deduplicated)" if result["deduplicated"] else ""
    click.echo(f"Job {job['job_id']}: {job['state']}{dedup_note} — {job['source_path']}")


@live.command("status")
@click.option("--job-id", default=None, help="Inspect a specific job ID.")
@click.option("--sha256", default=None, help="Inspect the latest job for this SHA-256.")
@click.option("--path", "source_path", default=None, help="Inspect the latest job for this file path.")
@click.option("--no-autostart", is_flag=True, help="Do not auto-start the daemon if stopped.")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
def live_status(
    job_id: str | None,
    sha256: str | None,
    source_path: str | None,
    no_autostart: bool,
    as_json: bool,
):
    """Show Live QRAG daemon status and optional job state."""
    from .live_daemon import DaemonClient, DaemonError, ensure_daemon_running

    try:
        if no_autostart:
            client = DaemonClient.from_lockfile()
            if client is None:
                if as_json:
                    click.echo(json.dumps({"running": False}, indent=2))
                else:
                    click.echo("Live QRAG daemon is not running.")
                return
            result = client.status(job_id=job_id, sha256=sha256, source_path=source_path)
        else:
            client = ensure_daemon_running()
            result = client.status(job_id=job_id, sha256=sha256, source_path=source_path)
    except DaemonError as exc:
        raise UserError(str(exc)) from exc

    if as_json:
        click.echo(json.dumps(result, indent=2))
        return
    d = result["daemon"]
    click.echo(
        f"Daemon pid={d['pid']} active={d['active_jobs']}/{d['max_workers']} "
        f"queued={d['queued_jobs']} running={d['running_jobs']} "
        f"completed={d['completed_jobs']} failed={d['failed_jobs']}"
    )
    job = result.get("job")
    if job is not None:
        click.echo(
            f"Job {job['job_id']}: {job['state']} "
            f"pages={job['pages_done']}/{job['page_count']} "
            f"sha256={job['sha256'][:12]}"
        )


@live.command("stop")
def live_stop():
    """Gracefully stop the running Live QRAG daemon."""
    from .live_daemon import stop_daemon

    stopped = stop_daemon()
    if stopped:
        click.echo("Live QRAG daemon stopped.")
    else:
        click.echo("Live QRAG daemon was not running.")


def _apply_system_certs() -> None:
    """Make Python use the OS certificate store (same as browsers, git, curl).

    truststore hooks into Python's ssl module so that all HTTPS clients
    (requests, httpx, urllib) trust whatever the OS already trusts —
    including corporate/proxy CAs installed by IT — without any user config.
    """
    try:
        import truststore
        truststore.inject_into_ssl()
    except ImportError:
        pass


def main() -> None:
    """Entry point wrapper — catches all exceptions and exits with a clean English message."""
    _apply_system_certs()
    log_path = _new_log_path()
    _save_log = False
    _exc: BaseException | None = None
    _exit_code = 0

    try:
        cli(standalone_mode=False)
    except click.ClickException as e:
        e.show()
        _exit_code = e.exit_code
    except _CleanExit as e:
        _exit_code = e.exit_code or 0
    except click.exceptions.Exit as e:
        _exit_code = e.exit_code or 0
        if _exit_code != 0:
            _save_log = True
    except (click.exceptions.Abort, KeyboardInterrupt):
        click.echo("\nInterrupted.", err=True)
        _exit_code = 130
    except SystemExit as e:
        _exit_code = e.code if e.code is not None else 0
        if _exit_code not in (None, 0):
            _save_log = True
    except BaseException as e:
        _save_log = True
        _exc = e
        _exit_code = 1
        click.echo(f"\nError: {e}", err=True)

    if _save_log:
        ok = _write_error_log(log_path, _exc)
        if ok:
            print(
                f"\n{'─' * 60}\n"
                f"Something went wrong. A log file has been saved:\n\n"
                f"  {log_path}\n\n"
                f"To report this issue:\n"
                f"  1. Open https://github.com/inegmdev/qrag/issues/new\n"
                f"  2. Describe what you were doing\n"
                f"  3. Attach the log file above (drag & drop into the issue)\n"
                f"{'─' * 60}",
                file=sys.stderr,
            )

    sys.exit(_exit_code)
