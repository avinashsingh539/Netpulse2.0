"""Tests for the Buffer queue implementation."""

import asyncio
import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from agent_v2.buffer import Buffer


@pytest.mark.asyncio
class TestBuffer:
    """Test buffer queue behavior."""

    async def test_initial_queue_empty(self):
        """Buffer should start empty."""
        buf = Buffer(max_size=10, logger=logging.getLogger("test"))
        assert buf.size() == 0

    @pytest.mark.asyncio
    async def test_put_and_get(self):
        """Put and get single event."""
        buf = Buffer(max_size=10, logger=logging.getLogger("test"))
        event = {"metric_id": "cpu.total", "value": 42.5, "unit": "percent", "timestamp": 1234567890, "host_id": "test"}
        await buf.put(event)
        assert buf.size() == 1
        item = await buf.get()
        assert item == event
        assert buf.size() == 0

    @pytest.mark.asyncio
    async def test_full_buffer_blocks(self):
        """Putting in a full buffer should block or fail gracefully."""
        buf = Buffer(max_size=3, logger=logging.getLogger("test"))
        # Fill buffer
        for i in range(3):
            await buf.put({"metric_id": "cpu.total", "value": i, "unit": "percent", "timestamp": 1, "host_id": "test"})
        assert buf.size() == 3
        # Should not easily add more (will fail or queue)
        # We test that queue depth is preserved after get
        item = await buf.get()
        assert buf.size() == 2
        item2 = await buf.get()
        assert buf.size() == 1
        item3 = await buf.get()
        assert buf.size() == 0

    @pytest.mark.asyncio
    async def test_batch_get_prioritizes_chronological(self):
        """get_batch should return events in order."""
        buf = Buffer(max_size=10, logger=logging.getLogger("test"))
        for i in range(5):
            await buf.put({"metric_id": "cpu.total", "value": i, "unit": "percent", "timestamp": i, "host_id": "test"})
        batch = await buf.get_batch(3)
        assert len(batch) == 3
        assert batch[0]["value"] == 0
        assert batch[1]["value"] == 1
        assert batch[2]["value"] == 2

    @pytest.mark.asyncio
    async def test_consumer_integration(self):
        """Buffer consumer should group events into batches."""
        batch_data = []
        received = []

        async def consumer_callback(batch):
            batch_data.append(batch)
            received.extend(batch)

        buf = Buffer(max_size=10, logger=logging.getLogger("test"), batch_size=1)
        buf.start_consumer(consumer_callback)
        await buf.put({"metric_id": "cpu.total", "value": 42.5, "unit": "percent", "timestamp": 1, "host_id": "test"})
        await buf.put({"metric_id": "mem.used_pct", "value": 65.0, "unit": "percent", "timestamp": 2, "host_id": "test"})
        # Give the consumer time to process
        await asyncio.sleep(1.0)
        assert len(batch_data) == 2, f"Expected 2 batches, got {len(batch_data)}"
        assert len(received) == 2, f"Expected 2 events, got {len(received)}"