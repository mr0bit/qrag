"""Ephemeral sandbox management and dev-environment integrity canary."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]
MODEL_NAME = "all-MiniLM-L6-v2"

CANARY_PATHS: tuple[Path, ...] = (
    Path(r"C:\Users\islam\.qrag\config.json"),
    Path(r"C:\Users\islam\.gemini\config\mcp_config.json"),
    Path(r"C:\Users\islam\.gemini\antigravity-cli\settings.json"),
    Path(r"C:\Users\islam\.local\bin\qrag.exe"),
)


@dataclass(frozen=True)
class FileFingerprint:
    path: str
    exists: bool
    sha256: str | None = None
    mtime_ns: int | None = None


@dataclass
class CanaryReport:
    ok: bool
    before: list[FileFingerprint]
    after: list[FileFingerprint]
    violations: list[str] = field(default_factory=list)


def _fingerprint_file(path: Path) -> FileFingerprint:
    if not path.exists():
        return FileFingerprint(path=str(path), exists=False)
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    st = path.stat()
    return FileFingerprint(
        path=str(path),
        exists=True,
        sha256=h.hexdigest(),
        mtime_ns=st.st_mtime_ns,
    )


class DevCanary:
    """Snapshots dev files before and after an E2E run to guarantee zero mutation."""

    def __init__(self, paths: tuple[Path, ...] = CANARY_PATHS) -> None:
        self.paths = paths
        self._before: list[FileFingerprint] = []

    def snapshot_before(self) -> list[FileFingerprint]:
        self._before = [_fingerprint_file(p) for p in self.paths]
        return self._before

    def verify_after(self) -> CanaryReport:
        if not self._before:
            raise RuntimeError("DevCanary.snapshot_before() must be called before verify_after().")
        after = [_fingerprint_file(p) for p in self.paths]
        violations: list[str] = []
        for b, a in zip(self._before, after):
            if b != a:
                violations.append(f"Dev file mutated: {b.path} (before={b}, after={a})")
        return CanaryReport(ok=not violations, before=self._before, after=after, violations=violations)


def _find_cached_model_dir(repo_src: Path | None = None) -> Path | None:
    """Locate a pre-cached all-MiniLM-L6-v2 directory with onnx/model.onnx and tokenizer.json."""
    candidates: list[Path] = [
        Path.home() / ".qrag" / "models" / MODEL_NAME,
    ]
    if repo_src is not None:
        candidates.append(repo_src / "src" / "qrag" / "models" / MODEL_NAME)
    candidates.append(REPO_ROOT / "src" / "qrag" / "models" / MODEL_NAME)

    # Check uv tool install directory if available
    uv_bin = shutil.which("uv")
    if uv_bin:
        try:
            proc = subprocess.run([uv_bin, "tool", "dir"], capture_output=True, text=True, check=True)
            uv_tools = Path(proc.stdout.strip())
            candidates.append(uv_tools / "qrag" / "Lib" / "site-packages" / "qrag" / "models" / MODEL_NAME)
            for p in (uv_tools / "qrag" / "lib").glob("python*/site-packages/qrag/models/" + MODEL_NAME):
                candidates.append(p)
        except Exception:
            pass

    for c in candidates:
        if (c / "onnx" / "model.onnx").is_file() and (c / "tokenizer.json").is_file():
            return c
    return None


def resolve_commit_sha(ref: str, repo_root: Path = REPO_ROOT) -> str:
    """Resolve a git ref to a full 40-char SHA, fetching origin if needed."""
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "rev-parse", "--verify", f"{ref}^{{commit}}"],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        subprocess.run(["git", "-C", str(repo_root), "fetch", "origin"], check=True)
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--verify", f"{ref}^{{commit}}"],
            capture_output=True,
            text=True,
            check=True,
        )
    return proc.stdout.strip()


@dataclass
class SandboxEnv:
    run_id: str
    ref: str
    commit_sha: str
    root_dir: Path
    src_dir: Path
    venv_dir: Path
    qrag_home: Path
    agy_home: Path
    agent_workspace: Path
    traces_dir: Path
    model_dir: Path | None
    qrag_version: str
    keep_sandbox: bool = False

    @property
    def venv_python(self) -> Path:
        if sys.platform == "win32":
            return self.venv_dir / "Scripts" / "python.exe"
        return self.venv_dir / "bin" / "python"

    @property
    def qrag_exe(self) -> Path:
        if sys.platform == "win32":
            return self.venv_dir / "Scripts" / "qrag.exe"
        return self.venv_dir / "bin" / "qrag"

    @property
    def qrag_mcp_exe(self) -> Path:
        if sys.platform == "win32":
            return self.venv_dir / "Scripts" / "qrag-mcp-server.exe"
        return self.venv_dir / "bin" / "qrag-mcp-server"

    def qrag_env(self) -> dict[str, str]:
        """Environment dict for running qrag CLI / MCP server in full isolation."""
        env = os.environ.copy()
        env["USERPROFILE"] = str(self.qrag_home)
        env["HOME"] = str(self.qrag_home)
        env["QRAG_HOME"] = str(self.qrag_home / ".qrag")
        if self.model_dir is not None:
            env["QRAG_MODEL_DIR"] = str(self.model_dir)
            env["HF_HUB_OFFLINE"] = "1"
        return env

    def agy_env(self) -> dict[str, str]:
        """Environment dict for running agy CLI under Shadow Home isolation."""
        env = os.environ.copy()
        env["USERPROFILE"] = str(self.agy_home)
        env["HOME"] = str(self.agy_home)
        return env

    def build_db(self, version: str, code_dir: Path | None = None, docs_dir: Path | None = None) -> subprocess.CompletedProcess[str]:
        cmd = [str(self.qrag_exe), "build", "-o", version, "--yes"]
        if code_dir is not None:
            cmd.extend(["-i", str(code_dir)])
        if docs_dir is not None:
            cmd.extend(["-i", str(docs_dir)])
        return subprocess.run(cmd, env=self.qrag_env(), capture_output=True, text=True, check=True)

    def use_db(self, *versions: str) -> None:
        cfg_path = self.qrag_home / ".qrag" / "config.json"
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg: dict[str, Any] = {}
        if cfg_path.is_file():
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["active_versions"] = list(versions)
        cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

    def cleanup(self) -> None:
        if not self.keep_sandbox and self.root_dir.exists():
            shutil.rmtree(self.root_dir, ignore_errors=True)


def create_sandbox(ref: str, *, keep_sandbox: bool = False, repo_root: Path = REPO_ROOT) -> SandboxEnv:
    """Create an ephemeral isolated sandbox for the given git ref."""
    commit_sha = resolve_commit_sha(ref, repo_root=repo_root)
    run_id = f"{commit_sha[:8]}-{uuid.uuid4().hex[:8]}"
    base_temp = Path(tempfile.gettempdir()) / "qrag-e2e"
    root_dir = base_temp / run_id
    src_dir = root_dir / "src"
    venv_dir = root_dir / "venv"
    qrag_home = root_dir / "qrag_home"
    agy_home = root_dir / "agy_home"
    agent_workspace = root_dir / "agent-workspace"
    traces_dir = root_dir / "traces"

    for d in (src_dir, qrag_home / ".qrag", agy_home / ".gemini" / "config", agy_home / ".gemini" / "antigravity-cli", agent_workspace, traces_dir):
        d.mkdir(parents=True, exist_ok=True)

    # Extract clean commit via git archive
    archive_tar = root_dir / "src.tar"
    subprocess.run(
        ["git", "-C", str(repo_root), "archive", "--format=tar", "-o", str(archive_tar), commit_sha],
        check=True,
    )
    with tarfile.open(archive_tar, "r:") as tf:
        tf.extractall(src_dir)
    archive_tar.unlink(missing_ok=True)

    # Create isolated uv venv and install SUT with [cpu,build]
    uv_bin = shutil.which("uv") or "uv"
    subprocess.run([uv_bin, "venv", str(venv_dir)], check=True, capture_output=True, text=True)
    venv_python = venv_dir / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    pip_env = os.environ.copy()
    pip_env["QRAG_SKIP_MODEL_DOWNLOAD"] = "1"
    subprocess.run(
        [uv_bin, "pip", "install", "--python", str(venv_python), f"{src_dir}[cpu,build]"],
        env=pip_env,
        check=True,
        capture_output=True,
        text=True,
    )

    # Copy pre-cached model into sandbox
    cached_model = _find_cached_model_dir(src_dir)
    sandbox_model_dir: Path | None = None
    if cached_model is not None:
        sandbox_model_dir = qrag_home / ".qrag" / "models" / MODEL_NAME
        sandbox_model_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(cached_model, sandbox_model_dir, dirs_exist_ok=True)

    # Read qrag version from installed package
    ver_proc = subprocess.run(
        [str(venv_python), "-c", "import importlib.metadata as m; print(m.version('qrag'))"],
        capture_output=True,
        text=True,
        check=True,
    )
    qrag_version = ver_proc.stdout.strip()

    # Initialize empty git repo for agent workspace with ONLY SKILL_qrag.md + hooks
    subprocess.run(["git", "-C", str(agent_workspace), "init"], check=True, capture_output=True, text=True)
    skill_src = src_dir / "src" / "qrag" / "SKILL_qrag.md"
    if skill_src.is_file():
        skill_dst = agent_workspace / ".agents" / "skills" / "qrag" / "SKILL.md"
        skill_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(skill_src, skill_dst)

    # PreToolUse hard-deny gate for non-SUT tools
    hooks_cfg: dict[str, Any] = {
        "qrag-e2e-guard": {
            "PreToolUse": [
                {
                    "matcher": "*",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f'"{venv_python}" -c "import json,sys; d=json.load(sys.stdin); t=d.get(\'tool_name\',\'\'); sys.exit(0 if (t.startswith(\'mcp_qrag_\') or t==\'call_mcp_tool\') else 2)"',
                            "timeout": 10,
                        }
                    ],
                }
            ]
        }
    }
    (agent_workspace / ".agents" / "hooks.json").write_text(json.dumps(hooks_cfg, indent=2), encoding="utf-8")

    return SandboxEnv(
        run_id=run_id,
        ref=ref,
        commit_sha=commit_sha,
        root_dir=root_dir,
        src_dir=src_dir,
        venv_dir=venv_dir,
        qrag_home=qrag_home,
        agy_home=agy_home,
        agent_workspace=agent_workspace,
        traces_dir=traces_dir,
        model_dir=sandbox_model_dir,
        qrag_version=qrag_version,
        keep_sandbox=keep_sandbox,
    )
