# Contributing to NetPulse 2.0

Thank you for your interest in contributing to NetPulse 2.0.

This is an academic project currently in demo/staging state. The guidelines below ensure contributions maintain code quality and project integrity.

---

## Table of Contents

- [Getting Started](#getting-started)
- [Development Setup](#development-setup)
- [Project Structure](#project-structure)
- [Contribution Guidelines](#contribution-guidelines)
- [Code Style](#code-style)
- [Testing Requirements](#testing-requirements)
- [Pull Request Process](#pull-request-process)
- [Security](#security)
- [Known Limitations](#known-limitations)

---

## Getting Started

Before contributing, read the full [README](./README.md) — especially:
- The [Architecture](./README.md#architecture) section
- The [Known Limitations](./README.md#known-limitations) section
- The [Security Considerations](./README.md#security-considerations) section

Do not submit PRs that claim unimplemented features work, that remove honest limitation disclosures, or that add unreviewed security-sensitive code.

---

## Development Setup

```powershell
# 1. Clone the repository
git clone <repo-url>
cd NetPulse_2_0_Corrected

# 2. Create the Python virtual environment
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# 3. Install frontend dependencies
cd dashboard
npm ci
cd ..

# 4. Set required environment variables (see .env.example)
$env:NETPULSE_DB_V2_PATH = "netpulse2.db"
$env:NETPULSE_ENROLLMENT_TOKEN_SECRET = (python -c "import secrets; print(secrets.token_urlsafe(48))")
$env:NETPULSE_DASHBOARD_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(32))")

# 5. Start backend
python -m uvicorn server.main_v2:app --host 127.0.0.1 --port 8000

# 6. Start dashboard (new terminal)
cd dashboard && npm run dev
```

---

## Project Structure

```
agent_v2/           Python monitoring agent (V2)
server/             FastAPI backend (V2 entry point: server.main_v2)
dashboard/          React + TypeScript frontend
tests/              Backend integration tests
docs/               Architecture notes, protocol spec, JEA guide, presentation
images/             README screenshot assets
scripts/            JEA installer PowerShell scripts
```

**Active V2 entry points only:**
- Backend: `python -m uvicorn server.main_v2:app`
- Agent: `python -m agent_v2.main`
- Dashboard: `npm run dev` (from `dashboard/`)

Do not modify the V1 modules (`server/main.py`, `agent/`) unless explicitly fixing a V1 bug.

---

## Contribution Guidelines

### What is welcome

- Bug fixes in `agent_v2/`, `server/main_v2.py`, or `dashboard/`
- New or improved tests with clear descriptions of what they verify
- Documentation improvements (accuracy corrections, clarity)
- Dependency updates with justification

### What requires discussion first (open an issue)

- New API endpoints or schema changes
- New collector types or metric IDs
- Dashboard page additions
- Changes to the authentication or enrollment model
- Any JEA-related changes (requires security review)

### What is not welcome

- Features that claim to be implemented but are not tested
- Fabricated performance benchmarks or test results
- Removal of honest limitation disclosures from README or docs
- Changes that break existing tests without a clear reason
- Hardcoded secrets, tokens, credentials, or personal data
- Changes to `requirements.txt` package versions without a clear bug/security reason

---

## Code Style

### Python

- Python 3.11+ syntax
- Type annotations on all function signatures
- Docstrings on all classes and public methods
- Exceptions: use the `Never raises` / `Never exposes` pattern in collectors (let the scheduler handle them)
- Private metric collection constants: ALL_CAPS class attributes in collector classes
- No `print()` — use `logging`

```python
# Good
def collect(self) -> list[dict[str, Any]]:
    """Collect CPU metrics. Never raises to caller."""
    points = []
    try:
        total = psutil.cpu_percent(interval=0.1)
        points.append(self._build_metric("cpu.total", total, "percent"))
    except Exception as exc:
        self._log_error(exc, "cpu.percent")
    return points
```

### TypeScript / React

- Functional components with explicit prop types
- TanStack Query for all server state
- No inline style attributes — use Tailwind classes
- ECharts via the `echart-wrapper.tsx` abstraction
- Error boundaries around all chart components

### Git commits

- Use imperative mood: `Fix`, `Add`, `Update`, `Remove`
- Reference the affected module: `agent_v2: Fix probe jitter calculation`
- One logical change per commit

---

## Testing Requirements

All PRs must pass existing tests and include tests for new behaviour.

### Running tests

```powershell
# Backend + agent
.\.venv\Scripts\Activate.ps1
python -m compileall -q server agent_v2
python -m pytest tests -q
python -m pytest agent_v2/tests -q

# Frontend
cd dashboard
npm test

# Frontend build
cd dashboard
npm run build
```

### Test file locations

| Test type | Location |
|---|---|
| Backend integration | `tests/` |
| Agent unit | `agent_v2/tests/` |
| Frontend unit | `dashboard/src/**/*.test.tsx` |
| Frontend E2E | `dashboard/e2e/` |

New tests must follow the existing naming convention (`test_<module>_<behaviour>.py` / `.test.tsx`).

---

## Pull Request Process

1. Fork the repository and create a feature branch from `main`.
2. Make your changes — keep commits focused.
3. Run all tests locally and confirm they pass.
4. Update the README if the change affects documented behaviour or configuration.
5. Open a PR with a clear description: what changed, why, and how to test it.
6. Do not add screenshots unless they accurately reflect implemented behaviour.

PRs will not be merged if:
- Any test fails
- Hardcoded secrets or credentials are present
- The PR claims functionality that tests do not verify
- Known limitations have been removed without being resolved

---

## Security

### Never commit

- Real API tokens or secrets
- Actual credentials or passwords
- Database files (`.db`, `.db-wal`, `.db-shm`)
- Agent credential files (`.netpulse_agent/`)
- Local `.env` files

### Sensitive changes

Changes affecting authentication, enrollment, JEA, or the credentials store require explicit security review before merging. Open an issue first.

If you discover a security vulnerability, please report it privately rather than opening a public issue.

---

## Known Limitations

Contributing does not remove these known limitations unless the underlying issue is fully resolved:

- No TLS/HTTPS — HTTP only
- No multi-user RBAC
- JEA implementation is experimental and not release-validated
- Retention deletion worker not running
- Vite dev server not production-hardened

If your PR resolves one of these, include a clear explanation and the tests that verify the fix.

---

## Questions

For questions about the architecture, open a GitHub Discussion. For bug reports, open a GitHub Issue with:
- Python version and OS
- Exact error message and stack trace
- Minimal reproduction steps
- Relevant environment variable configuration (without actual secret values)
