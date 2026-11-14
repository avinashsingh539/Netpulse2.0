"""Task scheduler with per-collector intervals.

Manages multiple collectors with independent intervals. Each collector
runs independently; a failure in one collector is isolated and logged
without crashing the agent.
"""

import asyncio
import logging
from typing import Any
import time


class Scheduler:
    """Runs collectors at their configured intervals."""

    def __init__(self, config: Any, agent: Any) -> None:
        self.config = config
        self.agent = agent
        self.logger = logging.getLogger("agent_v2.scheduler")
        self._tasks: dict[str, asyncio.Task] = {}
        self._collectors: dict[str, dict] = {}
        self._stop = False

    def register_collector(
        self,
        name: str,
        label: str,
        interval: int,
        method_name: str,
    ) -> None:
        """Register a collector method for periodic execution."""
        self._collectors[name] = {
            "label": label,
            "interval": interval,
            "method": method_name,
            # Run immediately on first tick.
            "next_run": time.monotonic(),
            "last_run": 0.0,
            "count": 0,
            "failures": 0,
        }
        self.logger.debug(
            "Registered collector %s (%s) every %ds",
            name, label, interval
        )

    async def _run_collector(self, name: str, spec: dict) -> None:
        """Execute a single collector on its own periodic schedule.

        Key invariant: ``spec["next_run"]`` is **only** advanced inside the
        block that actually attempted to run the collector.  Advancing it
        outside that block caused ``next_run`` to be pushed forward on every
        0.1-second sleep tick, which prevented the collector from ever
        executing a second time.
        """
        while not self._stop:
            now = time.monotonic()
            if now >= spec["next_run"]:
                # Compute next_run BEFORE the await so the interval is
                # wall-clock stable regardless of how long the collection takes.
                spec["next_run"] = now + max(spec["interval"], 1.0)

                agent_method = getattr(self.agent, spec["method"], None)
                if agent_method is None:
                    self.logger.warning(
                        "Collector method %s not found on agent", spec["method"]
                    )
                    spec["failures"] += 1
                    # next_run already set above; sleep until the next tick.
                    await asyncio.sleep(0.1)
                    continue

                self.agent.state.total_collections += 1
                collect_ts = time.monotonic()
                self.logger.info(
                    "collector=%s label=%s run_at=%.3f count=%d failures=%d",
                    name,
                    spec["label"],
                    collect_ts,
                    spec["count"],
                    spec["failures"],
                )
                try:
                    await agent_method()
                    spec["last_run"] = time.monotonic()
                    spec["count"] += 1
                    spec["failures"] = 0
                    self.logger.info(
                        "collector=%s label=%s status=ok duration=%.3fs total_runs=%d",
                        name,
                        spec["label"],
                        spec["last_run"] - collect_ts,
                        spec["count"],
                    )
                except Exception as exc:
                    spec["failures"] += 1
                    self.agent.state.failed_collectors.add(name)
                    self.logger.error(
                        "collector=%s label=%s status=error failures=%d error=%s",
                        name,
                        spec["label"],
                        spec["failures"],
                        exc,
                    )
            # Sleep briefly; re-evaluate at the top of the loop.
            await asyncio.sleep(0.1)

    async def start(self) -> None:
        """Start all registered collectors."""
        self._stop = False
        for name, spec in self._collectors.items():
            task = asyncio.create_task(self._run_collector(name, spec))
            self._tasks[name] = task
            self.logger.info(
                "Started collector %s (%s) every %ds",
                name, spec["label"], spec["interval"]
            )

    async def stop(self) -> None:
        """Stop the scheduler."""
        self._stop = True
        for name, task in self._tasks.items():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._tasks.clear()
        self.logger.info("Scheduler stopped.")

    async def get_status(self) -> dict[str, dict]:
        """Return status summary of all collectors."""
        return {
            name: {
                "label": s["label"],
                "interval": s["interval"],
                "count": s["count"],
                "failures": s["failures"],
                "last_run": s["last_run"],
                "next_run": s["next_run"],
            }
            for name, s in self._collectors.items()
        }
