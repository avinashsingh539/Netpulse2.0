import { useCallback, useEffect, useMemo, useState } from 'react';
import { Layers, RefreshCw, Server } from 'lucide-react';
import { Link } from 'react-router-dom';
import { liveDataSource } from '../../data/api/client';
import type { Host, Subnet } from '../../data/types';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge } from '../../components/ui/PagePrimitives';

export function SubnetDashboard() {
  const [subnets, setSubnets] = useState<Subnet[]>([]);
  const [hosts, setHosts] = useState<Host[]>([]);
  const [selectedId, setSelectedId] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [nextSubnets, nextHosts] = await Promise.all([liveDataSource.listSubnets(), liveDataSource.listHosts()]);
      setSubnets(nextSubnets);
      setHosts(nextHosts);
      setSelectedId(current => current || nextSubnets[0]?.id || '');
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to load subnet inventory.');
    } finally { setLoading(false); }
  }, []);

  useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 10000); return () => window.clearInterval(timer); }, [refresh]);

  const selected = subnets.find(subnet => subnet.id === selectedId) ?? null;
  const subnetHosts = useMemo(() => hosts.filter(host => host.subnet_id === selectedId), [hosts, selectedId]);
  const counts = useMemo(() => ({
    online: subnetHosts.filter(host => host.status === 'online').length,
    stale: subnetHosts.filter(host => host.status === 'stale').length,
    offline: subnetHosts.filter(host => host.status === 'offline').length,
    unknown: subnetHosts.filter(host => host.status === 'unknown').length,
  }), [subnetHosts]);

  if (loading) return <LoadingState label="Loading subnet inventory…" />;
  return <div>
    <PageHeader title="Subnet inventory" description="Group monitored hosts by configured network segment." action={<button onClick={() => void refresh()} className="inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]"><RefreshCw className="h-3.5 w-3.5" />Refresh</button>} />
    {error && <div className="mb-4"><ErrorState message={error} onRetry={() => void refresh()} /></div>}
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[340px_minmax(0,1fr)]">
      <Panel title="Configured subnets" subtitle={`${subnets.length} subnet records`}>
        {subnets.length === 0 ? <EmptyState title="No subnets configured" description="Subnet groups appear when configured in the NetPulse inventory." /> : <div className="space-y-2">{subnets.map(subnet => {
          const members = hosts.filter(host => host.subnet_id === subnet.id);
          const active = selectedId === subnet.id;
          return <button key={subnet.id} onClick={() => setSelectedId(subnet.id)} className={`w-full rounded-lg border p-3 text-left transition-colors ${active ? 'border-[var(--color-accent)] bg-[var(--color-accent-bg)]' : 'border-[var(--color-border)] hover:bg-[var(--color-hover)]'}`}>
            <div className="flex items-center justify-between gap-2"><span className="text-sm font-semibold">{subnet.name}</span><span className="font-mono text-[10px] text-[var(--color-text-muted)]">{members.length} hosts</span></div>
            <div className="mt-1 flex items-center gap-2 text-xs text-[var(--color-text-secondary)]"><Layers className="h-3 w-3" />{subnet.cidr}</div>
            <div className="mt-2 flex gap-2 text-[10px]"><span className="text-[var(--color-success)]">{members.filter(host => host.status === 'online').length} online</span><span className="text-[var(--color-warning)]">{members.filter(host => host.status === 'stale').length} stale</span><span className="text-[var(--color-critical)]">{members.filter(host => host.status === 'offline').length} offline</span></div>
          </button>;
        })}</div>}
      </Panel>
      <Panel title={selected?.name ?? 'Select a subnet'} subtitle={selected ? `${selected.cidr}${selected.description ? ` · ${selected.description}` : ''}` : 'Choose a subnet to inspect its hosts.'}>
        {!selected ? <EmptyState title="No subnet selected" /> : <>
          <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
            {[['Total hosts', subnetHosts.length, Server], ['Online', counts.online, Server], ['Stale', counts.stale, Layers], ['Offline', counts.offline + counts.unknown, Layers]].map(([label, value, Icon]) => {
              const MetricIcon = Icon as typeof Server;
              return <div key={String(label)} className="rounded-lg border border-[var(--color-border)] p-3"><div className="flex items-center gap-2 text-xs text-[var(--color-text-muted)]"><MetricIcon className="h-3.5 w-3.5" />{String(label)}</div><div className="mt-2 font-mono text-2xl font-semibold">{String(value)}</div></div>;
            })}
          </div>
          {subnetHosts.length === 0 ? <EmptyState title="No hosts assigned" description="Hosts are associated with a subnet through their inventory record." /> : <div className="overflow-x-auto"><table className="w-full min-w-[620px] text-left text-xs"><thead className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]"><tr><th className="px-3 py-3">HOST</th><th className="px-3 py-3">STATUS</th><th className="px-3 py-3">LAST IP</th><th className="px-3 py-3">LAST SEEN</th></tr></thead><tbody>{subnetHosts.map(host => <tr key={host.host_id} className="border-b border-[var(--color-border)]/70"><td className="px-3 py-3"><Link to={`/devices/${encodeURIComponent(host.host_id)}`} className="font-medium text-[var(--color-accent)] hover:underline">{host.hostname}</Link><div className="mt-1 font-mono text-[10px] text-[var(--color-text-muted)]">{host.host_id}</div></td><td className="px-3 py-3"><StatusBadge status={host.status} /></td><td className="px-3 py-3 font-mono">{host.last_ip ?? '—'}</td><td className="px-3 py-3 text-[var(--color-text-secondary)]">{host.last_seen ? new Date(host.last_seen).toLocaleString() : '—'}</td></tr>)}</tbody></table></div>}
        </>}
      </Panel>
    </div>
  </div>;
}

export default SubnetDashboard;
