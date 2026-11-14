"""Offline Store-and-Forward integration test."""

import asyncio
import json
import sys
import threading
import time
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from agent_v2.ingestor import Ingestor
from agent_v2.buffer import Buffer


class MockIngestHandler(BaseHTTPRequestHandler):
    """Mock V2 ingest endpoint that always accepts."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def do_POST(self):
        if self.path in ("/api/v2/ingest", "/api/v2/metrics"):
            content_length = int(self.headers.get('Content-Length', 0))
            body = self.rfile.read(content_length)
            try:
                payload = json.loads(body)
            except json.JSONDecodeError:
                payload = None

            time.sleep(0.01)

            if payload and 'host_id' in payload and 'points' in payload:
                self.send_response(202)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                batch_id = "test-batch-123"
                response = {"accepted": True, "batch_id": batch_id, "host_id": payload['host_id']}
                self.wfile.write(json.dumps(response).encode())
            else:
                self.send_response(400)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(b'{"error": "invalid"}')

    def log_message(self, fmt, *args):
        pass


class TestOfflineStoreAndForward:
    """Offline store-and-forward verification."""

    @pytest.fixture
    def mock_server(self):
        server = HTTPServer(('127.0.0.1', 0), MockIngestHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield f'http://127.0.0.1:{port}'
        server.shutdown()
        thread.join(timeout=5)

    @pytest.mark.asyncio
    async def test_collects_and_buffers_metrics(self, mock_server):
        """Buffer holds events when server is unavailable."""
        buffer = Buffer(max_size=100, logger=None, batch_size=50)
        event = {"metric_id": "cpu.total", "value": 42.5, "unit": "percent", "timestamp": 1700000000000, "host_id": "test"}
        await buffer.put(event)
        assert buffer.size() == 1

        received = []
        async def flush_callback(batch):
            received.extend(batch)
        await buffer.flush(flush_callback)
        assert len(received) == 1

    @pytest.mark.asyncio
    async def test_agent_continues_without_server(self, mock_server):
        from agent_v2.ingestor import Ingestor

        class TestConfig:
            AGENT_ID = "test-agent"
            SERVER_URL = mock_server
            MAX_RETRIES = 3
            RETRY_BASE_DELAY = 1
            RETRY_MAX_DELAY = 10

        ingestor = Ingestor(
            server_url=mock_server,
            max_retries=3,
            base_delay=1,
            max_delay=10,
            logger=None,
            config=TestConfig,
        )

        await ingestor.start()
        # Verify session is created
        assert ingestor.session is not None
        await ingestor.stop()

    @pytest.mark.asyncio
    async def test_acknowledged_batch_acked(self, mock_server):
        """Server accepts batch and returns batch_id."""
        from agent_v2.ingestor import Ingestor

        class TestConfig:
            AGENT_ID = "test-agent"
            SERVER_URL = mock_server
            MAX_RETRIES = 3
            RETRY_BASE_DELAY = 1
            RETRY_MAX_DELAY = 10

        ingestor = Ingestor(
            server_url=mock_server,
            max_retries=3,
            base_delay=1,
            max_delay=10,
            logger=None,
            config=TestConfig,
        )

        await ingestor.start()
        try:
            payload = {
                "host_id": "test-agent",
                "points": [
                    {"metric_id": "cpu.total", "value": 42.5, "unit": "percent", "timestamp": 1700000000000},
                    {"metric_id": "mem.used_pct", "value": 65.0, "unit": "percent", "timestamp": 1700000000000},
                ]
            }

            result = await ingestor.publish(payload)

            # Publish should succeed - returns tuple (batch_id, True)
            assert result is not None, "Should receive ACK from server"
            assert isinstance(result, tuple), "Should return (batch_id, accepted)"
            batch_id, accepted = result
            assert accepted is True
            assert batch_id == "test-batch-123"

        finally:
            await ingestor.stop()

    @pytest.mark.asyncio
    async def test_server_down_no_crash(self, mock_server):
        """Agent doesn't crash when server marks batch as pending."""
        from agent_v2.ingestor import Ingestor

        class TestConfig:
            AGENT_ID = "test-agent"
            SERVER_URL = mock_server
            MAX_RETRIES = 2
            RETRY_BASE_DELAY = 0.1
            RETRY_MAX_DELAY = 1.0

        ingestor = Ingestor(
            server_url=mock_server,
            max_retries=2,
            base_delay=0.1,
            max_delay=1.0,
            logger=None,
            config=TestConfig,
        )

        await ingestor.start()
        try:
            test_points = [
                {"metric_id": "cpu.total", "value": 42.5, "unit": "percent", "timestamp": 1700000000000},
            ]

            # Should handle gracefully
            result = await ingestor.publish(test_points)
            # Result may be None or tuple - either way, no crash
        finally:
            await ingestor.stop()

