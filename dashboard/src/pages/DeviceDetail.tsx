import { useCallback, useEffect, useMemo, useState } from 'react';
import { ArrowLeft, RefreshCw } from 'lucide-react';
import { Link, useParams } from 'react-router-dom';
import { liveDataSource } from '../data/api/client';
import type { DiskPartition, Host, MetricPointResponse, ProcessSnapshot } from '../data/types';
import TimeSeriesPanel from '../charts/TimeSeriesPanel';
import CpuHeatmap from '../charts/CpuHeatmap';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge, formatTimestamp } from '../components/ui/PagePrimitives';
import { ChartErrorBoundary } from '../components/ui/ChartErrorBoundary';

const METRICS = [
  { id: 'cpu.total', label: 'CPU utilization', unit: '%' , color: '#5B8DEF' },
  { id: 'mem.used_pct', label: 'Memory utilization', unit: '%', color: '#A78BFA' },
  { id: 'disk.used_pct', label: 'Disk utilization', unit: '%', color: '#F5A524' },
  { id: 'net.rx', label: 'Network receive', unit: 'B/s', color: '#38BDF8' },
  { id: 'net.tx', label: 'Network transmit', unit: 'B/s', color: '#2DD4BF' },
  { id: 'probe.latency', label: 'Probe latency', unit: 'ms', color: '#EC4899' },
];

export default function DeviceDetail() {
  const { agentId = '' } = useParams();
  const [host, setHost] = useState<Host | null>(null);
  const [metrics, setMetrics] = useState<Record<string, MetricPointResponse[]>>({});
  const [processes, setProcesses] = useState<ProcessSnapshot[]>([]);
  const [coreMetrics, setCoreMetrics] = useState<MetricPointResponse[]>([]);
  const [interfaces, setInterfaces] = useState<Record<string, unknown>[]>([]);
  const [partitions, setPartitions] = useState<DiskPartition[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!agentId) return;
    try {
      const [nextHost, nextMetrics, nextCores, nextProcesses, nextInterfaces, nextPartitions] = await Promise.all([
        liveDataSource.getHost(agentId),
        Promise.all(METRICS.map(async metric => {
          const response = await liveDataSource.getHostMetrics(agentId, metric.id, 120);
          return [metric.id, response.points] as const;
        })),
        liveDataSource.getHostMetrics(agentId, 'cpu.core', 500).then(response => response.points),
        liveDataSource.listProcessSnapshots(agentId),
        fetch(`/api/v2/hosts/${encodeURIComponent(agentId)}/interfaces`).then(async response => {
          if (!response.ok) throw new Error(`Interface API returned ${response.status}`);
          return response.json() as Promise<Record<string, unknown>[]>;
        }),
        liveDataSource.listPartitions(agentId),
      ]);
      setHost(nextHost);
      setMetrics(Object.fromEntries(nextMetrics));
      setCoreMetrics(nextCores);
      setProcesses(nextProcesses);
      setInterfaces(nextInterfaces);
      setPartitions(nextPartitions);
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Failed to load host details');
    } finally { setLoading(false); }
  }, [agentId]);

  useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 10000); return () => window.clearInterval(timer); }, [refresh]);
  if (loading) return <LoadingState label="Loading host telemetry…" />;
  if (error && !host) return <ErrorState message={error} onRetry={() => void refresh()} />;
  if (!host) return <EmptyState title="Host not found" description="The requested host is not present in the V2 inventory." />;

  const aggregatePoints = (points: MetricPointResponse[]) => {
    const byTimestamp = new Map<number, number>();
    for (const point of points) {
      const bucket = Math.floor(point.timestamp / 1000) * 1000;
      byTimestamp.set(bucket, (byTimestamp.get(bucket) ?? 0) + point.value);
    }
    return [...byTimestamp.entries()].sort((a, b) => a[0] - b[0]).map(([timestamp, value]) => ({ timestamp, value }));
  };
  const metricPoints = (metricId: string) => metrics[metricId] ?? [];
  const displayedPoints = (metricId: string) => (metricId === 'net.rx' || metricId === 'net.tx')
    ? aggregatePoints(metricPoints(metricId))
    : metricPoints(metricId).map(point => ({ timestamp: point.timestamp, value: point.value }));
  const latestValue = (metricId: string) => displayedPoints(metricId).at(-1)?.value;
  const seriesFor = (metric: typeof METRICS[number]) => [{ name: metric.label, color: metric.color, data: displayedPoints(metric.id) }];
  const coreHeatmapData = coreMetrics.map(point => ({
    timestamp: point.timestamp,
    core: Number(point.dimensions?.core ?? 0),
    value: point.value,
  })).filter(point => Number.isFinite(point.core));
  // Use a 2-hour rolling window so recent data is always visible.
  // useMemo stabilises the object reference so TimeSeriesPanel's useMemo
  // doesn't recompute on every render tick.
  const chartRange = useMemo(
    () => ({ start: Date.now() - 2 * 60 * 60_000, end: Date.now() + 60_000 }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [metrics, coreMetrics], // recalculate when new data arrives
  );
  return <div>
    <div className="mb-4"><Link to="/devices" className="inline-flex items-center gap-2 text-xs text-[var(--color-text-secondary)] hover:text-[var(--color-accent)]"><ArrowLeft className="h-3.5 w-3.5" />Back to hosts</Link></div>
    <PageHeader title={host.hostname} description={`${host.host_id}${host.last_ip ? ` · ${host.last_ip}` : ''}`} action={<div className="flex items-center gap-3"><StatusBadge status={host.status} /><button onClick={() => void refresh()} className="inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)]"><RefreshCw className="h-3.5 w-3.5" />Refresh</button></div>} />
    {error && <div className="mb-4"><ErrorState message={`Refresh failed: ${error}`} onRetry={() => void refresh()} /></div>}
    <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4"><div className="panel"><p className="text-xs text-[var(--color-text-muted)]">CPU</p><p className="mt-2 font-mono text-2xl">{latestValue('cpu.total')?.toFixed(1) ?? '—'}<span className="text-sm text-[var(--color-text-muted)]">%</span></p></div><div className="panel"><p className="text-xs text-[var(--color-text-muted)]">Memory</p><p className="mt-2 font-mono text-2xl">{latestValue('mem.used_pct')?.toFixed(1) ?? '—'}<span className="text-sm text-[var(--color-text-muted)]">%</span></p></div><div className="panel"><p className="text-xs text-[var(--color-text-muted)]">Disk</p><p className="mt-2 font-mono text-2xl">{latestValue('disk.used_pct')?.toFixed(1) ?? '—'}<span className="text-sm text-[var(--color-text-muted)]">%</span></p></div><div className="panel"><p className="text-xs text-[var(--color-text-muted)]">Last seen</p><p className="mt-2 text-sm">{formatTimestamp(host.last_seen)}</p></div></div>
    <div className="mb-4 grid grid-cols-1 gap-4 lg:grid-cols-2">{METRICS.map(metric => <Panel key={metric.id} title={metric.label} subtitle={`Latest: ${latestValue(metric.id)?.toFixed(2) ?? '—'} ${metric.unit}`}><ChartErrorBoundary chartName={metric.label}><TimeSeriesPanel series={seriesFor(metric)} range={chartRange} height={190} emptyMessage="No samples received yet" /></ChartErrorBoundary></Panel>)}</div>
    <div className="mb-4"><Panel title="CPU per-core utilization" subtitle="Per-core samples identified by the agent's core dimension"><ChartErrorBoundary chartName="CPU Heatmap">{coreHeatmapData.length === 0 ? <EmptyState title="No per-core samples yet" description="Per-core CPU points will appear after the CPU collector completes its next cycle." /> : <CpuHeatmap data={coreHeatmapData} height={Math.max(160, Math.min(360, 90 + new Set(coreHeatmapData.map(point => point.core)).size * 22))} />}</ChartErrorBoundary></Panel></div>
    <div className="mb-4"><Panel title="Disk partitions" subtitle="Latest volume capacity and usage inventory">{partitions.length === 0 ? <EmptyState title="No disk inventory reported" description="Disk partition inventory is refreshed independently of the time-series metrics." /> : <div className="overflow-x-auto"><table className="w-full min-w-[560px] text-left text-xs"><thead className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]"><tr><th className="px-2 py-2">MOUNT</th><th className="px-2 py-2">DEVICE</th><th className="px-2 py-2 text-right">USED</th><th className="px-2 py-2 text-right">FREE</th><th className="px-2 py-2 text-right">USED %</th></tr></thead><tbody>{partitions.map(partition => <tr key={`${partition.device}-${partition.mountpoint}`} className="border-b border-[var(--color-border)]/70"><td className="px-2 py-2 font-mono">{partition.mountpoint}</td><td className="px-2 py-2">{partition.device}</td><td className="px-2 py-2 text-right">{(partition.used_bytes / 1073741824).toFixed(2)} GB</td><td className="px-2 py-2 text-right">{(partition.free_bytes / 1073741824).toFixed(2)} GB</td><td className="px-2 py-2 text-right font-mono">{partition.used_pct.toFixed(1)}%</td></tr>)}</tbody></table></div>}</Panel></div>
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1.4fr_1fr]"><Panel title="Top processes" subtitle="Latest process snapshot ordered by CPU and memory"><div className="overflow-x-auto">{processes.length === 0 ? <EmptyState title="No process snapshot yet" description="Process data is collected on the configured process interval." /> : <table className="w-full min-w-[460px] text-left text-xs"><thead className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]"><tr><th className="px-2 py-2">PID</th><th className="px-2 py-2">PROCESS</th><th className="px-2 py-2 text-right">CPU</th><th className="px-2 py-2 text-right">MEMORY</th><th className="px-2 py-2 text-right">THREADS</th></tr></thead><tbody>{processes.map(proc => <tr key={`${proc.pid}-${proc.start_time ?? 'na'}`} className="border-b border-[var(--color-border)]/70"><td className="px-2 py-2 font-mono">{proc.pid}</td><td className="px-2 py-2">{proc.name}</td><td className="px-2 py-2 text-right font-mono">{proc.cpu_pct?.toFixed(1) ?? '—'}%</td><td className="px-2 py-2 text-right font-mono">{proc.mem_bytes == null ? '—' : `${(proc.mem_bytes / 1048576).toFixed(1)} MB`}</td><td className="px-2 py-2 text-right font-mono">{proc.threads ?? '—'}</td></tr>)}</tbody></table>}</div></Panel>
      <Panel title="Network interfaces" subtitle="Latest inventory reported by this host">{interfaces.length === 0 ? <EmptyState title="No interfaces reported" /> : <div className="space-y-2">{interfaces.map((iface, index) => <div key={`${String(iface.interface_name)}-${index}`} className="rounded-md border border-[var(--color-border)] p-3"><div className="flex items-center justify-between gap-2"><span className="text-xs font-medium">{String(iface.interface_name ?? 'Unknown interface')}</span><span className="text-[10px] text-[var(--color-text-muted)]">{String(iface.interface_type ?? 'unknown')}</span></div><p className="mt-1 font-mono text-[10px] text-[var(--color-text-secondary)]">{Array.isArray(iface.ip_addresses) ? iface.ip_addresses.join(', ') : 'No IP address'}</p></div>)}</div>}</Panel></div>
  </div>;
}
