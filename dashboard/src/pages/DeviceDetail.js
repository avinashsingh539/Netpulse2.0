import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useCallback, useEffect, useMemo, useState } from 'react';
import { ArrowLeft, RefreshCw } from 'lucide-react';
import { Link, useParams } from 'react-router-dom';
import { liveDataSource } from '../data/api/client';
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
const RANGE_PRESETS = [
    { label: '30 min', durationMs: 30 * 60_000, limit: 200 },
    { label: '2 h', durationMs: 2 * 60 * 60_000, limit: 500 },
    { label: '6 h', durationMs: 6 * 60 * 60_000, limit: 500, step: '1m' },
    { label: '24 h', durationMs: 24 * 60 * 60_000, limit: 500, step: '1m' },
    { label: '7 d', durationMs: 7 * 24 * 60 * 60_000, limit: 500, step: '1h' },
];
const DEFAULT_PRESET_INDEX = 1; // 2 h
function KpiCard({ label, value, unit, sampleTs, isOffline }) {
    const display = value?.toFixed(1) ?? '—';
    return (_jsxs("div", { className: "panel", children: [_jsx("p", { className: "text-xs text-[var(--color-text-muted)]", children: label }), _jsxs("p", { className: "mt-2 font-mono text-2xl", children: [display, value !== undefined && _jsx("span", { className: "text-sm text-[var(--color-text-muted)]", children: unit })] }), isOffline && sampleTs !== undefined && (_jsxs("p", { className: "mt-1 text-[10px] text-amber-400", children: ["Last recorded ", formatTimestamp(sampleTs)] })), isOffline && sampleTs === undefined && (_jsx("p", { className: "mt-1 text-[10px] text-[var(--color-text-muted)]", children: "No data" }))] }));
}
function OutOfRangeNotice({ hasHistory, onViewLastAvailable }) {
    if (!hasHistory)
        return null;
    return (_jsxs("div", { className: "mb-4 rounded-md border border-amber-500/40 bg-amber-500/5 p-3 text-xs text-amber-300", children: [_jsx("span", { className: "font-medium", children: "No samples in the selected time range." }), ' ', "Historical telemetry is available.", ' ', _jsx("button", { className: "ml-1 underline hover:text-amber-100", onClick: onViewLastAvailable, children: "View last available telemetry" })] }));
}
// ── Main component ─────────────────────────────────────────────────────────
export default function DeviceDetail() {
    const { agentId = '' } = useParams();
    const [host, setHost] = useState(null);
    const [metrics, setMetrics] = useState({});
    const [diskPoints, setDiskPoints] = useState([]);
    const [processes, setProcesses] = useState([]);
    const [coreMetrics, setCoreMetrics] = useState([]);
    const [interfaces, setInterfaces] = useState([]);
    const [partitions, setPartitions] = useState([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    // ── Selected time-range preset ───────────────────────────────────────────
    const [presetIndex, setPresetIndex] = useState(DEFAULT_PRESET_INDEX);
    // ── "Historical fallback" mode: when selected range has no samples but
    //    history exists, we can jump to the most recent available data.
    //    This state stores the adjusted range, or null when not active.
    const [historicalFallback, setHistoricalFallback] = useState(null);
    const selectedPreset = RANGE_PRESETS[presetIndex];
    // The active chart range: either the standard rolling window or the
    // historical fallback range. Recomputed on each render so the rolling
    // window always reflects the current moment.
    const chartRange = useMemo(() => {
        if (historicalFallback)
            return historicalFallback;
        const now = Date.now();
        return {
            start: now - selectedPreset.durationMs,
            end: now + 60_000, // 1-minute future buffer for clock skew
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [presetIndex, historicalFallback, metrics, coreMetrics]);
    // ── Data fetching ────────────────────────────────────────────────────────
    const refresh = useCallback(async () => {
        if (!agentId)
            return;
        // When in historical-fallback mode, fetch with explicit from/to so we get
        // the right samples from the backend even for older windows.
        const fetchFrom = historicalFallback?.start;
        const fetchTo = historicalFallback?.end ?? (Date.now() + 60_000);
        const fetchFromNormal = Date.now() - selectedPreset.durationMs;
        try {
            const [nextHost, nextMetrics, nextDiskPoints, nextCores, nextProcesses, nextInterfaces, nextPartitions] = await Promise.all([
                liveDataSource.getHost(agentId),
                Promise.all(METRICS.map(async (metric) => {
                    const response = await liveDataSource.getHostMetrics(agentId, metric.id, selectedPreset.limit, fetchFrom ?? fetchFromNormal, fetchTo);
                    return [metric.id, response.points];
                })),
                // Disk: fetch separately to build per-partition series
                liveDataSource.getHostMetrics(agentId, DISK_METRIC_ID, selectedPreset.limit, fetchFrom ?? fetchFromNormal, fetchTo).then(r => r.points),
                liveDataSource.getHostMetrics(agentId, 'cpu.core', selectedPreset.limit, fetchFrom ?? fetchFromNormal, fetchTo).then(response => response.points),
                liveDataSource.listProcessSnapshots(agentId),
                fetch(`/api/v2/hosts/${encodeURIComponent(agentId)}/interfaces`).then(async (response) => {
                    if (!response.ok)
                        throw new Error(`Interface API returned ${response.status}`);
                    return response.json();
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
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Failed to load host details');
        }
        finally {
            setLoading(false);
        }
    }, [agentId, presetIndex, historicalFallback, selectedPreset]);
    // Clear historical fallback when user changes the preset manually.
    const selectPreset = useCallback((index) => {
        setHistoricalFallback(null);
        setPresetIndex(index);
    }, []);
    useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 10000); return () => window.clearInterval(timer); }, [refresh]);
    // ── Derived data — must all live above any conditional return ────────────
    const aggregatePoints = useCallback((points) => {
        const byTimestamp = new Map();
        for (const point of points) {
            const bucket = Math.floor(point.timestamp / 1000) * 1000;
            byTimestamp.set(bucket, (byTimestamp.get(bucket) ?? 0) + point.value);
        }
        return [...byTimestamp.entries()].sort((a, b) => a[0] - b[0]).map(([timestamp, value]) => ({ timestamp, value }));
    }, []);
    const metricPoints = useCallback((metricId) => metrics[metricId] ?? [], [metrics]);
    const displayedPoints = useCallback((metricId) => (metricId === 'net.rx' || metricId === 'net.tx')
        ? aggregatePoints(metricPoints(metricId))
        : metricPoints(metricId).map(point => ({ timestamp: point.timestamp, value: point.value })), [aggregatePoints, metricPoints]);
    // Never combine unidentified samples: without a mountpoint their partition is unknown.
    const { diskSeriesPerPartition, diskSamplesMissingMountpoint } = useMemo(() => {
        const byMount = new Map();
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
        let highest;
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
    const latestPoint = useCallback((metricId) => displayedPoints(metricId).at(-1), [displayedPoints]);
    const latestValue = useCallback((metricId) => latestPoint(metricId)?.value, [latestPoint]);
    const seriesFor = useCallback((metric) => [{ name: metric.label, color: metric.color, data: displayedPoints(metric.id) }], [displayedPoints]);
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
            if (pts.length > 0)
                hasPoints = true;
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
            if (last && last.timestamp > latest)
                latest = last.timestamp;
        }
        if (latest === 0)
            return;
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
    if (loading)
        return _jsx(LoadingState, { label: "Loading host telemetry\u2026" });
    if (error && !host)
        return _jsx(ErrorState, { message: error, onRetry: () => void refresh() });
    if (!host)
        return _jsx(EmptyState, { title: "Host not found", description: "The requested host is not present in the V2 inventory." });
    const showOutOfRangeNotice = !anyPointsInRange && anyHistoricalPoints && !isHistoricalView;
    return _jsxs("div", { children: [_jsx("div", { className: "mb-4", children: _jsxs(Link, { to: "/devices", className: "inline-flex items-center gap-2 text-xs text-[var(--color-text-secondary)] hover:text-[var(--color-accent)]", children: [_jsx(ArrowLeft, { className: "h-3.5 w-3.5" }), "Back to hosts"] }) }), _jsx(PageHeader, { title: host.hostname, description: `${host.host_id}${host.last_ip ? ` · ${host.last_ip}` : ''}`, action: _jsxs("div", { className: "flex items-center gap-3", children: [isHistoricalView && (_jsxs("span", { className: "rounded bg-amber-500/15 px-2 py-1 text-[10px] font-medium text-amber-300", children: ["Historical view \u2014 ", _jsx("button", { className: "underline", onClick: () => setHistoricalFallback(null), children: "back to live" })] })), _jsx(StatusBadge, { status: host.status }), _jsxs("button", { onClick: () => void refresh(), className: "inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)]", children: [_jsx(RefreshCw, { className: "h-3.5 w-3.5" }), "Refresh"] })] }) }), isOffline && (_jsxs("div", { className: "mb-4 rounded-md border border-amber-500/30 bg-amber-500/5 p-3 text-xs text-amber-300", children: [_jsxs("span", { className: "font-medium", children: ["Host is ", host.status, "."] }), ' ', "Last telemetry received", ' ', _jsx("span", { className: "font-mono", children: formatTimestamp(host.last_seen) }), ".", ' ', "Historical charts show the most recently recorded samples."] })), error && _jsx("div", { className: "mb-4", children: _jsx(ErrorState, { message: `Refresh failed: ${error}`, onRetry: () => void refresh() }) }), _jsxs("div", { className: "mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4", children: [['cpu.total', 'mem.used_pct', 'disk.used_pct'].map((id, i) => {
                        const label = id === DISK_METRIC_ID ? 'Disk (max)' : ['CPU', 'Memory'][i];
                        const unit = '%';
                        const val = id === DISK_METRIC_ID ? latestDiskPoint?.value : latestValue(id);
                        const ts = id === DISK_METRIC_ID ? latestDiskPoint?.timestamp : latestPoint(id)?.timestamp;
                        return _jsx(KpiCard, { label: label, value: val, unit: unit, sampleTs: ts, isOffline: isOffline }, id);
                    }), _jsxs("div", { className: "panel", children: [_jsx("p", { className: "text-xs text-[var(--color-text-muted)]", children: "Last seen" }), _jsx("p", { className: "mt-2 text-sm", children: formatTimestamp(host.last_seen) }), isOffline && _jsx("p", { className: "mt-1 text-[10px] text-amber-400", children: "Offline / stale" })] })] }), _jsxs("div", { className: "mb-4 flex items-center gap-2 text-xs", children: [_jsx("span", { className: "text-[var(--color-text-muted)]", children: "Range:" }), RANGE_PRESETS.map((preset, index) => (_jsx("button", { onClick: () => selectPreset(index), className: `rounded px-2 py-1 border ${presetIndex === index && !isHistoricalView
                            ? 'border-[var(--color-accent)] text-[var(--color-accent)] bg-[var(--color-accent)]/10'
                            : 'border-[var(--color-border)] text-[var(--color-text-secondary)] hover:border-[var(--color-accent)]/50'}`, children: preset.label }, preset.label))), isHistoricalView && (_jsx("span", { className: "ml-2 rounded px-2 py-1 border border-amber-500/50 text-amber-300 bg-amber-500/10", children: "Historical window" }))] }), showOutOfRangeNotice && (_jsx(OutOfRangeNotice, { hasHistory: anyHistoricalPoints, onViewLastAvailable: handleViewLastAvailable })), _jsxs("div", { className: "mb-4 grid grid-cols-1 gap-4 lg:grid-cols-2", children: [METRICS.map(metric => (_jsx(Panel, { title: metric.label, subtitle: `Latest: ${latestValue(metric.id)?.toFixed(2) ?? '—'} ${metric.unit}${isOffline && latestPoint(metric.id) ? ' (last recorded)' : ''}`, children: _jsx(ChartErrorBoundary, { chartName: metric.label, children: _jsx(TimeSeriesPanel, { series: seriesFor(metric), range: chartRange, height: 190, emptyMessage: anyHistoricalPoints ? 'No samples in this time range' : 'No samples received yet' }) }) }, metric.id))), _jsxs(Panel, { title: "Disk utilization", subtitle: diskSeriesPerPartition.length > 0
                            ? `${diskSeriesPerPartition.length} partition(s): ${diskSeriesPerPartition.map(s => s.name).join(', ')}`
                            : 'Per-partition utilization (%)', children: [_jsx(ChartErrorBoundary, { chartName: "Disk utilization", children: diskSeriesPerPartition.length === 0 ? (_jsx(EmptyState, { title: "No disk samples", description: "Disk utilization data will appear once the agent submits samples with mountpoint dimensions." })) : (_jsx(TimeSeriesPanel, { series: diskSeriesPerPartition, range: chartRange, height: 190, showLegend: true, emptyMessage: anyHistoricalPoints ? 'No disk samples in this time range' : 'No disk samples yet' })) }), diskSamplesMissingMountpoint > 0 && (_jsxs("p", { className: "mt-2 text-[10px] text-[var(--color-warning)]", role: "status", children: ["Omitted ", diskSamplesMissingMountpoint, " disk sample(s) without a mountpoint; they are not merged with another partition."] }))] })] }), _jsx("div", { className: "mb-4", children: _jsx(Panel, { title: "CPU per-core utilization", subtitle: "Per-core samples identified by the agent's core dimension", children: _jsx(ChartErrorBoundary, { chartName: "CPU Heatmap", children: coreHeatmapData.length === 0 ? _jsx(EmptyState, { title: "No per-core samples yet", description: "Per-core CPU points will appear after the CPU collector completes its next cycle." }) : _jsx(CpuHeatmap, { data: coreHeatmapData, height: Math.max(160, Math.min(360, 90 + new Set(coreHeatmapData.map(point => point.core)).size * 22)) }) }) }) }), _jsx("div", { className: "mb-4", children: _jsx(Panel, { title: "Disk partitions", subtitle: "Latest volume capacity and usage inventory", children: partitions.length === 0 ? _jsx(EmptyState, { title: "No disk inventory reported", description: "Disk partition inventory is refreshed independently of the time-series metrics." }) : _jsx("div", { className: "overflow-x-auto", children: _jsxs("table", { className: "w-full min-w-[560px] text-left text-xs", children: [_jsx("thead", { className: "border-b border-[var(--color-border)] text-[var(--color-text-muted)]", children: _jsxs("tr", { children: [_jsx("th", { className: "px-2 py-2", children: "MOUNT" }), _jsx("th", { className: "px-2 py-2", children: "DEVICE" }), _jsx("th", { className: "px-2 py-2 text-right", children: "USED" }), _jsx("th", { className: "px-2 py-2 text-right", children: "FREE" }), _jsx("th", { className: "px-2 py-2 text-right", children: "USED %" })] }) }), _jsx("tbody", { children: partitions.map(partition => _jsxs("tr", { className: "border-b border-[var(--color-border)]/70", children: [_jsx("td", { className: "px-2 py-2 font-mono", children: partition.mountpoint }), _jsx("td", { className: "px-2 py-2", children: partition.device }), _jsxs("td", { className: "px-2 py-2 text-right", children: [(partition.used_bytes / 1073741824).toFixed(2), " GB"] }), _jsxs("td", { className: "px-2 py-2 text-right", children: [(partition.free_bytes / 1073741824).toFixed(2), " GB"] }), _jsxs("td", { className: "px-2 py-2 text-right font-mono", children: [partition.used_pct.toFixed(1), "%"] })] }, `${partition.device}-${partition.mountpoint}`)) })] }) }) }) }), _jsxs("div", { className: "grid grid-cols-1 gap-4 xl:grid-cols-[1.4fr_1fr]", children: [_jsx(Panel, { title: "Top processes", subtitle: "CPU is normalized to host capacity: aggregate core usage \u00F7 logical CPU count (0\u2013100%); excludes System Idle Process", children: _jsx("div", { className: "overflow-x-auto", children: processes.length === 0 ? _jsx(EmptyState, { title: "No process snapshot yet", description: "Process data is collected on the configured process interval." }) : _jsxs("table", { className: "w-full min-w-[500px] text-left text-xs", children: [_jsx("thead", { className: "border-b border-[var(--color-border)] text-[var(--color-text-muted)]", children: _jsxs("tr", { children: [_jsx("th", { className: "px-2 py-2", children: "PID" }), _jsx("th", { className: "px-2 py-2", children: "PROCESS" }), _jsx("th", { className: "px-2 py-2 text-right", children: "CPU %" }), _jsx("th", { className: "px-2 py-2 text-right", children: "MEMORY" }), _jsx("th", { className: "px-2 py-2 text-right", children: "THREADS" })] }) }), _jsx("tbody", { children: processes.filter(proc => proc.pid !== 0).map(proc => { const isSystem = proc.pid === 4; return _jsxs("tr", { className: `border-b border-[var(--color-border)]/70${isSystem ? ' opacity-70' : ''}`, children: [_jsx("td", { className: "px-2 py-2 font-mono", children: proc.pid }), _jsxs("td", { className: "px-2 py-2", children: [proc.name, isSystem && _jsx("span", { className: "ml-1 rounded px-1 py-0.5 text-[9px] bg-slate-700 text-slate-300", children: "kernel" })] }), _jsx("td", { className: "px-2 py-2 text-right font-mono", children: proc.cpu_pct != null ? `${proc.cpu_pct.toFixed(1)}%` : '—' }), _jsx("td", { className: "px-2 py-2 text-right font-mono", children: proc.mem_bytes == null ? '—' : proc.mem_bytes >= 1073741824 ? `${(proc.mem_bytes / 1073741824).toFixed(2)} GB` : `${(proc.mem_bytes / 1048576).toFixed(1)} MB` }), _jsx("td", { className: "px-2 py-2 text-right font-mono", children: proc.threads ?? '—' })] }, `${proc.pid}-${proc.start_time ?? 'na'}`); }) })] }) }) }), _jsx(Panel, { title: "Network interfaces", subtitle: "Latest inventory reported by this host", children: interfaces.length === 0 ? _jsx(EmptyState, { title: "No interfaces reported" }) : _jsx("div", { className: "space-y-2", children: interfaces.map((iface, index) => _jsxs("div", { className: "rounded-md border border-[var(--color-border)] p-3", children: [_jsxs("div", { className: "flex items-center justify-between gap-2", children: [_jsx("span", { className: "text-xs font-medium", children: String(iface.interface_name ?? 'Unknown interface') }), _jsx("span", { className: "text-[10px] text-[var(--color-text-muted)]", children: String(iface.interface_type ?? 'unknown') })] }), _jsx("p", { className: "mt-1 font-mono text-[10px] text-[var(--color-text-secondary)]", children: Array.isArray(iface.ip_addresses) ? iface.ip_addresses.join(', ') : 'No IP address' })] }, `${String(iface.interface_name)}-${index}`)) }) })] })] });
}
