"""Process collector - PID, process name, CPU, memory, threads.

Design decisions:
- PID 0 (System Idle Process on Windows) is excluded: it represents unused CPU
  cycles and is not an application process.  Displaying it as a top consumer is
  misleading.
- PID 4 (Windows System process) is retained but flagged as a protected
  operating-system process.  It may legitimately appear in resource rankings
  and must never be a candidate for remote termination.
- Raw psutil cpu_percent values can exceed 100 % on multi-core systems because
  they measure aggregate time across all logical CPUs.  We normalise by the
  logical CPU count so that values are comparable to Windows Task Manager.
- The first psutil cpu_percent sample after process_iter is called returns 0.0
  for all processes because there is no previous measurement interval.  We
  discard first-sample zeros and collect a second sample after a short interval
  to get a valid measurement.
"""

import logging
import time
from typing import Any

import psutil

from .base import BaseCollector

# Windows-specific pseudo-process and protected-process PIDs.
_EXCLUDED_PIDS: frozenset[int] = frozenset({0})       # System Idle Process
_PROTECTED_PIDS: frozenset[int] = frozenset({4})      # Windows System kernel process

# Windows-specific pseudo-process names (lowercase for case-insensitive match).
_EXCLUDED_NAMES: frozenset[str] = frozenset({"system idle process"})

# Short interval (seconds) used for the second cpu_percent measurement.
# Must be small enough to complete within the collector scheduling window but
# long enough to give a meaningful sample.  0.1 s is the same interval the CPU
# collector uses for psutil.cpu_percent(interval=0.1).
_CPU_SAMPLE_INTERVAL: float = 0.1


class ProcessMetric:
    """Backward-compatibility stub kept so that existing imports don't break.

    The process collector now returns plain dicts instead of ProcessMetric
    instances, but external code that imports ProcessMetric from this module
    or from agent_v2.collectors.__init__ must continue to work.
    """

    def __init__(
        self,
        metric_id: str,
        value: float | None,
        unit: str,
        timestamp: int,
        host_id: str,
    ) -> None:
        self.metric_id = metric_id
        self.value = value
        self.unit = unit
        self.timestamp = timestamp
        self.host_id = host_id

    def dict(self) -> dict[str, Any]:
        return {
            "metric_id": self.metric_id,
            "value": self.value,
            "unit": self.unit,
            "timestamp": self.timestamp,
            "host_id": self.host_id,
        }


class ProcessCollector(BaseCollector):
    """Collect snapshot of top N processes by normalised CPU usage.

    CPU percentages returned by this collector are normalised by the logical
    CPU count of the host so that values match Windows Task Manager semantics
    (0–100 % of total host CPU capacity).
    """

    UNIT_PERCENT = "percent"
    UNIT_BYTES = "bytes"
    UNIT_COUNT = "count"

    def __init__(self, agent_id: str = "pc-dev-01", logger: logging.Logger = None) -> None:
        super().__init__(agent_id, logger)
        self.top_n = 10

    def set_top_n(self, n: int) -> None:
        self.top_n = n

    @staticmethod
    def _logical_cpu_count() -> int:
        """Return logical CPU count, falling back to 1 on error."""
        try:
            count = psutil.cpu_count(logical=True)
            return count if count and count > 0 else 1
        except Exception:
            return 1

    @staticmethod
    def _is_excluded(pid: int, name: str) -> bool:
        """Return True if the process should be excluded from snapshots."""
        if pid in _EXCLUDED_PIDS:
            return True
        if name.lower() in _EXCLUDED_NAMES:
            return True
        return False

    @staticmethod
    def _is_protected(pid: int) -> bool:
        """Return True for protected OS processes that must never be terminated."""
        return pid in _PROTECTED_PIDS

    def collect(self) -> list[dict[str, Any]]:
        """Collect snapshot of top processes.  Never raises.

        Strategy:
        1. First pass: call process_iter to prime the cpu_percent interval
           counter.  This first call always returns 0.0 for all processes —
           discard those values.
        2. Sleep for a short interval.
        3. Second pass: call cpu_percent(interval=None) on each Process object
           from the first pass.  This returns the CPU usage measured over the
           sleep interval.
        4. Normalise by logical CPU count.
        5. Exclude PID 0 / System Idle Process.
        6. Sort by normalised CPU (descending) and take top_n.
        """
        snapshots: list[dict[str, Any]] = []
        timestamp = int(time.time() * 1000)
        cpu_count = self._logical_cpu_count()

        try:
            # -- First pass: prime the per-process CPU interval counters -------
            primed: list[tuple[psutil.Process, dict]] = []
            for proc in psutil.process_iter(
                ["pid", "name", "memory_info", "num_threads", "create_time"]
            ):
                try:
                    info = proc.info
                    pid = info.get("pid")
                    name = info.get("name") or "unknown"

                    # Exclude pseudo-processes before expensive sampling.
                    if pid is None or self._is_excluded(pid, name):
                        continue

                    # Prime the interval counter; first value is always 0.0.
                    proc.cpu_percent(interval=None)
                    primed.append((proc, info))
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    continue

            # -- Wait for a short interval so the second sample is meaningful --
            time.sleep(_CPU_SAMPLE_INTERVAL)

            # -- Second pass: collect real CPU measurements ---------------------
            processes: list[dict] = []
            for proc, info in primed:
                try:
                    raw_cpu = proc.cpu_percent(interval=None)
                    # Normalise: convert from "sum across all cores" to
                    # "fraction of total host CPU capacity" (0–100 %).
                    normalised_cpu = raw_cpu / cpu_count

                    pid = info.get("pid")
                    name = info.get("name") or "unknown"
                    mem_info = info.get("memory_info")
                    mem_bytes = mem_info.rss if mem_info else 0
                    threads = info.get("num_threads") or 0
                    create_time = info.get("create_time") or 0

                    processes.append({
                        "pid": pid,
                        "name": name,
                        "cpu_pct": normalised_cpu,
                        "mem_bytes": mem_bytes,
                        "threads": threads,
                        "start_time": int(create_time * 1000),
                        "protected": self._is_protected(pid),
                    })
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    continue

            # -- Sort by normalised CPU descending, then by memory -------------
            processes.sort(
                key=lambda p: (p.get("cpu_pct") or 0, p.get("mem_bytes") or 0),
                reverse=True,
            )
            top = processes[: self.top_n]

            for proc in top:
                snapshots.append({
                    "host_id": self.agent_id,
                    "pid": proc["pid"],
                    "name": proc["name"],
                    "cpu_pct": round(proc["cpu_pct"], 2),
                    "mem_bytes": proc["mem_bytes"],
                    "threads": proc["threads"],
                    "start_time": proc["start_time"],
                    "timestamp": timestamp,
                    # cmdline is omitted: expensive to collect under access restrictions
                })
        except Exception as exc:
            self._log_error(exc, "process.collect")

        return snapshots
