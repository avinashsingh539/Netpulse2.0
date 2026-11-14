import { useCallback, useEffect, useMemo, useState } from 'react';
import { RefreshCw, Search } from 'lucide-react';
import { Link } from 'react-router-dom';
import { liveDataSource } from '../data/api/client';
import type { Host } from '../data/types';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge, formatTimestamp } from '../components/ui/PagePrimitives';

export default function Devices() {
  const [hosts, setHosts] = useState<Host[]>([]);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('all');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const refresh = useCallback(async () => {
    try { setHosts(await liveDataSource.listHosts()); setError(null); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Failed to load hosts'); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 5000); return () => window.clearInterval(timer); }, [refresh]);
  const filtered = useMemo(() => hosts.filter(host => (status === 'all' || host.status === status) && `${host.host_id} ${host.hostname} ${host.last_ip ?? ''}`.toLowerCase().includes(search.toLowerCase())), [hosts, search, status]);
  if (loading) return <LoadingState label="Loading hosts…" />;
  return <div><PageHeader title="Hosts" description="Enrolled devices and their current heartbeat status." action={<button onClick={() => void refresh()} className="inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)]"><RefreshCw className="h-3.5 w-3.5" />Refresh</button>} />
    {error && <div className="mb-4"><ErrorState message={error} onRetry={() => void refresh()} /></div>}
    <Panel>
      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center"><div className="relative max-w-md flex-1"><Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--color-text-muted)]" /><input value={search} onChange={event => setSearch(event.target.value)} placeholder="Search hostname, ID or IP" className="w-full rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] py-2 pl-9 pr-3 text-xs text-[var(--color-text)] outline-none focus:border-[var(--color-accent)]" /></div><select value={status} onChange={event => setStatus(event.target.value)} className="rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 py-2 text-xs text-[var(--color-text)]"><option value="all">All statuses</option><option value="online">Online</option><option value="stale">Stale</option><option value="offline">Offline</option><option value="unknown">Unknown</option></select></div>
      {filtered.length === 0 ? <EmptyState title="No matching hosts" description="Check the filter or enroll a new monitoring agent." /> : <div className="overflow-x-auto"><table className="w-full min-w-[680px] text-left text-xs"><thead className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]"><tr>{['HOST','STATUS','IP ADDRESS','SUBNET','LAST SEEN'].map(x => <th key={x} className="px-3 py-3 font-medium">{x}</th>)}</tr></thead><tbody>{filtered.map(host => <tr key={host.host_id} className="border-b border-[var(--color-border)]/70 hover:bg-[var(--color-hover)]/50"><td className="px-3 py-3"><Link to={`/devices/${encodeURIComponent(host.host_id)}`} className="font-medium text-[var(--color-accent)] hover:underline">{host.hostname}</Link><p className="mt-1 font-mono text-[10px] text-[var(--color-text-muted)]">{host.host_id}</p></td><td className="px-3 py-3"><StatusBadge status={host.status} /></td><td className="px-3 py-3 font-mono">{host.last_ip ?? '—'}</td><td className="px-3 py-3">{host.subnet_id ?? '—'}</td><td className="px-3 py-3 text-[var(--color-text-secondary)]">{formatTimestamp(host.last_seen)}</td></tr>)}</tbody></table></div>}
    </Panel>
  </div>;
}
