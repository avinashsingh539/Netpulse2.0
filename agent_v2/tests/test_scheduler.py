"""Tests for the Scheduler."""

import asyncio
import sys
from pathlib import Path

import pytest
from unittest.mock import AsyncMock, MagicMock

sys.path.insert(0, str(Path(__file__).parent.parent))

from agent_v2.scheduler import Scheduler


@pytest.mark.asyncio
class TestScheduler:
    """Test scheduler operation and collector isolation."""

    @pytest.mark.asyncio
    async def test_scheduler_starts_and_stops(self):
        """Scheduler should start and stop without errors."""
        import agent_v2.config as config
        from agent_v2.scheduler import Scheduler

        config_instance = config

        agent = MagicMock()
        agent.state = MagicMock()
        agent.state.failed_collectors = MagicMock()
        agent.state.total_collections = 0

        scheduler = Scheduler(config_instance, agent)

        scheduler.register_collector("cpu", "cpu", 1, "collect_cpu")
        scheduler.register_collector("memory", "memory", 1, "collect_memory")

        await scheduler.start()
        assert len(scheduler._tasks) == 2
        await scheduler.stop()
        assert not scheduler._tasks

    @pytest.mark.asyncio
    async def test_collector_status_summary(self):
        """Collectors should report their status summary."""
        import agent_v2.config as config
        from agent_v2.scheduler import Scheduler

        config_instance = config

        agent = MagicMock()
        agent.state = MagicMock()
        agent.state.failed_collectors = MagicMock()
        agent.state.total_collections = 0
        agent.collect_test = AsyncMock()

        scheduler = Scheduler(config_instance, agent)

        scheduler.register_collector("test", "Test Collector", 1, "collect_test")
        await scheduler.start()
        await asyncio.sleep(1.5)
        await scheduler.stop()

        status = await scheduler.get_status()
        assert "test" in status
        assert status["test"]["interval"] == 1
        assert status["test"]["count"] >= 1

    @pytest.mark.asyncio
    async def test_collector_failure_isolation(self):
        """A failing collector must not affect others."""
        import agent_v2.config as config
        from agent_v2.scheduler import Scheduler

        config_instance = config

        agent = MagicMock()
        agent.state = MagicMock()
        agent.state.failed_collectors = MagicMock()
        agent.state.total_collections = 0

        # CPU collector will raise an error
        agent.collect_cpu = AsyncMock(side_effect=RuntimeError("CPU is broken"))
        # Memory collector works fine
        agent.collect_memory = AsyncMock()

        # The scheduler enforces a minimum 1.0s per run cycle, so use 1.0s intervals
        scheduler = Scheduler(config_instance, agent)

        scheduler.register_collector("cpu", "cpu", 1.0, "collect_cpu")
        scheduler.register_collector("memory", "memory", 1.0, "collect_memory")

        await scheduler.start()

        # Let both collectors run once
        await asyncio.sleep(1.2)

        # CPU should have failed, memory should have succeeded
        assert agent.collect_cpu.await_count >= 1, f"cpu collected {agent.collect_cpu.await_count} times"
        assert agent.collect_memory.await_count >= 1, f"memory collected {agent.collect_memory.await_count} times"

        await scheduler.stop()

        # Verify failed collector was recorded
        agent.state.failed_collectors.add.assert_called_with("cpu")

        # Check that memory was never recorded: get all calls
        calls = agent.state.failed_collectors.add.call_args_list
        for call in calls:
            assert call.args[0] != "memory", f"Memory was incorrectly recorded in failed_collectors"

        # The agent should still be operational
        agent.state.total_collections >= agent.collect_memory.await_count


    @pytest.mark.asyncio
    async def test_collector_runs_multiple_times(self):
        """Collector must execute repeatedly — verifies the next_run scheduling fix."""
        import agent_v2.config as config
        from agent_v2.scheduler import Scheduler

        agent = MagicMock()
        agent.state = MagicMock()
        agent.state.failed_collectors = set()
        agent.state.total_collections = 0
        agent.collect_cpu = AsyncMock()

        scheduler = Scheduler(config, agent)
        scheduler.register_collector("cpu", "cpu", 1, "collect_cpu")
        await scheduler.start()
        # Wait long enough for at least two full cycles (interval=1s, sleep=0.1s).
        await asyncio.sleep(2.5)
        await scheduler.stop()

        # Must have executed more than once — proves the scheduling loop continues.
        assert agent.collect_cpu.await_count >= 2, (
            f"Expected >= 2 collections but got {agent.collect_cpu.await_count}. "
            "Scheduler next_run bug may have re-introduced."
        )
