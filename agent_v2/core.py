"""Agent lifecycle: startup, shutdown, signals, event loop.

Manages the agent's state machine and coordinates the scheduler,
collectors, buffer, and ingestor. All signal handling is local.
"""

import asyncio
import logging
import signal
import sys
from datetime import datetime, timezone

from .credentials import CredentialStore
from .collectors.cpu import CPUCollector
from .collectors.memory import MemoryCollector
from .collectors.network import NetworkCollector
from .collectors.probes import ProbeCollector
from .collectors.disk import DiskCollector
from .collectors.processes import ProcessCollector


class AgentState:
    """Agent lifecycle state machine."""

    STATE_INIT = "initializing"
    STATE_RUNNING = "running"
    STATE_STOPPING = "stopping"
    STATE_STOPPED = "stopped"
    STATE_ERROR = "error"

    def __init__(self) -> None:
        self.state = self.STATE_INIT
        self.version = "2.0.0-alpha"
        self.start_time = datetime.now(timezone.utc).timestamp() * 1000
        self.last_successful_submit = None
        self.server_unavailable_since = None
        self.queue_depth = 0
        self.total_collections = 0
        self.failed_collectors = set()
        self.agent_id = "pc-dev-01"

    def mark_running(self) -> None:
        self.state = self.STATE_RUNNING

    def mark_stopping(self) -> None:
        self.state = self.STATE_STOPPING

    def mark_stopped(self) -> None:
        self.state = self.STATE_STOPPED

    def mark_error(self, error: Exception) -> None:
        self.state = self.STATE_ERROR
        logging.error("Agent error: %s", error)

    def mark_queue_depth(self, depth: int) -> None:
        self.queue_depth = depth

    def mark_last_submit(self, batch_id: str) -> None:
        self.last_successful_submit = datetime.now(timezone.utc).timestamp() * 1000
        logging.info("Last successful submission: %s", batch_id)

    def get_status(self) -> str:
        mapping = {
            self.STATE_INIT: "initializing",
            self.STATE_RUNNING: "running",
            self.STATE_STOPPING: "stopping",
            self.STATE_STOPPED: "stopped",
            self.STATE_ERROR: "error",
        }
        return mapping.get(self.state, "unknown")
class Agent:
    """Main agent orchestrator."""

    def __init__(self, agent_id: str = None) -> None:
        from . import config as cfg

        self.config = cfg
        if agent_id:
            self.config.AGENT_ID = agent_id

        self.state = AgentState()
        self.state.agent_id = self.config.AGENT_ID

        self.logger = logging.getLogger("agent_v2")
        self.scheduler = None
        self.ingestor = None
        self.buffer = None
        self.credential_store = CredentialStore(self.config.AGENT_ID, self.logger)
        self._collectors: dict = {}
        self._http_session = None

        self._stopped = False
        self._loop = None

    def setup_logging(self) -> None:
        level = getattr(logging, self.config.LOG_LEVEL, logging.INFO)
        logging.basicConfig(
            level=level,
            format="%(asctime)s [%(levelname)-8s] %(name)s - %(message)s",
            datefmt="%H:%M:%S",
        )
    def run(self) -> None:
        self.setup_logging()
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self.start())
            self._loop.run_forever()
        except (KeyboardInterrupt, SystemExit):
            pass
        finally:
            self._loop.run_until_complete(self.stop())
            self._loop.close()
            logging.info("Agent process exiting.")
            sys.exit(0)

    def _handle_signal(self, signum, frame):
        self.logger.info("Received signal %s, initiating shutdown...", signum)
        self.state.mark_stopping()

    async def start(self) -> None:
        if self.config.ENROLLMENT_MODE != "none" and not self.config.AGENT_CREDENTIAL:
            raise RuntimeError(
                "Agent credential is missing. Enroll the agent or set NETPULSE_AGENT_CREDENTIAL."
            )
        self._stopped = False
        self.state.mark_running()
        self.logger.info(
            "Agent %s starting (version %s, heartbeat %ds, server %s)",
            self.config.AGENT_ID,
            self.state.version,
            self.config.HEARTBEAT_INTERVAL,
            self.config.SERVER_URL,
        )

        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                loop.add_signal_handler(sig, loop.stop)
            except (NotImplementedError, RuntimeError, ValueError):
                # Windows ProactorEventLoop does not implement add_signal_handler.
                try:
                    signal.signal(sig, lambda _signum, _frame: loop.call_soon_threadsafe(loop.stop))
                except (OSError, ValueError):
                    pass

        from .scheduler import Scheduler
        from .ingestor import Ingestor
        from .buffer import Buffer

        # Real collector instances (one per metric family).
        self._collectors = {
            "cpu": CPUCollector(self.config.AGENT_ID, self.logger),
            "memory": MemoryCollector(self.config.AGENT_ID, self.logger),
            "network": NetworkCollector(self.config.AGENT_ID, self.logger),
            "probes": ProbeCollector(self.config.AGENT_ID, self.logger),
            "disk": DiskCollector(self.config.AGENT_ID, self.logger),
            "processes": ProcessCollector(self.config.AGENT_ID, self.logger),
        }

        # Shared HTTP session used for process/inventory posts that bypass the
        # metric ingest path.
        import aiohttp

        self._http_session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=10),
            connector=aiohttp.TCPConnector(limit=1),
        )

        self.buffer = Buffer(
            self.config.MAX_QUEUE_SIZE,
            self.logger,
            batch_size=self.config.BATCH_SIZE,
            batch_timeout=self.config.BATCH_TIMEOUT,
        )
        self.ingestor = Ingestor(
            self.config.SERVER_URL,
            self.config.MAX_RETRIES,
            self.config.RETRY_BASE_DELAY,
            self.config.RETRY_MAX_DELAY,
            self.logger,
            config=self.config,
        )
        self.scheduler = Scheduler(self.config, self)

        self.scheduler.register_collector("cpu", "cpu", self.config.CPU_INTERVAL, "collect_cpu")
        self.scheduler.register_collector("memory", "memory", self.config.MEMORY_INTERVAL, "collect_memory")
        self.scheduler.register_collector("network", "network", self.config.NETWORK_INTERVAL, "collect_network")
        self.scheduler.register_collector("probes", "probes", self.config.PROBE_INTERVAL, "collect_probes")
        self.scheduler.register_collector("disk", "disk", self.config.DISK_INTERVAL, "collect_disk")
        self.scheduler.register_collector("processes", "processes", self.config.PROCESS_INTERVAL, "collect_processes")
        self.scheduler.register_collector(
            "interfaces", "interfaces", max(self.config.NETWORK_INTERVAL, 30), "collect_interfaces"
        )
        self.scheduler.register_collector(
            "partitions", "partitions", max(self.config.DISK_INTERVAL, 60), "collect_partitions"
        )

        await self.scheduler.start()
        await self.ingestor.start()
        self.buffer.start_consumer(self.ingestor.publish)

        # Start the periodic heartbeat task independently of metrics collection.
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

        self.state.mark_running()
        self.logger.info("Agent %s is running. Press Ctrl+C to stop.", self.config.AGENT_ID)

    # ------------------------------------------------------------------
    # Collector entry points invoked by the scheduler.
    # ------------------------------------------------------------------

    async def _enqueue_metrics(self, points: list) -> None:
        """Drop null-valued points and enqueue the rest for metric ingestion."""
        clean = [p for p in points if p.get("value") is not None]
        if clean:
            await self.buffer.put_batch(clean)

    async def collect_cpu(self) -> None:
        await self._enqueue_metrics(self._collectors["cpu"].collect())

    async def collect_memory(self) -> None:
        await self._enqueue_metrics(self._collectors["memory"].collect())

    async def collect_network(self) -> None:
        await self._enqueue_metrics(self._collectors["network"].collect())

    async def collect_probes(self) -> None:
        await self._enqueue_metrics(self._collectors["probes"].collect())

    async def collect_disk(self) -> None:
        await self._enqueue_metrics(self._collectors["disk"].collect())

    async def collect_processes(self) -> None:
        """Publish process snapshots to /api/v2/processes (not the metric path)."""
        for snapshot in self._collectors["processes"].collect():
            snapshot["host_id"] = self.config.AGENT_ID
            await self._post_json("/api/v2/processes", snapshot)

    async def collect_interfaces(self) -> None:
        """Publish interface inventory to /api/v2/interface."""
        for record in self._collectors["network"].collect_interfaces():
            record["host_id"] = self.config.AGENT_ID
            await self._post_json("/api/v2/interface", record)

    async def collect_partitions(self) -> None:
        """Publish disk partition inventory to /api/v2/disk-partition."""
        for record in self._collectors["disk"].collect_partitions():
            record["host_id"] = self.config.AGENT_ID
            await self._post_json("/api/v2/disk-partition", record)

    async def _post_json(self, path: str, payload: dict, max_attempts: int = 3) -> bool:
        """POST a JSON payload to the V2 API with per-attempt retry.

        Transient connection errors (ServerDisconnectedError, TimeoutError, etc.)
        are retried up to ``max_attempts`` times with simple linear backoff.
        Returns True if the server accepted the payload (2xx), False otherwise.
        Never raises.
        """
        import aiohttp

        if self._http_session is None or self._http_session.closed:
            self.logger.warning("post_json_skip path=%s reason=no_session", path)
            return False

        headers = {
            "x-agent-token": self.config.AGENT_CREDENTIAL or "",
            "Content-Type": "application/json",
        }
        url = f"{self.config.SERVER_URL.rstrip('/')}{path}"

        for attempt in range(max_attempts):
            if self._stopped:
                return False
            try:
                async with self._http_session.post(url, json=payload, headers=headers) as response:
                    if response.status < 400:
                        self.logger.debug(
                            "post_json_ok path=%s http=%d attempt=%d",
                            path, response.status, attempt,
                        )
                        return True
                    # 4xx are not retryable (bad payload / auth).
                    text = await response.text()
                    self.logger.warning(
                        "post_json_rejected path=%s http=%d body=%s",
                        path, response.status, text[:200],
                    )
                    return False
            except (aiohttp.ServerDisconnectedError, aiohttp.ClientConnectionError, asyncio.TimeoutError) as exc:
                self.logger.warning(
                    "post_json_transient path=%s attempt=%d/%d error=%s",
                    path, attempt + 1, max_attempts, exc,
                )
                if attempt < max_attempts - 1:
                    await asyncio.sleep(min(2 ** attempt, 8))
            except Exception as exc:
                self.logger.warning("post_json_error path=%s error=%s", path, exc)
                return False

        self.logger.warning(
            "post_json_failed path=%s max_attempts=%d",
            path, max_attempts,
        )
        return False

    async def _heartbeat_loop(self) -> None:
        """Send periodic keep-alive pings to the backend.

        Runs independently of metrics collection so that a slow or empty
        metrics queue does not cause the host to appear offline.
        Transient HTTP failures are retried with bounded backoff.
        """
        interval = max(5, self.config.HEARTBEAT_INTERVAL)
        max_backoff = 60
        consecutive_failures = 0

        self.logger.info(
            "heartbeat_start host=%s interval=%ds server=%s",
            self.config.AGENT_ID,
            interval,
            self.config.SERVER_URL,
        )

        while not self._stopped:
            try:
                if self._http_session is None or self._http_session.closed:
                    await asyncio.sleep(1)
                    continue

                headers = {
                    "x-agent-token": self.config.AGENT_CREDENTIAL or "",
                    "Content-Type": "application/json",
                }
                url = (
                    f"{self.config.SERVER_URL.rstrip('/')}"
                    f"/api/v2/heartbeat/{self.config.AGENT_ID}"
                )
                async with self._http_session.post(url, json={}, headers=headers) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        consecutive_failures = 0
                        self.logger.info(
                            "heartbeat_ok host=%s last_seen=%s status=%s",
                            self.config.AGENT_ID,
                            data.get("last_seen"),
                            data.get("status"),
                        )
                    elif resp.status == 401:
                        body = await resp.text()
                        self.logger.error(
                            "heartbeat_auth_failure host=%s http=%d — check credential",
                            self.config.AGENT_ID,
                            resp.status,
                        )
                        # Auth failures won't resolve by retrying faster.
                        consecutive_failures += 1
                    else:
                        body = await resp.text()
                        consecutive_failures += 1
                        self.logger.warning(
                            "heartbeat_rejected host=%s http=%d failures=%d body=%s",
                            self.config.AGENT_ID,
                            resp.status,
                            consecutive_failures,
                            body[:200],
                        )
            except asyncio.CancelledError:
                break
            except Exception as exc:
                consecutive_failures += 1
                self.logger.warning(
                    "heartbeat_error host=%s failures=%d error=%s",
                    self.config.AGENT_ID,
                    consecutive_failures,
                    exc,
                )

            # Back off proportionally on repeated failures, but cap at max_backoff.
            sleep_seconds = (
                min(interval * (2 ** min(consecutive_failures, 4)), max_backoff)
                if consecutive_failures > 0
                else interval
            )
            try:
                await asyncio.sleep(sleep_seconds)
            except asyncio.CancelledError:
                break

        self.logger.info("heartbeat_stopped host=%s", self.config.AGENT_ID)

    async def stop(self) -> None:
        """Stop collectors, flush queued metrics, then close network sessions."""
        if self._stopped:
            return
        self._stopped = True
        self.logger.info("Agent shutting down...")
        self.state.mark_stopping()

        # Cancel the heartbeat task first so it does not race with session close.
        heartbeat_task = getattr(self, "_heartbeat_task", None)
        if heartbeat_task is not None and not heartbeat_task.done():
            heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass

        if self.scheduler is not None:
            await self.scheduler.stop()

        if self.buffer is not None and self.ingestor is not None:
            await self.buffer.stop(self.ingestor.publish)

        if self.ingestor is not None:
            await self.ingestor.stop()

        if self._http_session is not None and not self._http_session.closed:
            await self._http_session.close()

        self.state.mark_stopped()
        self.logger.info("Agent stopped. Total collections: %d", self.state.total_collections)
