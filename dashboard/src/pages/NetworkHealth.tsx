import { useCallback, useEffect, useState } from 'react';
import { liveDataSource } from '../data/api/client';
import type { Host } from '../data/types';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge } from '../components/ui/PagePrimitives';

interface NetRow { host: Host; rx: number | null; tx: number | null; latency: number | null; loss: number | null; gateway: number | null; dns: number | null }

function latestInterfaceTotal(points: { value: number; timestamp: number; dimensions: Record<string, string> }[]) {
  if (points.length === 0) return null;
  const latestByInterface = new Map<string, { value: number; timestamp: number }>();
  for (const point of points) {
    const key = point.dimensions?.interface ?? 'host';
    const previous = latestByInterface.get(key);
    if (!previous || point.timestamp >= previous.timestamp) latestByInterface.set(key, point);
  }
  return [...latestByInterface.values()].reduce((total, point) => total + point.value, 0);
}
export default function NetworkHealth() {
  const [rows, setRows] = useState<NetRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const refresh = useCallback(async () => {
    try {
      const hosts = await liveDataSource.listHosts();
      const result = await Promise.all(hosts.map(async host => {
        const ids = ['net.rx', 'net.tx', 'probe.latency', 'probe.loss', 'probe.gateway', 'probe.dns'];
        const values = await Promise.all(ids.map(async id => {
          const response = await liveDataSource.getHostMetrics(host.host_id, id, 200);
          if (id === 'net.rx' || id === 'net.tx') return latestInterfaceTotal(response.points);
          return response.points.at(-1)?.value ?? null;
        }));
        return { host, rx: values[0], tx: values[1], latency: values[2], loss: values[3], gateway: values[4], dns: values[5] };
      }));
      setRows(result); setError(null);
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to read network metrics'); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 10000); return () => window.clearInterval(timer); }, [refresh]);
  if (loading) return <LoadingState label="Checking host network health…" />;
  return <div><PageHeader title="Network health" description="Per-host throughput, latency, packet loss, gateway and DNS signals." />{error && <div className="mb-4"><ErrorState message={error} onRetry={() => void refresh()} /></div>}<Panel title="Network health by host" subtitle="Values are the most recent samples stored by the backend.">
    {rows.length === 0 ? <EmptyState title="No network telemetry yet" description="Hosts will appear here after their agents submit network and probe metrics." /> : <div className="overflow-x-auto"><table className="w-full min-w-[900px] text-left text-xs"><thead className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]"><tr>{['HOST','STATUS','RX (B/S)','TX (B/S)','LATENCY (MS)','LOSS (%)','GATEWAY','DNS'].map(label => <th key={label} className="px-3 py-3 font-medium">{label}</th>)}</tr></thead><tbody>{rows.map(row => <tr key={row.host.host_id} className="border-b border-[var(--color-border)]/70"><td className="px-3 py-3"><div className="font-medium">{row.host.hostname}</div><div className="mt-1 font-mono text-[10px] text-[var(--color-text-muted)]">{row.host.host_id}</div></td><td className="px-3 py-3"><StatusBadge status={row.host.status} /></td><td className="px-3 py-3 font-mono">{row.rx?.toFixed(1) ?? '—'}</td><td className="px-3 py-3 font-mono">{row.tx?.toFixed(1) ?? '—'}</td><td className="px-3 py-3 font-mono">{row.latency?.toFixed(2) ?? '—'}</td><td className="px-3 py-3 font-mono">{row.loss?.toFixed(1) ?? '—'}</td><td className="px-3 py-3">{row.gateway == null ? '—' : <StatusBadge status={row.gateway > 0 ? 'reachable' : 'unreachable'} />}</td><td className="px-3 py-3">{row.dns == null ? '—' : <StatusBadge status={row.dns > 0 ? 'resolved' : 'failed'} />}</td></tr>)}</tbody></table></div>}
  </Panel></div>;
}
