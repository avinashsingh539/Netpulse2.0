import { useCallback, useEffect, useMemo, useState } from 'react';
import { ArrowLeft, RefreshCw } from 'lucide-react';
import { Link, useParams } from 'react-router-dom';
import { liveDataSource } from '../data/api/client';
import type { DiskPartition, Host, MetricPointResponse, ProcessSnapshot } from '../data/types';
import TimeSeriesPanel from '../charts/TimeSeriesPanel';
import CpuHeatmap from '../charts/CpuHeatmap';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge, formatTimestamp } from '../components/ui/PagePrimitives';
import { ChartErrorBoundary } from '../components/ui/ChartErrorBoundary';

// ── Metric definitions ─────────────────────────────────────────────────────
const METRICS = [
  { id: 'cpu.total', label: 'CPU utilization', unit: '%', color: '#5B8DEF' },
  { id: 'mem.used_pct', label: 'Memory utilization', unit: '%', color: '#A78BFA' },
  // disk.used_pct is rendered per-partition (not in this list); see DISK_CHART_ID
  { id: 'net.rx', label: 'Network receive', unit: 'B/s', color: '#38BDF8' },
  { id: 'net.tx', label: 'Network transmit', unit: 'B/s', color: '#2DD4BF' },
  { id: 'probe.latency', label: 'Probe latency', unit: 'ms', color: '#EC4899' },
];

// Disk utilization is fetched separately and graphed with per-partition series
const DISK_METRIC_ID = 'disk.used_pct';
// Palette for per-partition disk series (up to 8 partitions)
const DISK_COLORS = ['#F5A524', '#38BDF8', '#2FBF71', '#EC4899', '#A78BFA', '#F0524F', '#2DD4BF', '#E8BE5A'];

// ── Time-range presets ─────────────────────────────────────────────────────
interface RangePreset {
  label: string;
  durationMs: number;
  /** How many raw samples to request from the backend for this window. */
  limit: number;
  /** Use 1-minute aggregates for ranges ≥ 6 h, 1-hour aggregates for 7 d. */
  step?: '1m' | '1h';
}

const RANGE_PRESETS: RangePreset[] = [
  { label: '30 min', durationMs: 30 * 60_000, limit: 200 },
  { label: '2 h',   durationMs: 2 * 60 * 60_000, limit: 500 },
  { label: '6 h',   durationMs: 6 * 60 * 60_000, limit: 500, step: '1m' },
  { label: '24 h',  durationMs: 24 * 60 * 60_000, limit: 500, step: '1m' },
  { label: '7 d',   durationMs: 7 * 24 * 60 * 60_000, limit: 500, step: '1h' },
];

const DEFAULT_PRESET_INDEX = 1; // 2 h

// ── KPI card ───────────────────────────────────────────────────────────────
interface KpiCardProps {
  label: string;
  value?: number;
  unit: string;
  /** Timestamp of the sample backing this value (epoch ms). */
  sampleTs?: number;
  isOffline: boolean;
}

function KpiCard({ label, value, unit, sampleTs, isOffline }: KpiCardProps) {
  const display = value?.toFixed(1) ?? '—';
  return (
    <div className="panel">
      <p className="text-xs text-[var(--color-text-muted)]">{label}</p>
      <p className="mt-2 font-mono text-2xl">
        {display}
        {value !== undefined && <span className="text-sm text-[var(--color-text-muted)]">{unit}</span>}
      </p>
      {isOffline && sampleTs !== undefined && (
        <p className="mt-1 text-[10px] text-amber-400">Last recorded {formatTimestamp(sampleTs)}</p>
      )}
      {isOffline && sampleTs === undefined && (
        <p className="mt-1 text-[10px] text-[var(--color-text-muted)]">No data</p>
      )}
    </div>
  );
}

// ── Out-of-range notice ────────────────────────────────────────────────────
interface OutOfRangeNoticeProps {
  hasHistory: boolean;
  onViewLastAvailable: () => void;
}

function OutOfRangeNotice({ hasHistory, onViewLastAvailable }: OutOfRangeNoticeProps) {
  if (!hasHistory) return null;
  return (
    <div className="mb-4 rounded-md border border-amber-500/40 bg-amber-500/5 p-3 text-xs text-amber-300">
      <span className="font-medium">No samples in the selected time range.</span>
      {' '}Historical telemetry is available.{' '}
      <button
        className="ml-1 underline hover:text-amber-100"
        onClick={onViewLastAvailable}
      >
        View last available telemetry
      </button>
    </div>
  );
}

// ── Main component ─────────────────────────────────────────────────────────
export default function DeviceDetail() {
  const { agentId = '' } = useParams();
  const [host, setHost] = useState<Host | null>(null);
  const [metrics, setMetrics] = useState<Record<string, MetricPointResponse[]>>({});
  const [diskPoints, setDiskPoints] = useState<MetricPointResponse[]>([]);
  const [processes, setProcesses] = useState<ProcessSnapshot[]>([]);
  const [coreMetrics, setCoreMetrics] = useState<MetricPointResponse[]>([]);
  const [interfaces, setInterfaces] = useState<Record<string, unknown>[]>([]);
  const [partitions, setPartitions] = useState<DiskPartition[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // ── Selected time-range preset ───────────────────────────────────────────
  const [presetIndex, setPresetIndex] = useState<number>(DEFAULT_PRESET_INDEX);

  // ── "Historical fallback" mode: when selected range has no samples but
  //    history exists, we can jump to the most recent available data.
  //    This state stores the adjusted range, or null when not active.
  const [historicalFallback, setHistoricalFallback] = useState<{ start: number; end: number } | null>(null);

  const selectedPreset = RANGE_PRESETS[presetIndex];

  // The active chart range: either the standard rolling window or the
  // historical fallback range. Recomputed on each render so the rolling
  // window always reflects the current moment.
  const chartRange = useMemo(() => {
    if (historicalFallback) return historicalFallback;
    const now = Date.now();
    return {
      start: now - selectedPreset.durationMs,
      end: now + 60_000, // 1-minute future buffer for clock skew
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [presetIndex, historicalFallback, metrics, coreMetrics]);

  // ── Data fetching ────────────────────────────────────────────────────────
  const refresh = useCallback(async () => {
    if (!agentId) return;
    // When in historical-fallback mode, fetch with explicit from/to so we get
    // the right samples from the backend even for older windows.
    const fetchFrom = historicalFallback?.start;
    const fetchTo = historicalFallback?.end ?? (Date.now() + 60_000);
    const fetchFromNormal = Date.now() - selectedPreset.durationMs;

    try {
      const [nextHost, nextMetrics, nextDiskPoints, nextCores, nextProcesses, nextInterfaces, nextPartitions] = await Promise.all([
        liveDataSource.getHost(agentId),
        Promise.all(METRICS.map(async metric => {
          const response = await liveDataSource.getHostMetrics(
            agentId,
            metric.id,
            selectedPreset.limit,
            fetchFrom ?? fetchFromNormal,
            fetchTo,
          );
          return [metric.id, response.points] as const;
        })),
        // Disk: fetch separately to build per-partition series
        liveDataSource.getHostMetrics(
          agentId,
          DISK_METRIC_ID,
          selectedPreset.limit,
          fetchFrom ?? fetchFromNormal,
          fetchTo,
        ).then(r => r.points),
        liveDataSource.getHostMetrics(
          agentId,
          'cpu.core',
          selectedPreset.limit,
          fetchFrom ?? fetchFromNormal,
          fetchTo,
        ).then(response => response.points),
        liveDataSource.listProcessSnapshots(agentId),
        fetch(`/api/v2/hosts/${encodeURIComponent(agentId)}/interfaces`).then(async response => {
          if (!response.ok) throw new Error(`Interface API returned ${response.status}`);
          return response.json() as Promise<Record<string, unknown>[]>;
        }),
        liveDataSource.listPartitions(agentId),
      ]);
      setHost(nextHost);
      setMetrics(Object.fromEntries(nextMetrics));
      setDiskPoints(nextDiskPoints);
      setCoreMetrics(nextCores);
      setProcesses(nextProcesses);
      setInterfaces(nextInterfaces);
      setPartitions(nextPartitions);
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Failed to load host details');
    } finally { setLoading(false); }
  }, [agentId, presetIndex, historicalFallback, selectedPreset]);

  // Clear historical fallback when user changes the preset manually.
  const selectPreset = useCallback((index: number) => {
    setHistoricalFallback(null);
    setPresetIndex(index);
  }, []);

  useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 10000); return () => window.clearInterval(timer); }, [refresh]);

  // ── Derived data — must all live above any conditional return ────────────

  const aggregatePoints = useCallback((points: MetricPointResponse[]) => {
    const byTimestamp = new Map<number, number>();
    for (const point of points) {
      const bucket = Math.floor(point.timestamp / 1000) * 1000;
      byTimestamp.set(bucket, (byTimestamp.get(bucket) ?? 0) + point.value);
    }
    return [...byTimestamp.entries()].sort((a, b) => a[0] - b[0]).map(([timestamp, value]) => ({ timestamp, value }));
  }, []);

  const metricPoints = useCallback((metricId: string) => metrics[metricId] ?? [], [metrics]);

  const displayedPoints = useCallback((metricId: string) => (metricId === 'net.rx' || metricId === 'net.tx')
    ? aggregatePoints(metricPoints(metricId))
    : metricPoints(metricId).map(point => ({ timestamp: point.timestamp, value: point.value })),
  [aggregatePoints, metricPoints]);

  // Never combine unidentified samples: without a mountpoint their partition is unknown.
  const { diskSeriesPerPartition, diskSamplesMissingMountpoint } = useMemo(() => {
    const byMount = new Map<string, MetricPointResponse[]>();
    let missingMountpointCount = 0;
    for (const pt of diskPoints) {
      const mount = pt.dimensions?.mountpoint?.trim();
      if (!mount) {
        missingMountpointCount += 1;
        continue;
      }
      const existing = byMount.get(mount) ?? [];
      existing.push(pt);
      byMount.set(mount, existing);
    }
    return {
      diskSeriesPerPartition: [...byMount.entries()].map(([mount, pts], idx) => ({
        name: mount,
        color: DISK_COLORS[idx % DISK_COLORS.length],
        data: pts.map(p => ({ timestamp: p.timestamp, value: p.value })).sort((a, b) => a.timestamp - b.timestamp),
      })),
      diskSamplesMissingMountpoint: missingMountpointCount,
    };
  }, [diskPoints]);

  const latestDiskPoint = useMemo(() => {
    let highest: { timestamp: number; value: number } | undefined;
    for (const series of diskSeriesPerPartition) {
      const point = series.data.at(-1);
      if (point && point.value !== null && (!highest || point.value > highest.value)) {
        highest = { timestamp: point.timestamp, value: point.value };
      }
    }
    return highest;
  }, [diskSeriesPerPartition]);

  // latestValue is derived from ALL available points (not chart-range filtered)
  // so the KPI card stays meaningful even when the range has no points.
  const latestPoint = useCallback((metricId: string) => displayedPoints(metricId).at(-1), [displayedPoints]);
  const latestValue = useCallback((metricId: string) => latestPoint(metricId)?.value, [latestPoint]);

  const seriesFor = useCallback((metric: typeof METRICS[number]) => [{ name: metric.label, color: metric.color, data: displayedPoints(metric.id) }], [displayedPoints]);

  const coreHeatmapData = useMemo(() => coreMetrics.map(point => ({
    timestamp: point.timestamp,
    core: Number(point.dimensions?.core ?? 0),
    value: point.value,
  })).filter(point => Number.isFinite(point.core)), [coreMetrics]);

  // Detect whether ANY metric has points outside the current chart range
  // but inside the full fetched set. Used to trigger the out-of-range notice.
  const { anyPointsInRange, anyHistoricalPoints } = useMemo(() => {
    let inRange = false;
    let hasPoints = false;
    for (const metricDef of METRICS) {
      const pts = displayedPoints(metricDef.id);
      if (pts.length > 0) hasPoints = true;
      if (pts.some(p => p.timestamp >= chartRange.start && p.timestamp <= chartRange.end)) {
        inRange = true;
        break;
      }
    }
    return { anyPointsInRange: inRange, anyHistoricalPoints: hasPoints };
  }, [displayedPoints, chartRange]);

  // Handler: jump chart range to bracket the most recent available sample.
  const handleViewLastAvailable = useCallback(() => {
    // Find the latest timestamp across all metrics.
    let latest = 0;
    for (const metricDef of METRICS) {
      const pts = displayedPoints(metricDef.id);
      const last = pts.at(-1);
      if (last && last.timestamp > latest) latest = last.timestamp;
    }
    if (latest === 0) return;
    // Centre a 2-hour window around the latest sample.
    const windowMs = 2 * 60 * 60_000;
    setHistoricalFallback({
      start: latest - windowMs,
      end: latest + 60_000,
    });
  }, [displayedPoints]);

  const isOffline = host?.status === 'offline' || host?.status === 'stale';
  const isHistoricalView = historicalFallback !== null;

  // ── Conditional returns must come after ALL hooks ────────────────────────
  if (loading) return <LoadingState label="Loading host telemetry…" />;
  if (error && !host) return <ErrorState message={error} onRetry={() => void refresh()} />;
  if (!host) return <EmptyState title="Host not found" description="The requested host is not present in the V2 inventory." />;

  const showOutOfRangeNotice = !anyPointsInRange && anyHistoricalPoints && !isHistoricalView;

  return <div>
    <div className="mb-4"><Link to="/devices" className="inline-flex items-center gap-2 text-xs text-[var(--color-text-secondary)] hover:text-[var(--color-accent)]"><ArrowLeft className="h-3.5 w-3.5" />Back to hosts</Link></div>
    <PageHeader
      title={host.hostname}
      description={`${host.host_id}${host.last_ip ? ` · ${host.last_ip}` : ''}`}
      action={<div className="flex items-center gap-3">
        {isHistoricalView && (
          <span className="rounded bg-amber-500/15 px-2 py-1 text-[10px] font-medium text-amber-300">
            Historical view — <button className="underline" onClick={() => setHistoricalFallback(null)}>back to live</button>
          </span>
        )}
        <StatusBadge status={host.status} />
        <button onClick={() => void refresh()} className="inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)]"><RefreshCw className="h-3.5 w-3.5" />Refresh</button>
      </div>}
    />

    {/* Offline stale notice */}
    {isOffline && (
      <div className="mb-4 rounded-md border border-amber-500/30 bg-amber-500/5 p-3 text-xs text-amber-300">
        <span className="font-medium">Host is {host.status}.</span>
        {' '}Last telemetry received{' '}
        <span className="font-mono">{formatTimestamp(host.last_seen)}</span>.
        {' '}Historical charts show the most recently recorded samples.
      </div>
    )}

    {error && <div className="mb-4"><ErrorState message={`Refresh failed: ${error}`} onRetry={() => void refresh()} /></div>}

    {/* KPI cards */}
    <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
      {(['cpu.total', 'mem.used_pct', 'disk.used_pct'] as const).map((id, i) => {
        const label = id === DISK_METRIC_ID ? 'Disk (max)' : ['CPU', 'Memory'][i];
        const unit = '%';
        const val = id === DISK_METRIC_ID ? latestDiskPoint?.value : latestValue(id);
        const ts = id === DISK_METRIC_ID ? latestDiskPoint?.timestamp : latestPoint(id)?.timestamp;
        return <KpiCard key={id} label={label} value={val} unit={unit} sampleTs={ts} isOffline={isOffline} />;
      })}
      <div className="panel">
        <p className="text-xs text-[var(--color-text-muted)]">Last seen</p>
        <p className="mt-2 text-sm">{formatTimestamp(host.last_seen)}</p>
        {isOffline && <p className="mt-1 text-[10px] text-amber-400">Offline / stale</p>}
      </div>
    </div>

    {/* Time-range selector */}
    <div className="mb-4 flex items-center gap-2 text-xs">
      <span className="text-[var(--color-text-muted)]">Range:</span>
      {RANGE_PRESETS.map((preset, index) => (
        <button
          key={preset.label}
          onClick={() => selectPreset(index)}
          className={`rounded px-2 py-1 border ${
            presetIndex === index && !isHistoricalView
              ? 'border-[var(--color-accent)] text-[var(--color-accent)] bg-[var(--color-accent)]/10'
              : 'border-[var(--color-border)] text-[var(--color-text-secondary)] hover:border-[var(--color-accent)]/50'
          }`}
        >
          {preset.label}
        </button>
      ))}
      {isHistoricalView && (
        <span className="ml-2 rounded px-2 py-1 border border-amber-500/50 text-amber-300 bg-amber-500/10">
          Historical window
        </span>
      )}
    </div>

    {/* Out-of-range notice */}
    {showOutOfRangeNotice && (
      <OutOfRangeNotice hasHistory={anyHistoricalPoints} onViewLastAvailable={handleViewLastAvailable} />
    )}

    {/* Metric charts */}
    <div className="mb-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
      {METRICS.map(metric => (
        <Panel key={metric.id} title={metric.label} subtitle={`Latest: ${latestValue(metric.id)?.toFixed(2) ?? '—'} ${metric.unit}${isOffline && latestPoint(metric.id) ? ' (last recorded)' : ''}`}>
          <ChartErrorBoundary chartName={metric.label}>
            <TimeSeriesPanel
              series={seriesFor(metric)}
              range={chartRange}
              height={190}
              emptyMessage={anyHistoricalPoints ? 'No samples in this time range' : 'No samples received yet'}
            />
          </ChartErrorBoundary>
        </Panel>
      ))}

      {/* Disk utilization — separate series per partition to avoid mixing C: and D: */}
      <Panel
        title="Disk utilization"
        subtitle={diskSeriesPerPartition.length > 0
          ? `${diskSeriesPerPartition.length} partition(s): ${diskSeriesPerPartition.map(s => s.name).join(', ')}`
          : 'Per-partition utilization (%)'}
      >
        <ChartErrorBoundary chartName="Disk utilization">
          {diskSeriesPerPartition.length === 0 ? (
            <EmptyState title="No disk samples" description="Disk utilization data will appear once the agent submits samples with mountpoint dimensions." />
          ) : (
            <TimeSeriesPanel
              series={diskSeriesPerPartition}
              range={chartRange}
              height={190}
              showLegend
              emptyMessage={anyHistoricalPoints ? 'No disk samples in this time range' : 'No disk samples yet'}
            />
          )}
        </ChartErrorBoundary>
        {diskSamplesMissingMountpoint > 0 && (
          <p className="mt-2 text-[10px] text-[var(--color-warning)]" role="status">
            Omitted {diskSamplesMissingMountpoint} disk sample(s) without a mountpoint; they are not merged with another partition.
          </p>
        )}
      </Panel>
    </div>

    {/* CPU per-core heatmap */}
    <div className="mb-4"><Panel title="CPU per-core utilization" subtitle="Per-core samples identified by the agent's core dimension"><ChartErrorBoundary chartName="CPU Heatmap">{coreHeatmapData.length === 0 ? <EmptyState title="No per-core samples yet" description="Per-core CPU points will appear after the CPU collector completes its next cycle." /> : <CpuHeatmap data={coreHeatmapData} height={Math.max(160, Math.min(360, 90 + new Set(coreHeatmapData.map(point => point.core)).size * 22))} />}</ChartErrorBoundary></Panel></div>

    {/* Disk partitions */}
    <div className="mb-4"><Panel title="Disk partitions" subtitle="Latest volume capacity and usage inventory">{partitions.length === 0 ? <EmptyState title="No disk inventory reported" description="Disk partition inventory is refreshed independently of the time-series metrics." /> : <div className="overflow-x-auto"><table className="w-full min-w-[560px] text-left text-xs"><thead className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]"><tr><th className="px-2 py-2">MOUNT</th><th className="px-2 py-2">DEVICE</th><th className="px-2 py-2 text-right">USED</th><th className="px-2 py-2 text-right">FREE</th><th className="px-2 py-2 text-right">USED %</th></tr></thead><tbody>{partitions.map(partition => <tr key={`${partition.device}-${partition.mountpoint}`} className="border-b border-[var(--color-border)]/70"><td className="px-2 py-2 font-mono">{partition.mountpoint}</td><td className="px-2 py-2">{partition.device}</td><td className="px-2 py-2 text-right">{(partition.used_bytes / 1073741824).toFixed(2)} GB</td><td className="px-2 py-2 text-right">{(partition.free_bytes / 1073741824).toFixed(2)} GB</td><td className="px-2 py-2 text-right font-mono">{partition.used_pct.toFixed(1)}%</td></tr>)}</tbody></table></div>}</Panel></div>

    {/* Processes and interfaces */}
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1.4fr_1fr]"><Panel title="Top processes" subtitle="CPU is normalized to host capacity: aggregate core usage ÷ logical CPU count (0–100%); excludes System Idle Process"><div className="overflow-x-auto">{processes.length === 0 ? <EmptyState title="No process snapshot yet" description="Process data is collected on the configured process interval." /> : <table className="w-full min-w-[500px] text-left text-xs"><thead className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]"><tr><th className="px-2 py-2">PID</th><th className="px-2 py-2">PROCESS</th><th className="px-2 py-2 text-right">CPU %</th><th className="px-2 py-2 text-right">MEMORY</th><th className="px-2 py-2 text-right">THREADS</th></tr></thead><tbody>{processes.filter(proc => proc.pid !== 0).map(proc => { const isSystem = proc.pid === 4; return <tr key={`${proc.pid}-${proc.start_time ?? 'na'}`} className={`border-b border-[var(--color-border)]/70${isSystem ? ' opacity-70' : ''}`}><td className="px-2 py-2 font-mono">{proc.pid}</td><td className="px-2 py-2">{proc.name}{isSystem && <span className="ml-1 rounded px-1 py-0.5 text-[9px] bg-slate-700 text-slate-300">kernel</span>}</td><td className="px-2 py-2 text-right font-mono">{proc.cpu_pct != null ? `${proc.cpu_pct.toFixed(1)}%` : '—'}</td><td className="px-2 py-2 text-right font-mono">{proc.mem_bytes == null ? '—' : proc.mem_bytes >= 1073741824 ? `${(proc.mem_bytes / 1073741824).toFixed(2)} GB` : `${(proc.mem_bytes / 1048576).toFixed(1)} MB`}</td><td className="px-2 py-2 text-right font-mono">{proc.threads ?? '—'}</td></tr>; })}</tbody></table>}</div></Panel>
      <Panel title="Network interfaces" subtitle="Latest inventory reported by this host">{interfaces.length === 0 ? <EmptyState title="No interfaces reported" /> : <div className="space-y-2">{interfaces.map((iface, index) => <div key={`${String(iface.interface_name)}-${index}`} className="rounded-md border border-[var(--color-border)] p-3"><div className="flex items-center justify-between gap-2"><span className="text-xs font-medium">{String(iface.interface_name ?? 'Unknown interface')}</span><span className="text-[10px] text-[var(--color-text-muted)]">{String(iface.interface_type ?? 'unknown')}</span></div><p className="mt-1 font-mono text-[10px] text-[var(--color-text-secondary)]">{Array.isArray(iface.ip_addresses) ? iface.ip_addresses.join(', ') : 'No IP address'}</p></div>)}</div>}</Panel></div>
  </div>;
}
