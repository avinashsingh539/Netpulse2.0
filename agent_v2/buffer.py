"""Bounded data queue with store-and-forward semantics.

The buffer queues collected metric points and delivers them to the ingestor
in batches. Data is never dropped unless explicitly configured.
"""

import asyncio
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from .config import VALID_METRIC_IDS


class Buffer:
    """Bounded async queue with store-and-forward semantics.

    Batches are flushed either when they reach ``batch_size`` events or when
    ``batch_timeout`` seconds have elapsed since the first event in the batch,
    whichever comes first. This keeps low-volume collectors from stalling data
    indefinitely in the queue.
    """

    def __init__(
        self,
        max_size: int,
        logger: logging.Logger = None,
        batch_size: int = 50,
        batch_timeout: float = 5.0,
    ) -> None:
        self.max_size = max_size
        self._queue: asyncio.Queue = asyncio.Queue(maxsize=max_size)
        self.logger = logger or logging.getLogger(f"agent_v2.buffer.{id(self)}")
        self._consumer_task = None
        self._stopping = False
        self.batch_size = batch_size
        self.batch_timeout = batch_timeout

    def size(self) -> int:
        return self._queue.qsize()

    async def put(self, event: dict[str, Any]) -> None:
        """Add a single event to the queue."""
        try:
            await self._queue.put(event)
            self.logger.debug("Enqueued event (queue=%d)", self._queue.qsize())
        except Exception as exc:
            self.logger.error("Failed to enqueue event: %s", exc)

    async def put_batch(self, events: list[dict[str, Any]]) -> None:
        """Add multiple events to the queue."""
        for event in events:
            await self.put(event)

    def is_full(self) -> bool:
        return self._queue.full()

    async def get(self) -> dict[str, Any]:
        """Get a single event from the queue."""
        return await self._queue.get()

    async def get_batch(self, batch_size: int) -> list[dict[str, Any]]:
        """Get a batch of events from the queue."""
        events = []
        for _ in range(batch_size):
            try:
                events.append(self._queue.get_nowait())
            except asyncio.QueueEmpty:
                break
        return events

    def start_consumer(self, on_batch: callable) -> None:
        """Start a background consumer that groups events into batches."""
        self._consumer_task = asyncio.get_event_loop().create_task(self._consumer_loop(on_batch))

    async def _consumer_loop(self, on_batch: callable) -> None:
        """Continuously consume events and group them into batches.

        Flushes when the batch reaches ``batch_size`` or when ``batch_timeout``
        seconds have elapsed since the first event was buffered, so low-volume
        collectors still deliver data promptly.
        """
        batch = []
        batch_start = None

        def due() -> bool:
            if not batch:
                return False
            if len(batch) >= self.batch_size:
                return True
            if batch_start is not None and (time.monotonic() - batch_start) >= self.batch_timeout:
                return True
            return False

        while True:
            if self._stopping and self._queue.empty():
                break
            if due():
                flush_reason = (
                    "size_limit" if len(batch) >= self.batch_size else "timeout"
                )
                self.logger.info(
                    "buffer_flush reason=%s points=%d queue_depth=%d",
                    flush_reason,
                    len(batch),
                    self._queue.qsize(),
                )
                await on_batch(batch)
                batch = []
                batch_start = None
                continue
            # Wait for the next event, but wake up periodically to flush on timeout.
            timeout = None
            if batch_start is not None:
                elapsed = time.monotonic() - batch_start
                timeout = max(0, self.batch_timeout - elapsed)
            try:
                event = await asyncio.wait_for(self._queue.get(), timeout=timeout)
            except asyncio.TimeoutError:
                continue
            if event is None:
                self._queue.task_done()
                self._stopping = True
                continue
            batch.append(event)
            self._queue.task_done()
            if batch_start is None:
                batch_start = time.monotonic()
        if batch:
            await on_batch(batch)

    async def flush(self, on_batch: callable) -> None:
        """Flush any remaining items in the queue."""
        remaining = []
        while not self._queue.empty():
            remaining.append(self._queue.get_nowait())
        if remaining:
            await on_batch(remaining)

    def close(self) -> None:
        self._consumer_task.cancel() if self._consumer_task else None

    async def stop(self, on_batch: callable) -> None:
        """Stop the consumer after delivering every queued event."""
        if self._consumer_task is None:
            pending = []
            while not self._queue.empty():
                event = self._queue.get_nowait()
                self._queue.task_done()
                if event is not None:
                    pending.append(event)
            if pending:
                await on_batch(pending)
            self._stopping = True
            return

        if self._consumer_task.done():
            # The consumer exited unexpectedly; make one last best-effort flush.
            await self.flush(on_batch)
            return

        self._stopping = True
        await self._queue.put(None)
        await self._consumer_task
