"""Agent lifecycle: startup, shutdown, signals, event loop.

Manages the agent's state machine and coordinates the scheduler,
collectors, buffer, and ingestor. All signal handling is local.
"""

import asyncio
import logging
import signal
from datetime import datetime, timezone

from .credentials import CredentialStore
from .collectors.cpu import CPUCollector
from .collectors.memory import MemoryCollector
from .collectors.network import NetworkCollector
from .collectors.probes import ProbeCollector
from .collectors.disk import DiskCollector
from .collectors.processes import ProcessCollector
from .collectors.windows_events import WindowsEventCollector
from . import config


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
        self.agent_id = "agent-local-01"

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
        self._shutdown_event = None

    def setup_logging(self) -> None:
        level = getattr(logging, self.config.LOG_LEVEL, logging.INFO)
        logging.basicConfig(
            level=level,
            format="%(asctime)s [%(levelname)-8s] %(name)s - %(message)s",
            datefmt="%H:%M:%S",
        )

    def _get_jea_heartbeat_state(self) -> dict:
        """Return JEA remote-administration state for the heartbeat.

        Reads the local consent marker file written by the consent app and
        maps it to a remote_endpoint_config-compatible state dict.  On
        non-Windows platforms, or when no consent has been recorded, returns
        monitoring_only.
        """
        if not getattr(self.config, "IS_WINDOWS", False):
            return {
                "management_state": "monitoring_only",
                "remote_management_enabled": False,
                "execution_identity": "unknown",
                "elevation_state": "none",
                "service_name": None,
                "service_account": None,
                "configured_by": "netpulse_agent",
            }

        try:
            from .jea_consent import consent_already_recorded
        except ImportError:
            return {
                "management_state": "remote_management_unavailable",
                "remote_management_enabled": False,
                "execution_identity": "unknown",
                "elevation_state": "none",
                "service_name": None,
                "service_account": None,
                "configured_by": "netpulse_agent",
            }

        choice = consent_already_recorded()
        if choice == "enabled":
            return {
                "management_state": "remote_management_enabled",
                "remote_management_enabled": True,
                "execution_identity": "LocalSystem",
                "elevation_state": "elevated",
                "service_name": "WinRM",
                "service_account": "LocalSystem",
                "configured_by": "netpulse_consent_app",
            }
        if choice == "declined":
            return {
                "management_state": "monitoring_only",
                "remote_management_enabled": False,
                "execution_identity": "unknown",
                "elevation_state": "none",
                "service_name": None,
                "service_account": None,
                "configured_by": "netpulse_consent_app",
            }
        if choice == "failed":
            return {
                "management_state": "remote_management_unavailable",
                "remote_management_enabled": False,
                "execution_identity": "unknown",
                "elevation_state": "none",
                "service_name": None,
                "service_account": None,
                "configured_by": "netpulse_consent_app",
            }
        # No consent recorded yet — monitoring only until the admin chooses.
        return {
            "management_state": "monitoring_only",
            "remote_management_enabled": False,
            "execution_identity": "unknown",
            "elevation_state": "none",
            "service_name": None,
            "service_account": None,
            "configured_by": "netpulse_agent",
        }
    def run(self) -> None:
        self.setup_logging()
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self.start())
            self._loop.run_until_complete(self._shutdown_event.wait())
        except KeyboardInterrupt:
            pass
        finally:
            try:
                self._loop.run_until_complete(self.stop())
            finally:
                self._loop.run_until_complete(self._loop.shutdown_asyncgens())
                self._loop.run_until_complete(self._loop.shutdown_default_executor())
                self._loop.close()
                asyncio.set_event_loop(None)
                logging.info("Agent process exiting.")

    def _handle_signal(self, signum, frame):
        if self._loop is not None and self._shutdown_event is not None:
            self._loop.call_soon_threadsafe(self._request_shutdown)

    def _request_shutdown(self) -> None:
        self.logger.info("Received shutdown signal, initiating cleanup...")
        self.state.mark_stopping()
        if self._shutdown_event is not None:
            self._shutdown_event.set()

    async def start(self) -> None:
        if self.config.ENROLLMENT_MODE != "none" and not self.config.AGENT_CREDENTIAL:
            raise RuntimeError(
                "Agent credential is missing. Enroll the agent or set NETPULSE_AGENT_CREDENTIAL."
            )
        self._stopped = False
        self._shutdown_event = asyncio.Event()
        self.state.mark_running()
        self.logger.info(
            "Agent %s starting (version %s, heartbeat %ds, server %s)",
            self.config.AGENT_ID,
            self.state.version,
            self.config.HEARTBEAT_INTERVAL,
            self.config.SERVER_URL,
        )

        loop = asyncio.get_running_loop()
        shutdown_signals = [signal.SIGTERM, signal.SIGINT]
        if hasattr(signal, "SIGBREAK"):
            shutdown_signals.append(signal.SIGBREAK)
        for sig in shutdown_signals:
            try:
                loop.add_signal_handler(sig, self._request_shutdown)
            except (NotImplementedError, RuntimeError, ValueError):
                # Windows ProactorEventLoop does not implement add_signal_handler.
                try:
                    signal.signal(sig, self._handle_signal)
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
            "windows_events": WindowsEventCollector(self.config.AGENT_ID, self.logger),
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
        # Windows Event collector — only runs on Windows; gracefully skips on other platforms.
        win_events_interval = int(
            getattr(self.config, "WIN_EVENTS_INTERVAL", 60)
        )
        self.scheduler.register_collector(
            "windows_events", "windows_events", win_events_interval, "collect_windows_events"
        )

        await self.scheduler.start()
        await self.ingestor.start()
        self.buffer.start_consumer(self.ingestor.publish)

        # Keep liveness independent of potentially slow platform inventory
        # and checkpoint collection.
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

        # Load persisted Windows Event collector checkpoints from the backend so
        # that after an agent restart we resume from the last known position rather
        # than re-scanning the full 24-hour lookback window.
        await self._load_win_event_checkpoints()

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
        points = await asyncio.to_thread(self._collectors["cpu"].collect)
        await self._enqueue_metrics(points)

    async def collect_memory(self) -> None:
        points = await asyncio.to_thread(self._collectors["memory"].collect)
        await self._enqueue_metrics(points)

    async def collect_network(self) -> None:
        points = await asyncio.to_thread(self._collectors["network"].collect)
        await self._enqueue_metrics(points)

    async def collect_probes(self) -> None:
        points = await asyncio.to_thread(self._collectors["probes"].collect)
        await self._enqueue_metrics(points)

    async def collect_disk(self) -> None:
        points = await asyncio.to_thread(self._collectors["disk"].collect)
        await self._enqueue_metrics(points)

    async def collect_processes(self) -> None:
        """Publish process snapshots to /api/v2/processes (not the metric path).

        Logs upload success and failure separately from collection success.
        Raises on the first upload rejection so the scheduler can track upload
        failures independently of collector failures.
        """
        snapshots = await asyncio.to_thread(self._collectors["processes"].collect)
        count = len(snapshots)
        self.logger.debug("collect_processes collected=%d", count)
        failures = 0
        for snapshot in snapshots:
            snapshot["host_id"] = self.config.AGENT_ID
            ok = await self._post_json("/api/v2/processes", snapshot)
            if not ok:
                failures += 1
        if failures:
            self.logger.warning(
                "collect_processes upload_failures=%d/%d", failures, count
            )
            raise RuntimeError(
                f"collect_processes: {failures}/{count} uploads failed"
            )
        self.logger.debug("collect_processes upload_ok count=%d", count)

    async def collect_interfaces(self) -> None:
        """Publish interface inventory to /api/v2/interface.

        Logs upload success and failure separately from collection success.
        """
        records = await asyncio.to_thread(self._collectors["network"].collect_interfaces)
        count = len(records)
        self.logger.debug("collect_interfaces collected=%d", count)
        failures = 0
        for record in records:
            record["host_id"] = self.config.AGENT_ID
            ok = await self._post_json("/api/v2/interface", record)
            if not ok:
                failures += 1
        if failures:
            self.logger.warning(
                "collect_interfaces upload_failures=%d/%d", failures, count
            )
            raise RuntimeError(
                f"collect_interfaces: {failures}/{count} uploads failed"
            )
        self.logger.debug("collect_interfaces upload_ok count=%d", count)

    async def collect_partitions(self) -> None:
        """Publish disk partition inventory to /api/v2/disk-partition.

        Logs upload success and failure separately from collection success.
        """
        records = await asyncio.to_thread(self._collectors["disk"].collect_partitions)
        count = len(records)
        self.logger.debug("collect_partitions collected=%d", count)
        failures = 0
        for record in records:
            record["host_id"] = self.config.AGENT_ID
            ok = await self._post_json("/api/v2/disk-partition", record)
            if not ok:
                failures += 1
        if failures:
            self.logger.warning(
                "collect_partitions upload_failures=%d/%d", failures, count
            )
            raise RuntimeError(
                f"collect_partitions: {failures}/{count} uploads failed"
            )
        self.logger.debug("collect_partitions upload_ok count=%d", count)

    async def _load_win_event_checkpoints(self) -> None:
        """Fetch persisted Windows Event collector checkpoints from the backend.

        On a fresh install or when the server is unreachable, the checkpoint is
        left as None so the agent falls back to the 24-hour default lookback.
        Failures are non-fatal and do not block startup.
        """
        collector: WindowsEventCollector = self._collectors.get("windows_events")
        if collector is None or not collector.is_supported():
            return

        import aiohttp

        if self._http_session is None or self._http_session.closed:
            return

        headers = self._auth_headers()
        url = (
            f"{self.config.SERVER_URL.rstrip('/')}/api/v2/windows-events/checkpoint"
            f"?host_id={self.config.AGENT_ID}"
        )
        try:
            async with self._http_session.get(url, headers=headers) as response:
                if response.status == 200:
                    rows = await response.json()
                    for row in rows:
                        channel = row.get("channel")
                        last_scan_at = row.get("last_scan_at")
                        if channel and last_scan_at:
                            collector.set_checkpoint(channel, int(last_scan_at))
                            self.logger.info(
                                "win_event_checkpoint_restored channel=%s last_scan_at=%d",
                                channel, last_scan_at,
                            )
                elif response.status == 404:
                    self.logger.debug(
                        "win_event_checkpoint_not_found — first run, using default lookback"
                    )
                else:
                    self.logger.debug(
                        "win_event_checkpoint_fetch_skip http=%d", response.status
                    )
        except Exception as exc:
            self.logger.debug(
                "win_event_checkpoint_fetch_error error=%s — using default lookback", exc
            )

    async def _save_win_event_checkpoint(
        self,
        channel: str,
        scan_time_ms: int,
        last_event_time_ms: int | None = None,
        last_record_id: int | None = None,
    ) -> None:
        """Persist a per-channel Windows Event collector checkpoint to the backend.

        Non-fatal: a save failure is logged but does not abort the collection cycle.
        """
        payload = {
            "host_id": self.config.AGENT_ID,
            "channel": channel,
            "last_scan_at": scan_time_ms,
            "last_event_time": last_event_time_ms,
            "last_record_id": last_record_id,
        }
        ok = await self._post_json("/api/v2/windows-events/checkpoint", payload)
        if not ok:
            self.logger.debug(
                "win_event_checkpoint_save_failed channel=%s — will retry next cycle",
                channel,
            )

    async def collect_windows_events(self) -> None:
        """Collect Windows Event Log records and upload to the backend.

        Runs on the scheduler.  On non-Windows platforms the collector
        reports 'not_windows' and no data is uploaded.
        Failures are logged but never stop CPU/memory/heartbeat collection.
        """
        collector: WindowsEventCollector = self._collectors["windows_events"]

        if not collector.is_supported():
            self.logger.debug("collect_windows_events: not supported on this platform")
            return

        try:
            system_result, app_result, disk_result = await asyncio.to_thread(
                lambda: (
                    collector.collect_system_events(),
                    collector.collect_application_events(),
                    collector.collect_physical_disk_health(),
                )
            )

            all_events = system_result.get("events", []) + app_result.get("events", [])

            # Save checkpoints after every successful scan regardless of whether
            # there were alertable events.  This prevents the agent from
            # re-scanning the full lookback window on every restart.
            scan_time_ms = system_result.get("scan_time_ms") or int(__import__("time").time() * 1000)
            await self._save_win_event_checkpoint("System", scan_time_ms)
            if app_result.get("scan_time_ms"):
                await self._save_win_event_checkpoint(
                    "Application", int(app_result["scan_time_ms"])
                )

            if not all_events and not disk_result.get("disks"):
                self.logger.debug("collect_windows_events: no alertable events found")
                return

            # Build the upload payload.
            events_payload = []
            for ev in all_events:
                record_id = ev.get("event_record_id") or ev.get("_raw_record_id")
                time_str = ev.get("event_time_str") or ev.get("_raw_time") or ""
                # Convert time string to epoch ms (best effort)
                event_time_ms = self._parse_win_time(time_str)
                if event_time_ms is None:
                    import time as _time
                    event_time_ms = int(_time.time() * 1000)

                events_payload.append({
                    "channel": ev.get("channel", "System"),
                    "provider": ev.get("provider", ""),
                    "event_id": int(ev.get("event_id") or 0),
                    "event_record_id": int(record_id or 0),
                    "level": ev.get("level"),
                    "level_display": ev.get("level_display") or ev.get("LevelDisplayName"),
                    "event_time_ms": event_time_ms,
                    "message": (ev.get("message_excerpt") or "")[:2000],
                    "raw_data": {
                        "stop_code_hex": ev.get("stop_code_hex"),
                        "stop_code_name": ev.get("stop_code_name"),
                        "confidence": ev.get("confidence"),
                        "Properties": ev.get("Properties") or ev.get("properties"),
                        "app_name": ev.get("app_name"),
                        "exception_code": ev.get("exception_code"),
                    },
                })

            payload = {
                "host_id": self.config.AGENT_ID,
                "events": events_payload,
                "disk_health": disk_result.get("disks") or [],
            }

            ok = await self._post_json("/api/v2/windows-events", payload)
            if ok:
                self.logger.info(
                    "collect_windows_events uploaded events=%d disks=%d",
                    len(events_payload),
                    len(disk_result.get("disks") or []),
                )
            else:
                self.logger.warning("collect_windows_events upload failed — will retry next cycle")

        except Exception as exc:
            self.logger.warning(
                "collect_windows_events_error error=%s", exc, exc_info=False
            )
            # Never propagate — must not interfere with heartbeat/metric collection.

    @staticmethod
    def _parse_win_time(time_str: str) -> int | None:
        """Parse a Windows event time string to epoch milliseconds."""
        from datetime import datetime, timezone
        for fmt in (
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%dT%H:%M:%S.%f",
            "%m/%d/%Y %I:%M:%S %p",
            "%Y-%m-%d %H:%M:%S",
        ):
            try:
                dt = datetime.strptime(time_str.strip(), fmt).replace(tzinfo=timezone.utc)
                return int(dt.timestamp() * 1000)
            except (ValueError, AttributeError):
                continue
        return None

    def _auth_headers(self) -> dict[str, str]:
        """Return HTTP headers with the agent credential for authenticated requests.

        Always reads the credential from the CredentialStore so that a credential
        loaded after startup (or rotated) is picked up without a restart.
        Falls back to the config value that _prepare_credentials() may have set.
        Never logs the credential value.
        """
        token = self.credential_store.get_credential() or self.config.AGENT_CREDENTIAL or ""
        if not token:
            self.logger.warning(
                "auth_headers: no credential available for %s — requests will be rejected (401). "
                "Ensure the agent has been enrolled.",
                self.config.AGENT_ID,
            )
        return {"x-agent-token": token, "Content-Type": "application/json"}

    async def _post_json(self, path: str, payload: dict, max_attempts: int = 3) -> bool:
        """POST a JSON payload to the V2 API with per-attempt retry.

        Transient connection errors (ServerDisconnectedError, TimeoutError, etc.)
        are retried up to ``max_attempts`` times with simple linear backoff.
        Returns True if the server accepted the payload (2xx), False otherwise.
        Never raises.

        A 401 response is never retried — it is treated as a hard authentication
        failure and a clear diagnostic is emitted.
        """
        import aiohttp

        if self._http_session is None or self._http_session.closed:
            self.logger.warning("post_json_skip path=%s reason=no_session", path)
            return False

        headers = self._auth_headers()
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
                    text = await response.text()
                    if response.status == 401:
                        self.logger.error(
                            "post_json_auth_failure path=%s http=401 — "
                            "credential rejected by server. Check enrollment for %s.",
                            path, self.config.AGENT_ID,
                        )
                        # Authentication failures are not transient — do not retry.
                        return False
                    # Other 4xx/5xx — not retryable for 4xx.
                    self.logger.warning(
                        "post_json_rejected path=%s http=%d body=%s",
                        path, response.status, text[:200],
                    )
                    if response.status < 500:
                        return False
                    # 5xx may be transient; fall through to retry.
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

                headers = self._auth_headers()
                url = (
                    f"{self.config.SERVER_URL.rstrip('/')}"
                    f"/api/v2/heartbeat/{self.config.AGENT_ID}"
                )
                # Include JEA remote-administration state in the heartbeat so
                # the dashboard can display genuine provisioning state.
                jea_state = self._get_jea_heartbeat_state()
                async with self._http_session.post(
                    url, json={"jea_state": jea_state}, headers=headers
                ) as resp:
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
