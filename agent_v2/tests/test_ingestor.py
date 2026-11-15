"""Tests for the Ingestor publish logic with mocked HTTP."""

import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from agent_v2.ingestor import Ingestor


class TestIngestor:
    """Test ingestor payload construction and requirements validation."""

    def test_payload_builds_correct_shape(self):
        """Payload should have host_id and points array."""
        import importlib, agent_v2.config as config
        _remove = ["NETPULSE_AGENT_ID", "NETPULSE_SERVER_URL"]
        import os
        saved = {k: os.environ.pop(k) for k in _remove if k in os.environ}
        importlib.reload(config)
        os.environ.update(saved)
        ingestor = Ingestor(
            server_url="http://127.0.0.1:8000",
            max_retries=2,
            base_delay=1,
            max_delay=10,
            logger=logging.getLogger("test"),
            config=config,
        )

        points = [
            {"metric_id": "cpu.total", "value": 42.5, "unit": "percent", "timestamp": 1700000000000, "host_id": "test"},
            {"metric_id": "mem.used_pct", "value": 65.0, "unit": "percent", "timestamp": 1700000000000, "host_id": "test"},
        ]
        payload = ingestor.payload(points)
        assert payload["host_id"] == "agent-local-01"
        assert len(payload["points"]) == 2
        assert payload["points"][0]["metric_id"] == "cpu.total"

    def test_requirements_accepts_valid_payload(self):
        """Valid payload should pass requirements check."""
        import agent_v2.config as config
        ingestor = Ingestor(
            server_url="http://127.0.0.1:8000",
            max_retries=2,
            base_delay=1,
            max_delay=10,
            logger=logging.getLogger("test"),
            config=config,
        )

        points = [
            {"metric_id": "cpu.total", "value": 42.5, "unit": "percent", "timestamp": 1700000000000, "host_id": "test"},
        ]
        payload = ingestor.payload(points)
        assert ingestor.requirements(payload) is True

    def test_requirements_rejects_invalid_points(self):
        """Points with missing fields should fail requirements."""
        import agent_v2.config as config
        ingestor = Ingestor(
            server_url="http://127.0.0.1:8000",
            max_retries=2,
            base_delay=1,
            max_delay=10,
            logger=logging.getLogger("test"),
            config=config,
        )

        points = [
            {"metric_id": "invalid.metric", "value": 42.5, "unit": "percent", "timestamp": 1700000000000, "host_id": "test"},
        ]
        payload = ingestor.payload(points)
        assert ingestor.requirements(payload) is False

    def test_requirements_rejects_missing_points(self):
        """Payload without points array should fail."""
        import agent_v2.config as config
        ingestor = Ingestor(
            server_url="http://127.0.0.1:8000",
            max_retries=2,
            base_delay=1,
            max_delay=10,
            logger=logging.getLogger("test"),
            config=config,
        )

        payload = {"host_id": "test"}
        assert ingestor.requirements(payload) is False