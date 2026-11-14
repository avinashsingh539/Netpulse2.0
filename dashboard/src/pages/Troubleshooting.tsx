import { useCallback, useEffect, useState } from 'react';
import { liveDataSource } from '../data/api/client';
import type { Diagnostic, Host } from '../data/types';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge, formatTimestamp } from '../components/ui/PagePrimitives';
export default function Troubleshooting() {
  const [hosts, setHosts] = useState<Host[]>([]);
  const [selected, setSelected] = useState('');
  const [checks, setChecks] = useState<Diagnostic[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const refresh = useCallback(async () => {
    try { const list = await liveDataSource.listHosts(); setHosts(list); const id = selected || list[0]?.host_id; if (id) { if (!selected) setSelected(id); setChecks(await liveDataSource.listDiagnostics(id)); } else setChecks([]); setError(null); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not load diagnostics'); }
    finally { setLoading(false); }
  }, [selected]);
  useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 15000); return () => window.clearInterval(timer); }, [refresh]);
  if (loading) return <LoadingState label="Loading diagnostics…" />;
  return <div><PageHeader title="Troubleshooting" description="Diagnostic records associated with monitored hosts." />{error && <div className="mb-4"><ErrorState message={error} onRetry={() => void refresh()} /></div>}<Panel title="Diagnostic checks" subtitle="Only persisted backend diagnostics are shown; recommendations are not fabricated.">
    <div className="mb-4"><select value={selected} onChange={event => setSelected(event.target.value)} className="max-w-sm rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 py-2 text-xs">{hosts.map(host => <option key={host.host_id} value={host.host_id}>{host.hostname} ({host.host_id})</option>)}</select></div>
    {checks.length === 0 ? <EmptyState title="No diagnostic records" description="The diagnostics table is currently empty for this host. Network and resource telemetry remains available in the other views." /> : <div className="space-y-2">{checks.map(check => <div key={check.id} className="flex flex-col gap-2 rounded-md border border-[var(--color-border)] p-3 sm:flex-row sm:items-center sm:justify-between"><div><p className="text-xs font-medium">{check.check_name}</p><p className="mt-1 text-xs text-[var(--color-text-secondary)]">{check.message ?? 'No additional details'}</p><p className="mt-1 text-[10px] text-[var(--color-text-muted)]">{formatTimestamp(check.timestamp)}</p></div><div className="flex gap-2"><StatusBadge status={check.result} /><StatusBadge status={check.severity} /></div></div>)}</div>}
  </Panel></div>;
}
