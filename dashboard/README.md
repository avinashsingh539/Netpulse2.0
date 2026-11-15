# NetPulse 2.0 Dashboard

The React/TypeScript dashboard is part of the NetPulse 2.0 V2 application. For prerequisites, backend configuration, enrollment, and security limitations, see the [root README](../README.md) and [Windows server setup](../SERVER_SETUP_WINDOWS.md).

## Development

From this directory, with a supported Node.js version installed:

```powershell
npm ci
npm run dev
```

The Vite development server listens on port `5173` and proxies `/api` requests to the local V2 backend at `http://127.0.0.1:8000`. Sign in with the backend's `NETPULSE_DASHBOARD_TOKEN`.

## Build and tests

```powershell
npm run build
npm test
npm run lint
```

The Vite development server is intended for local/trusted-network staging and is not a production web server.
