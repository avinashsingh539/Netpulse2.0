"""Command-line entry point for the NetPulse 2.0 agent."""

import asyncio
import logging
import os
import sys

from . import config
from .core import Agent
from .credentials import CredentialStore


def _launch_jea_consent_if_needed() -> None:
    """Launch the interactive JEA consent dialog on Windows if no choice recorded.

    This runs before the agent starts so the Lab Administrator can explicitly
    approve or decline remote administration.  The dialog is shown only once;
    subsequent agent launches read the persisted choice.
    """
    if not getattr(config, "IS_WINDOWS", False):
        return
    try:
        from .jea_consent import consent_already_recorded, JEAConsentDialog
    except ImportError:
        logging.warning("JEA consent module not available; skipping consent prompt.")
        return

    if consent_already_recorded():
        return  # Choice already recorded — do not re-prompt.

    try:
        app = JEAConsentDialog()
        choice = app.run()
        logging.info("JEA consent choice: %s", choice)
    except Exception as exc:  # pragma: no cover - GUI dependent
        logging.warning("JEA consent dialog failed: %s", exc)


async def _prepare_credentials() -> None:
    """Load a saved per-agent credential or exchange a one-time token.

    When ENROLLMENT_MODE is "none" re-enrollment is disabled, but any
    previously stored credential is still loaded so that authenticated
    API calls (metrics, heartbeat, inventory) continue to work.
    """
    # A separate file per host avoids credential collisions when multiple
    # local agents are run from the same project directory during testing.
    from . import credentials as credential_module

    credential_module.CREDENTIALS_PATH = (
        credential_module.CREDENTIALS_DIR
        / f"{config.AGENT_ID}_{credential_module.CREDENTIALS_FILENAME}"
    )
    store = CredentialStore(config.AGENT_ID)
    credential = store.get_credential()

    if config.ENROLLMENT_MODE == "none":
        # Enrollment is disabled — only use the stored credential as-is.
        # Do not attempt to validate or re-enroll.
        if credential:
            config.AGENT_CREDENTIAL = credential
            logging.info(
                "Loaded stored credential for %s (enrollment_mode=none).",
                config.AGENT_ID,
            )
        else:
            logging.warning(
                "No stored credential found for %s and enrollment_mode=none. "
                "Authenticated endpoints will return 401 until the agent is enrolled.",
                config.AGENT_ID,
            )
        return

    if credential and await store.authenticate(credential, config.SERVER_URL):
        config.AGENT_CREDENTIAL = credential
        return
    if credential:
        logging.warning("Saved agent credential was rejected by the server; attempting re-enrollment.")

    enrollment_token = os.getenv("NETPULSE_ENROLLMENT_TOKEN")
    if not enrollment_token:
        raise RuntimeError(
            "No saved agent credential and NETPULSE_ENROLLMENT_TOKEN is not set. "
            "Generate an enrollment token in the dashboard/backend and retry."
        )

    result = await store.enroll(enrollment_token, config.SERVER_URL)
    if not result or not result.get("credential"):
        raise RuntimeError("Agent enrollment failed; check the backend log and enrollment token.")
    config.AGENT_CREDENTIAL = result["credential"]


def main() -> None:
    """Prepare authentication, then run the monitoring agent."""
    logging.basicConfig(level=getattr(logging, config.LOG_LEVEL, logging.INFO))

    # Show the JEA consent dialog on Windows before starting the agent,
    # so the administrator can explicitly approve remote administration.
    _launch_jea_consent_if_needed()

    try:
        asyncio.run(_prepare_credentials())
    except Exception as exc:
        logging.error("Agent startup aborted: %s", exc)
        raise SystemExit(2) from exc

    agent = Agent(agent_id=config.AGENT_ID)
    agent.setup_logging()
    agent.run()


if __name__ == "__main__":
    main()
