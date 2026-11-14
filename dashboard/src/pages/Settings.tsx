import { PageHeader, Panel } from '../components/ui/PagePrimitives';
export default function Settings() {
  return <div><PageHeader title="Settings & system information" description="Configuration reference for this local NetPulse installation." />
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2"><Panel title="Architecture"><dl className="space-y-3 text-xs"><div className="flex justify-between gap-4"><dt className="text-[var(--color-text-muted)]">Dashboard</dt><dd>React · TypeScript · Vite</dd></div><div className="flex justify-between gap-4"><dt className="text-[var(--color-text-muted)]">API</dt><dd>FastAPI · REST · V2</dd></div><div className="flex justify-between gap-4"><dt className="text-[var(--color-text-muted)]">Storage</dt><dd>SQLite · WAL</dd></div><div className="flex justify-between gap-4"><dt className="text-[var(--color-text-muted)]">Deployment model</dt><dd>Local-first</dd></div></dl></Panel>
      <Panel title="Backend configuration"><p className="text-xs leading-6 text-[var(--color-text-secondary)]">The backend reads <code>NETPULSE_DB_V2_PATH</code>, <code>NETPULSE_ENROLLMENT_TOKEN_SECRET</code>, and dashboard authentication settings from the server environment. Agent endpoints are authenticated using per-device credentials. Secrets are intentionally not displayed in the browser.</p></Panel>
      <Panel title="Data and privacy"><p className="text-xs leading-6 text-[var(--color-text-secondary)]">Process command lines are not collected by the V2 agent. Retention and collection intervals are configured on the backend and each agent. Keep database backups before upgrades and migrations.</p></Panel>
      <Panel title="Network deployment"><p className="text-xs leading-6 text-[var(--color-text-secondary)]">For multi-host operation, run the backend on the monitoring server and configure each agent with that server's LAN address. Configure firewall rules to allow the required API port only from trusted networks.</p></Panel>
    </div>
  </div>;
}
