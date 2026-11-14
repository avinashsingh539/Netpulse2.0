import { useCallback, useEffect, useState } from 'react';
import { liveDataSource } from '../data/api/client';
import type { Host, MetricPointResponse } from '../data/types';
import TimeSeriesPanel from '../charts/TimeSeriesPanel';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge } from '../components/ui/PagePrimitives';

const METRICS = [
  { id: 'cpu.total', label: 'CPU utilization', color: '#5B8DEF' },
  { id: 'mem.used_pct', label: 'Memory utilization', color: '#A78BFA' },
  { id: 'disk.used_pct', label: 'Disk utilization', color: '#F5A524' },
  { id: 'probe.latency', label: 'Probe latency', color: '#EC4899' },
];
export default function LiveMonitoring() {
  const [hosts, setHosts] = useState<Host[]>([]);
  const [selected, setSelected] = useState('');
  const [data, setData] = useState<Record<string, MetricPointResponse[]>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const refresh = useCallback(async () => {
    try {
      const hostList = await liveDataSource.listHosts();
      setHosts(hostList);
      const hostId = selected || hostList[0]?.host_id;
      if (!hostId) { setData({}); setSelected(''); setError(null); return; }
      if (hostId !== selected) setSelected(hostId);
      const pairs = await Promise.all(METRICS.map(async metric => [metric.id, (await liveDataSource.getHostMetrics(hostId, metric.id, 120)).points] as const));
      setData(Object.fromEntries(pairs));
      setError(null);
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to load live telemetry'); }
    finally { setLoading(false); }
  }, [selected]);
  useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 5000); return () => window.clearInterval(timer); }, [refresh]);
  if (loading) return <LoadingState label="Connecting to live telemetry…" />;
  return <div><PageHeader title="Live monitoring" description="Time-series samples from the selected enrolled host." />{error && <div className="mb-4"><ErrorState message={error} onRetry={() => void refresh()} /></div>}
    {hosts.length === 0 ? <EmptyState title="No hosts are reporting" description="Start an enrolled NetPulse agent to begin collecting live metrics." /> : <><div className="mb-4 flex flex-wrap gap-2">{hosts.map(host => <button key={host.host_id} onClick={() => setSelected(host.host_id)} className={`rounded-md border px-3 py-2 text-xs ${selected === host.host_id ? 'border-[var(--color-accent)] bg-[var(--color-accent-bg)] text-[var(--color-accent)]' : 'border-[var(--color-border)] text-[var(--color-text-secondary)]'}`}>{host.hostname} <span className="ml-1"><StatusBadge status={host.status} /></span></button>)}</div><div className="grid grid-cols-1 gap-4 lg:grid-cols-2">{METRICS.map(metric => <Panel key={metric.id} title={metric.label} subtitle={`${data[metric.id]?.length ?? 0} samples`}><TimeSeriesPanel series={[{ name: metric.label, color: metric.color, data: (data[metric.id] ?? []).map(point => ({ timestamp: point.timestamp, value: point.value })) }]} range={{ start: Date.now() - 30 * 60_000, end: Date.now() }} height={220} /></Panel>)}</div></>}
  </div>;
}
