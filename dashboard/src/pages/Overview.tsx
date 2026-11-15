import { useCallback, useEffect, useState } from 'react';
import { Activity, AlertTriangle, Monitor, RefreshCw, Server, Wifi } from 'lucide-react';
import { Link } from 'react-router-dom';
import { liveDataSource } from '../data/api/client';
import type { Alert, FleetSummary, Host } from '../data/types';
import { formatTime } from '../data/format';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge, formatTimestamp } from '../components/ui/PagePrimitives';

function Kpi({ label, value, icon: Icon, tone }: { label: string; value: number | string; icon: typeof Monitor; tone: string }) {
  return <div className="panel flex items-center justify-between gap-4"><div><p className="text-xs text-[var(--color-text-secondary)]">{label}</p><p className="mt-2 font-mono text-2xl font-semibold text-[var(--color-text)]">{value}</p></div><div className={`rounded-lg p-3 ${tone}`}><Icon className="h-5 w-5" /></div></div>;
}

export default function Overview() {
  const [summary, setSummary] = useState<FleetSummary | null>(null);
  const [hosts, setHosts] = useState<Host[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<number | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [nextSummary, nextHosts, nextAlerts] = await Promise.all([
        liveDataSource.fleetSummary(), liveDataSource.listHosts(), liveDataSource.listAlerts(),
      ]);
      setSummary(nextSummary);
      setHosts(nextHosts);
      setAlerts(nextAlerts);
      setUpdatedAt(Date.now());
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to reach the NetPulse API.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 5000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  if (loading) return <LoadingState label="Loading live fleet telemetry…" />;
  if (error && !summary) return <ErrorState message={error} onRetry={() => void refresh()} />;

  return <div>
    <PageHeader title="Fleet overview" description="Live infrastructure health from enrolled NetPulse agents." action={<button onClick={() => void refresh()} className="inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]"><RefreshCw className="h-3.5 w-3.5" />Refresh</button>} />
    {error && <div className="mb-4"><ErrorState message={`Refresh failed: ${error}`} onRetry={() => void refresh()} /></div>}
    <div className="mb-6 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <Kpi label="Monitored hosts" value={summary?.total_hosts ?? hosts.length} icon={Monitor} tone="bg-[var(--color-accent-bg)] text-[var(--color-accent)]" />
      <Kpi label="Online" value={summary?.online_hosts ?? 0} icon={Wifi} tone="bg-[var(--color-success-bg)] text-[var(--color-success)]" />
      <Kpi label="Offline" value={(summary?.offline_hosts ?? 0) + (summary?.stale_hosts ?? 0)} icon={Server} tone="bg-[var(--color-warning-bg)] text-[var(--color-warning)]" />
      <Kpi label="Active alerts" value={summary?.active_alerts ?? 0} icon={AlertTriangle} tone="bg-[var(--color-critical-bg)] text-[var(--color-critical)]" />
    </div>
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1.5fr_1fr]">
      <Panel title="Host inventory" subtitle={`Last refreshed ${updatedAt ? formatTime(updatedAt) : '—'}`}>
        {hosts.length === 0 ? <EmptyState title="No agents enrolled" description="Create an enrollment token and start a NetPulse agent to populate the fleet." /> : <div className="overflow-x-auto"><table className="w-full min-w-[560px] text-left text-xs"><thead className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]"><tr><th className="px-3 py-3 font-medium">HOST</th><th className="px-3 py-3 font-medium">STATUS</th><th className="px-3 py-3 font-medium">SUBNET</th><th className="px-3 py-3 font-medium">LAST SEEN</th></tr></thead><tbody>{hosts.map(host => <tr key={host.host_id} className="border-b border-[var(--color-border)]/70 hover:bg-[var(--color-hover)]/50"><td className="px-3 py-3"><Link className="font-medium text-[var(--color-accent)] hover:underline" to={`/devices/${encodeURIComponent(host.host_id)}`}>{host.hostname}</Link><div className="mt-1 font-mono text-[10px] text-[var(--color-text-muted)]">{host.host_id}</div></td><td className="px-3 py-3"><StatusBadge status={host.status} /></td><td className="px-3 py-3 font-mono text-[var(--color-text-secondary)]">{host.subnet_id ?? 'Unassigned'}</td><td className="px-3 py-3 text-[var(--color-text-secondary)]">{formatTimestamp(host.last_seen)}</td></tr>)}</tbody></table></div>}
      </Panel>
      <Panel title="Recent alerts" subtitle={`${alerts.length} persisted alert records`}>
        {alerts.length === 0 ? <EmptyState title="No alerts recorded" description="Alert records will appear here when alert rules generate incidents." /> : <div className="space-y-2">{alerts.slice(0, 8).map(alert => <div key={alert.id} className="rounded-md border border-[var(--color-border)] p-3"><div className="flex items-center justify-between gap-2"><span className="text-xs font-semibold text-[var(--color-text)]">{alert.title || alert.code}</span><StatusBadge status={alert.status} /></div><div className="mt-1 flex items-center justify-between gap-2 text-[10px] text-[var(--color-text-muted)]"><span className="font-mono">{alert.host_id}</span><span>{formatTimestamp(alert.created_at)}</span></div></div>)}</div>}
      </Panel>
    </div>
    <p className="mt-4 flex items-center gap-2 text-[10px] text-[var(--color-text-muted)]"><Activity className="h-3 w-3" />Data source: NetPulse V2 API · auto-refresh: 5 seconds</p>
  </div>;
}
