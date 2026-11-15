"""Tests for agent configuration."""

import importlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))


def _fresh_config():
    """Return a freshly-reloaded config module with clean env defaults."""
    import agent_v2.config as cfg
    # Strip any integration-test env overrides before reloading.
    _remove = [
        "NETPULSE_AGENT_ID", "NETPULSE_SERVER_URL", "NETPULSE_ENROLLMENT_MODE",
        "NETPULSE_ENROLLMENT_TOKEN", "NETPULSE_AGENT_CREDENTIAL",
    ]
    saved = {k: os.environ.pop(k) for k in _remove if k in os.environ}
    try:
        importlib.reload(cfg)
        return cfg
    finally:
        os.environ.update(saved)


def test_default_agent_id():
    """Default agent ID should be a sensible default."""
    config = _fresh_config()
    assert config.AGENT_ID == "agent-local-01"


def test_default_server_url():
    """Default server URL should point to localhost."""
    config = _fresh_config()
    assert config.SERVER_URL == "http://127.0.0.1:8000"


def test_config_values_are_strings_or_integers():
    """Config values should be the right types."""
    config = _fresh_config()
    assert isinstance(config.HEARTBEAT_INTERVAL, int)
    assert isinstance(config.CPU_INTERVAL, int)
    assert isinstance(config.MAX_QUEUE_SIZE, int)
    assert isinstance(config.MAX_RETRIES, int)
    assert config.MAX_RETRIES >= 0


def test_valid_metric_ids():
    """All canonical metric IDs should be recognized."""
    from agent_v2.config import VALID_METRIC_IDS

    assert "cpu.total" in VALID_METRIC_IDS
    assert "mem.used_pct" in VALID_METRIC_IDS
    assert "disk.used_pct" in VALID_METRIC_IDS
    assert "net.rx" in VALID_METRIC_IDS
    assert "net.tx" in VALID_METRIC_IDS
    assert "probe.latency" in VALID_METRIC_IDS
    assert "probe.loss" in VALID_METRIC_IDS
    assert "probe.jitter" in VALID_METRIC_IDS


def test_valid_metric_ids_are_strings():
    """All metric IDs should be strings."""
    config = _fresh_config()
    for metric_id in config.VALID_METRIC_IDS:
        assert isinstance(metric_id, str)