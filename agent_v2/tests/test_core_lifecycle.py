import asyncio
import signal
import sys
import threading

from agent_v2 import core
from agent_v2.core import Agent


def test_run_awaits_shutdown_cleanup(monkeypatch):
    agent = Agent("agent-local-01")
    cleanup_completed = False

    async def start():
        agent._shutdown_event = asyncio.Event()
        asyncio.get_running_loop().call_soon(agent._handle_signal, signal.SIGINT, None)

    async def stop():
        nonlocal cleanup_completed
        cleanup_completed = True

    monkeypatch.setattr(agent, "setup_logging", lambda: None)
    monkeypatch.setattr(agent, "start", start)
    monkeypatch.setattr(agent, "stop", stop)

    agent.run()

    assert cleanup_completed
    assert agent._loop.is_closed()


def test_missing_jea_module_does_not_block_monitoring(monkeypatch):
    agent = Agent("agent-local-01")
    monkeypatch.setattr(core.config, "IS_WINDOWS", True)
    monkeypatch.setitem(sys.modules, "agent_v2.jea_consent", None)

    state = agent._get_jea_heartbeat_state()

    assert state["management_state"] == "remote_management_unavailable"
    assert state["remote_management_enabled"] is False


def test_process_collection_does_not_block_event_loop():
    agent = Agent("agent-local-01")
    main_thread = threading.get_ident()
    collection_threads = []

    class ProcessCollector:
        def collect(self):
            collection_threads.append(threading.get_ident())
            return []

    agent._collectors["processes"] = ProcessCollector()
    asyncio.run(agent.collect_processes())

    assert collection_threads
    assert collection_threads[0] != main_thread
