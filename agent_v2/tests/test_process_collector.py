"""Windows process collector tests: Issue 1.5 corrections.

Tests cover:
1.  PID 0 is excluded.
2.  System Idle Process is excluded.
3.  PID 4 remains identifiable as the protected System process.
4.  PID 4 is marked non-terminable (protected flag).
5.  Raw process CPU is normalised by logical CPU count.
6.  A multicore process can have raw CPU above 100 %.
7.  Normalised CPU uses the expected Task Manager-style percentage.
8.  Zero/unknown logical CPU count safely falls back to 1.
9.  Process exit during collection is handled.
10. The first meaningless CPU sample is ignored.
11. Process ordering uses normalised CPU.
12. No existing CPU total/core metric calculations are changed.

All tests use synthetic fixtures.  No real database is touched.
"""

from __future__ import annotations

import sys
import os
import time
from typing import Any
from unittest.mock import MagicMock, patch, PropertyMock

import pytest
import psutil

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agent_v2.collectors.processes import (
    ProcessCollector,
    _EXCLUDED_PIDS,
    _EXCLUDED_NAMES,
    _PROTECTED_PIDS,
)


# ---------------------------------------------------------------------------
# Helpers — synthetic process factories
# ---------------------------------------------------------------------------

def _make_proc_info(
    pid: int,
    name: str,
    mem_rss: int = 10 * 1024 * 1024,
    num_threads: int = 4,
    create_time: float = 0.0,
) -> dict:
    mem = MagicMock()
    mem.rss = mem_rss
    return {
        "pid": pid,
        "name": name,
        "memory_info": mem,
        "num_threads": num_threads,
        "create_time": create_time,
    }


def _make_mock_proc(
    pid: int,
    name: str,
    first_cpu: float = 0.0,
    second_cpu: float = 10.0,
    mem_rss: int = 10 * 1024 * 1024,
    num_threads: int = 4,
    create_time: float = 1_700_000_000.0,
    raise_on_second: type | None = None,
) -> MagicMock:
    """Return a mock psutil.Process whose cpu_percent returns first_cpu then second_cpu."""
    proc = MagicMock(spec=psutil.Process)
    proc.info = _make_proc_info(pid, name, mem_rss, num_threads, create_time)
    # First call (priming) returns first_cpu; second call returns second_cpu.
    if raise_on_second:
        proc.cpu_percent.side_effect = [first_cpu, raise_on_second("gone")]
    else:
        proc.cpu_percent.side_effect = [first_cpu, second_cpu]
    return proc


# ---------------------------------------------------------------------------
# 1-2. PID 0 and System Idle Process exclusion
# ---------------------------------------------------------------------------

class TestExclusionConstants:
    def test_pid_0_in_excluded_pids(self):
        assert 0 in _EXCLUDED_PIDS

    def test_system_idle_process_in_excluded_names(self):
        assert "system idle process" in _EXCLUDED_NAMES

    def test_pid_4_not_in_excluded_pids(self):
        """PID 4 (System) must NOT be excluded from collection."""
        assert 4 not in _EXCLUDED_PIDS

    def test_is_excluded_pid_0(self):
        assert ProcessCollector._is_excluded(0, "System Idle Process")

    def test_is_excluded_name_case_insensitive(self):
        assert ProcessCollector._is_excluded(0, "SYSTEM IDLE PROCESS")
        assert ProcessCollector._is_excluded(99, "system idle process")

    def test_pid_4_not_excluded(self):
        assert not ProcessCollector._is_excluded(4, "System")

    def test_ordinary_process_not_excluded(self):
        assert not ProcessCollector._is_excluded(1234, "chrome.exe")


# ---------------------------------------------------------------------------
# 3-4. PID 4 is a protected process
# ---------------------------------------------------------------------------

class TestProtectedProcess:
    def test_pid_4_in_protected_pids(self):
        assert 4 in _PROTECTED_PIDS

    def test_is_protected_pid_4(self):
        assert ProcessCollector._is_protected(4)

    def test_ordinary_process_not_protected(self):
        assert not ProcessCollector._is_protected(1234)

    def test_pid_0_not_in_protected_pids(self):
        """PID 0 is excluded, not protected (different categories)."""
        assert 0 not in _PROTECTED_PIDS


# ---------------------------------------------------------------------------
# 5-7. CPU normalisation
# ---------------------------------------------------------------------------

class TestCpuNormalisation:

    def test_normalised_cpu_divides_by_cpu_count(self):
        """Raw 200 % on a 4-core machine normalises to 50 %."""
        raw_cpu = 200.0
        cpu_count = 4
        expected = 50.0
        result = raw_cpu / cpu_count
        assert abs(result - expected) < 0.01

    def test_multicore_raw_above_100(self):
        """Raw CPU above 100 % is valid for a multithreaded process."""
        raw_cpu = 227.6
        cpu_count = 4
        normalised = raw_cpu / cpu_count
        assert normalised < 100.0
        assert normalised > 0.0
        assert abs(normalised - 56.9) < 0.1

    def test_single_cpu_normalised_equals_raw(self):
        """On a single-core system, normalised == raw."""
        raw_cpu = 45.0
        cpu_count = 1
        assert raw_cpu / cpu_count == raw_cpu

    def test_logical_cpu_count_fallback(self):
        """_logical_cpu_count returns 1 when psutil raises."""
        with patch("psutil.cpu_count", side_effect=Exception("no cpu")):
            assert ProcessCollector._logical_cpu_count() == 1

    def test_logical_cpu_count_fallback_zero(self):
        """_logical_cpu_count returns 1 when psutil returns 0."""
        with patch("psutil.cpu_count", return_value=0):
            assert ProcessCollector._logical_cpu_count() == 1

    def test_logical_cpu_count_fallback_none(self):
        """_logical_cpu_count returns 1 when psutil returns None."""
        with patch("psutil.cpu_count", return_value=None):
            assert ProcessCollector._logical_cpu_count() == 1

    def test_logical_cpu_count_normal(self):
        """_logical_cpu_count returns the actual count when available."""
        with patch("psutil.cpu_count", return_value=8):
            assert ProcessCollector._logical_cpu_count() == 8


# ---------------------------------------------------------------------------
# Full collect() integration with mocked psutil
# ---------------------------------------------------------------------------

def _run_collect_with_procs(procs: list[MagicMock], cpu_count: int = 4) -> list[dict]:
    """Run ProcessCollector.collect() with injected mock processes."""
    collector = ProcessCollector(agent_id="test-agent")

    with patch("agent_v2.collectors.processes.psutil.process_iter", return_value=procs), \
         patch("agent_v2.collectors.processes.psutil.cpu_count", return_value=cpu_count), \
         patch("agent_v2.collectors.processes.time.sleep"):
        return collector.collect()


class TestCollectExcludesPid0:

    def test_pid_0_absent_from_snapshots(self):
        """PID 0 must not appear in the returned snapshots."""
        procs = [
            _make_mock_proc(pid=0, name="System Idle Process", second_cpu=800.0),
            _make_mock_proc(pid=4, name="System", second_cpu=40.0),
            _make_mock_proc(pid=1234, name="chrome.exe", second_cpu=80.0),
        ]
        snapshots = _run_collect_with_procs(procs, cpu_count=4)
        pids = [s["pid"] for s in snapshots]
        assert 0 not in pids, f"PID 0 must not appear; got pids={pids}"

    def test_pid_4_present_in_snapshots(self):
        """PID 4 (System) is not excluded and must appear if it's in top N."""
        procs = [
            _make_mock_proc(pid=0, name="System Idle Process", second_cpu=800.0),
            _make_mock_proc(pid=4, name="System", second_cpu=40.0),
            _make_mock_proc(pid=1234, name="chrome.exe", second_cpu=80.0),
        ]
        snapshots = _run_collect_with_procs(procs, cpu_count=4)
        pids = [s["pid"] for s in snapshots]
        assert 4 in pids, "PID 4 (System) must be present in snapshots"

    def test_system_idle_excluded_by_name(self):
        """System Idle Process excluded even with a non-zero PID (hypothetical)."""
        procs = [
            _make_mock_proc(pid=99, name="System Idle Process", second_cpu=400.0),
            _make_mock_proc(pid=1234, name="app.exe", second_cpu=50.0),
        ]
        snapshots = _run_collect_with_procs(procs, cpu_count=4)
        pids = [s["pid"] for s in snapshots]
        assert 99 not in pids


class TestCpuNormalisationInCollect:

    def test_cpu_is_normalised_by_cpu_count(self):
        """cpu_pct in snapshots is normalised (raw / cpu_count)."""
        raw_cpu = 200.0
        cpu_count = 4
        expected_normalised = raw_cpu / cpu_count  # 50.0

        procs = [
            _make_mock_proc(pid=100, name="worker.exe", second_cpu=raw_cpu),
        ]
        snapshots = _run_collect_with_procs(procs, cpu_count=cpu_count)
        assert len(snapshots) == 1
        assert abs(snapshots[0]["cpu_pct"] - expected_normalised) < 0.1

    def test_normalised_cpu_matches_task_manager_style(self):
        """227.6 % raw on 4 cores -> 56.9 % normalised."""
        procs = [
            _make_mock_proc(pid=42, name="app.exe", second_cpu=227.6),
        ]
        snapshots = _run_collect_with_procs(procs, cpu_count=4)
        assert len(snapshots) == 1
        assert abs(snapshots[0]["cpu_pct"] - 56.9) < 0.5

    def test_cpu_count_1_passthrough(self):
        """On a single-core machine, cpu_pct == raw cpu_percent."""
        procs = [
            _make_mock_proc(pid=42, name="app.exe", second_cpu=45.0),
        ]
        snapshots = _run_collect_with_procs(procs, cpu_count=1)
        assert len(snapshots) == 1
        assert abs(snapshots[0]["cpu_pct"] - 45.0) < 0.5


class TestProcessSorting:

    def test_sorted_by_normalised_cpu_descending(self):
        """Processes are sorted by normalised CPU, highest first."""
        procs = [
            _make_mock_proc(pid=1, name="low.exe", second_cpu=10.0),
            _make_mock_proc(pid=2, name="high.exe", second_cpu=80.0),
            _make_mock_proc(pid=3, name="mid.exe", second_cpu=40.0),
        ]
        snapshots = _run_collect_with_procs(procs, cpu_count=1)
        assert len(snapshots) == 3
        assert snapshots[0]["pid"] == 2  # highest CPU first
        assert snapshots[1]["pid"] == 3
        assert snapshots[2]["pid"] == 1


# ---------------------------------------------------------------------------
# 9. Process exit during collection is handled
# ---------------------------------------------------------------------------

class TestProcessExitHandling:

    def test_process_exits_during_second_sample(self):
        """NoSuchProcess during second cpu_percent call is silently skipped."""
        procs = [
            _make_mock_proc(pid=100, name="stable.exe", second_cpu=50.0),
            _make_mock_proc(
                pid=200, name="dying.exe",
                raise_on_second=psutil.NoSuchProcess,
            ),
        ]
        snapshots = _run_collect_with_procs(procs, cpu_count=1)
        # Only the stable process should appear.
        pids = [s["pid"] for s in snapshots]
        assert 100 in pids
        assert 200 not in pids

    def test_access_denied_during_second_sample(self):
        """AccessDenied during second cpu_percent call is silently skipped."""
        procs = [
            _make_mock_proc(pid=100, name="normal.exe", second_cpu=50.0),
            _make_mock_proc(
                pid=300, name="protected.exe",
                raise_on_second=psutil.AccessDenied,
            ),
        ]
        snapshots = _run_collect_with_procs(procs, cpu_count=1)
        pids = [s["pid"] for s in snapshots]
        assert 100 in pids
        assert 300 not in pids

    def test_access_denied_during_first_pass_skipped(self):
        """AccessDenied raised from proc.info during first pass is silently skipped."""
        # Simulate a process that raises AccessDenied when its .info is accessed.
        bad_proc = MagicMock(spec=psutil.Process)
        bad_proc.info = _make_proc_info(999, "system.exe")
        bad_proc.cpu_percent.side_effect = psutil.AccessDenied(999)

        good_proc = _make_mock_proc(pid=100, name="app.exe", second_cpu=30.0)

        procs = [bad_proc, good_proc]
        snapshots = _run_collect_with_procs(procs, cpu_count=1)
        pids = [s["pid"] for s in snapshots]
        assert 100 in pids
        assert 999 not in pids

    def test_no_such_process_during_first_pass_skipped(self):
        """NoSuchProcess from process_iter during first pass is silently skipped."""
        bad_proc = MagicMock(spec=psutil.Process)
        type(bad_proc).info = PropertyMock(
            side_effect=psutil.NoSuchProcess(pid=888)
        )
        good_proc = _make_mock_proc(pid=100, name="app.exe", second_cpu=30.0)

        procs = [bad_proc, good_proc]
        snapshots = _run_collect_with_procs(procs, cpu_count=1)
        pids = [s["pid"] for s in snapshots]
        assert 100 in pids
        assert 888 not in pids


# ---------------------------------------------------------------------------
# 10. First meaningless CPU sample is ignored
# ---------------------------------------------------------------------------

class TestFirstSampleIgnored:

    def test_first_cpu_percent_zero_not_used(self):
        """The collector uses the second cpu_percent measurement, not the first 0.0."""
        procs = [
            _make_mock_proc(pid=42, name="app.exe", first_cpu=0.0, second_cpu=55.0),
        ]
        snapshots = _run_collect_with_procs(procs, cpu_count=1)
        assert len(snapshots) == 1
        # cpu_pct must be the second measurement, not 0.0.
        assert snapshots[0]["cpu_pct"] > 0.0
        assert abs(snapshots[0]["cpu_pct"] - 55.0) < 0.5

    def test_first_pass_primes_cpu_percent_with_no_interval(self):
        """cpu_percent(interval=None) is called twice per process."""
        procs = [
            _make_mock_proc(pid=42, name="app.exe", first_cpu=0.0, second_cpu=55.0),
        ]
        snapshots = _run_collect_with_procs(procs, cpu_count=1)
        # Verify cpu_percent was called twice on the proc.
        proc = procs[0]
        assert proc.cpu_percent.call_count == 2
        # Both calls must use interval=None.
        for call in proc.cpu_percent.call_args_list:
            assert call == ((), {"interval": None}) or call.kwargs.get("interval") is None


# ---------------------------------------------------------------------------
# 12. No existing CPU total/core metric calculations are changed
# ---------------------------------------------------------------------------

class TestCpuCollectorUnchanged:

    def test_cpu_total_uses_host_level_percent(self):
        """CPUCollector.collect() still uses psutil.cpu_percent(interval=0.1) for host total."""
        from agent_v2.collectors.cpu import CPUCollector

        with patch("psutil.cpu_percent", return_value=42.0) as mock_cpu, \
             patch("psutil.cpu_count", return_value=4):
            collector = CPUCollector(agent_id="test")
            points = collector.collect()

        total_points = [p for p in points if p["metric_id"] == "cpu.total"]
        assert len(total_points) >= 1
        assert total_points[0]["value"] == 42.0

    def test_cpu_total_not_divided_by_cpu_count(self):
        """Host-level cpu.total is NOT normalised (it is already a host-level pct)."""
        from agent_v2.collectors.cpu import CPUCollector

        with patch("psutil.cpu_percent", return_value=80.0), \
             patch("psutil.cpu_count", return_value=4):
            collector = CPUCollector(agent_id="test")
            points = collector.collect()

        total_points = [p for p in points if p["metric_id"] == "cpu.total"]
        # cpu.total must NOT be 80/4 = 20; it must stay as 80.
        assert total_points[0]["value"] == 80.0
