"""Unit and CLI tests for proportional CPU worker pool splitting (GH#27)."""
import pytest
from click.testing import CliRunner

import qrag.cli as commands
import qrag.embedder as embedder


class TestComputeWorkerSplit:
    """Direct tests for _compute_worker_split budget allocation."""

    @pytest.mark.parametrize("cpu_count", [1, 2, 4, 8, 16])
    def test_code_only_gets_full_budget(self, cpu_count):
        code_w, doc_w = commands._compute_worker_split(10, 0, cpu_count=cpu_count)
        assert (code_w, doc_w) == (cpu_count, 0)

    @pytest.mark.parametrize("cpu_count", [1, 2, 4, 8, 16])
    def test_docs_only_gets_full_budget(self, cpu_count):
        code_w, doc_w = commands._compute_worker_split(0, 10, cpu_count=cpu_count)
        assert (code_w, doc_w) == (0, cpu_count)

    def test_zero_files_returns_zero_workers(self):
        assert commands._compute_worker_split(0, 0, cpu_count=8) == (0, 0)

    @pytest.mark.parametrize(
        "code_files,doc_files,cpu_count,expected",
        [
            (10, 10, 8, (4, 4)),
            (75, 25, 8, (6, 2)),
            (25, 75, 8, (2, 6)),
            (1, 1, 2, (1, 1)),
            (1, 1, 3, (2, 1)),
            # Extreme ratios must clamp so code_workers + doc_workers == total
            (99, 1, 4, (3, 1)),
            (1, 99, 4, (1, 3)),
            (100, 1, 8, (7, 1)),
            (1, 100, 8, (1, 7)),
            (3, 1, 2, (1, 1)),
            (1, 3, 2, (1, 1)),
        ],
    )
    def test_dual_pool_proportional_split(self, code_files, doc_files, cpu_count, expected):
        result = commands._compute_worker_split(code_files, doc_files, cpu_count=cpu_count)
        assert result == expected
        assert result[0] >= 1 and result[1] >= 1
        assert sum(result) == cpu_count

    @pytest.mark.parametrize("total", range(2, 17))
    @pytest.mark.parametrize(
        "code_files,doc_files",
        [(1, 1), (1, 99), (99, 1), (3, 1), (1, 3), (7, 13), (500, 3)],
    )
    def test_dual_pool_sum_invariant_for_total_ge_2(self, total, code_files, doc_files):
        code_w, doc_w = commands._compute_worker_split(
            code_files, doc_files, cpu_count=total,
        )
        assert code_w >= 1
        assert doc_w >= 1
        assert code_w + doc_w == total

    def test_limit_cpu_caps_single_pool(self):
        assert commands._compute_worker_split(20, 0, limit_cpu=3, cpu_count=16) == (3, 0)
        assert commands._compute_worker_split(0, 20, limit_cpu=3, cpu_count=16) == (0, 3)

    def test_limit_cpu_caps_dual_pool(self):
        code_w, doc_w = commands._compute_worker_split(99, 1, limit_cpu=4, cpu_count=16)
        assert (code_w, doc_w) == (3, 1)
        assert code_w + doc_w == 4

    def test_total_one_single_pool(self):
        assert commands._compute_worker_split(5, 0, cpu_count=1) == (1, 0)
        assert commands._compute_worker_split(0, 5, cpu_count=1) == (0, 1)
        assert commands._compute_worker_split(5, 0, limit_cpu=1, cpu_count=8) == (1, 0)
        assert commands._compute_worker_split(0, 5, limit_cpu=1, cpu_count=8) == (0, 1)

    def test_total_one_dual_pool_gives_each_active_pool_one_worker(self):
        # Each active ProcessPoolExecutor requires max_workers >= 1.
        assert commands._compute_worker_split(5, 5, cpu_count=1) == (1, 1)
        assert commands._compute_worker_split(99, 1, limit_cpu=1, cpu_count=8) == (1, 1)
        assert commands._compute_worker_split(1, 99, limit_cpu=1, cpu_count=8) == (1, 1)

    def test_os_cpu_count_none_falls_back_to_one(self, monkeypatch):
        monkeypatch.setattr(commands.os, "cpu_count", lambda: None)
        assert commands._compute_worker_split(5, 0) == (1, 0)
        assert commands._compute_worker_split(0, 5) == (0, 1)
        assert commands._compute_worker_split(5, 5) == (1, 1)


def _setup_build_env(isolated_qrag, tmp_path, monkeypatch, code_count, doc_count, cpu_count):
    """Create dummy input files and stub out heavy build dependencies."""
    source = tmp_path / "input"
    source.mkdir()
    code_files = []
    for i in range(code_count):
        p = source / f"file_{i}.c"
        p.write_text(f"int fn_{i}(void) {{ return {i}; }}\n")
        code_files.append(p)
    doc_files = []
    for i in range(doc_count):
        p = source / f"doc_{i}.html"
        p.write_text(f"<p>doc {i}</p>\n")
        doc_files.append(p)

    commands.save_global({"active_versions": []})
    monkeypatch.setattr(commands, "_ensure_build_deps", lambda: None)
    monkeypatch.setattr(embedder, "resolve_device", lambda device: "cpu")
    monkeypatch.setattr(commands.os, "cpu_count", lambda: cpu_count)
    monkeypatch.setattr(
        commands, "_detect_input_type", lambda directory: (code_files, doc_files),
    )

    recorded: dict[str, int] = {}

    def fake_code_producer(files, workers, q, errors):
        recorded["code"] = workers
        for root, rel in files:
            q.put((commands._KIND_CODE, [], 0.0, root, rel, None))

    def fake_doc_producer(files, workers, q, errors):
        recorded["doc"] = workers
        for root, rel in files:
            q.put((commands._KIND_DOC, [], 0.0, root, rel, None))

    monkeypatch.setattr(commands, "_run_code_producer", fake_code_producer)
    monkeypatch.setattr(commands, "_run_doc_producer", fake_doc_producer)
    return source, recorded


class TestBuildCliWorkerSplit:
    """CLI integration tests verifying worker counts passed to producer pools."""

    def test_code_only_build_assigns_full_budget(self, isolated_qrag, tmp_path, monkeypatch):
        source, recorded = _setup_build_env(
            isolated_qrag, tmp_path, monkeypatch, code_count=4, doc_count=0, cpu_count=8,
        )
        result = CliRunner().invoke(
            commands.cli, ["--verbose", "build", "-i", str(source), "-o", "code-only"],
        )
        assert result.exit_code == 0, result.output
        assert recorded == {"code": 8}

    def test_docs_only_build_assigns_full_budget(self, isolated_qrag, tmp_path, monkeypatch):
        source, recorded = _setup_build_env(
            isolated_qrag, tmp_path, monkeypatch, code_count=0, doc_count=4, cpu_count=8,
        )
        result = CliRunner().invoke(
            commands.cli, ["--verbose", "build", "-i", str(source), "-o", "docs-only"],
        )
        assert result.exit_code == 0, result.output
        assert recorded == {"doc": 8}

    def test_dual_pool_build_splits_proportionally_without_oversubscription(
        self, isolated_qrag, tmp_path, monkeypatch,
    ):
        # 9 code + 1 doc on 4 cores: naive round(4 * 0.9) = 4 + max(1, 0) = 5 (bug).
        # Clamped split must be 3 + 1 == 4.
        source, recorded = _setup_build_env(
            isolated_qrag, tmp_path, monkeypatch, code_count=9, doc_count=1, cpu_count=4,
        )
        result = CliRunner().invoke(
            commands.cli, ["--verbose", "build", "-i", str(source), "-o", "dual-skew"],
        )
        assert result.exit_code == 0, result.output
        assert recorded == {"code": 3, "doc": 1}
        assert recorded["code"] + recorded["doc"] == 4

    def test_limit_cpu_caps_total_workers_in_dual_build(
        self, isolated_qrag, tmp_path, monkeypatch,
    ):
        source, recorded = _setup_build_env(
            isolated_qrag, tmp_path, monkeypatch, code_count=6, doc_count=2, cpu_count=16,
        )
        result = CliRunner().invoke(
            commands.cli,
            ["--verbose", "build", "-i", str(source), "-o", "capped", "--limit-cpu", "4"],
        )
        assert result.exit_code == 0, result.output
        assert recorded == {"code": 3, "doc": 1}
        assert recorded["code"] + recorded["doc"] == 4

    def test_limit_cpu_one_dual_build_uses_one_worker_per_pool(
        self, isolated_qrag, tmp_path, monkeypatch,
    ):
        source, recorded = _setup_build_env(
            isolated_qrag, tmp_path, monkeypatch, code_count=3, doc_count=2, cpu_count=8,
        )
        result = CliRunner().invoke(
            commands.cli,
            ["--verbose", "build", "-i", str(source), "-o", "single-cpu", "--limit-cpu", "1"],
        )
        assert result.exit_code == 0, result.output
        assert recorded == {"code": 1, "doc": 1}

    @pytest.mark.parametrize("bad_limit", ["0", "-2"])
    def test_limit_cpu_non_positive_rejected(
        self, isolated_qrag, tmp_path, monkeypatch, bad_limit,
    ):
        source, recorded = _setup_build_env(
            isolated_qrag, tmp_path, monkeypatch, code_count=2, doc_count=0, cpu_count=8,
        )
        result = CliRunner().invoke(
            commands.cli,
            ["build", "-i", str(source), "-o", "bad-limit", "--limit-cpu", bad_limit],
        )
        assert result.exit_code == 1
        assert "must be at least 1" in result.output
        assert recorded == {}

    def test_limit_cpu_exceeding_cores_rejected(self, isolated_qrag, tmp_path, monkeypatch):
        source, recorded = _setup_build_env(
            isolated_qrag, tmp_path, monkeypatch, code_count=2, doc_count=0, cpu_count=4,
        )
        result = CliRunner().invoke(
            commands.cli,
            ["build", "-i", str(source), "-o", "too-many", "--limit-cpu", "8"],
        )
        assert result.exit_code == 1
        assert "exceeds available cores" in result.output
        assert recorded == {}
