import { Fragment as _Fragment, jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useCallback, useEffect, useState } from 'react';
import { liveDataSource } from '../data/api/client';
import TimeSeriesPanel from '../charts/TimeSeriesPanel';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge } from '../components/ui/PagePrimitives';
const METRICS = [
    { id: 'cpu.total', label: 'CPU utilization', color: '#5B8DEF' },
    { id: 'mem.used_pct', label: 'Memory utilization', color: '#A78BFA' },
    { id: 'disk.used_pct', label: 'Disk utilization', color: '#F5A524' },
    { id: 'probe.latency', label: 'Probe latency', color: '#EC4899' },
];
export default function LiveMonitoring() {
    const [hosts, setHosts] = useState([]);
    const [selected, setSelected] = useState('');
    const [data, setData] = useState({});
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const refresh = useCallback(async () => {
        try {
            const hostList = await liveDataSource.listHosts();
            setHosts(hostList);
            const hostId = selected || hostList[0]?.host_id;
            if (!hostId) {
                setData({});
                setSelected('');
                setError(null);
                return;
            }
            if (hostId !== selected)
                setSelected(hostId);
            const pairs = await Promise.all(METRICS.map(async (metric) => [metric.id, (await liveDataSource.getHostMetrics(hostId, metric.id, 120)).points]));
            setData(Object.fromEntries(pairs));
            setError(null);
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Unable to load live telemetry');
        }
        finally {
            setLoading(false);
        }
    }, [selected]);
    useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 5000); return () => window.clearInterval(timer); }, [refresh]);
    if (loading)
        return _jsx(LoadingState, { label: "Connecting to live telemetry\u2026" });
    return _jsxs("div", { children: [_jsx(PageHeader, { title: "Live monitoring", description: "Time-series samples from the selected enrolled host." }), error && _jsx("div", { className: "mb-4", children: _jsx(ErrorState, { message: error, onRetry: () => void refresh() }) }), hosts.length === 0 ? _jsx(EmptyState, { title: "No hosts are reporting", description: "Start an enrolled NetPulse agent to begin collecting live metrics." }) : _jsxs(_Fragment, { children: [_jsx("div", { className: "mb-4 flex flex-wrap gap-2", children: hosts.map(host => _jsxs("button", { onClick: () => setSelected(host.host_id), className: `rounded-md border px-3 py-2 text-xs ${selected === host.host_id ? 'border-[var(--color-accent)] bg-[var(--color-accent-bg)] text-[var(--color-accent)]' : 'border-[var(--color-border)] text-[var(--color-text-secondary)]'}`, children: [host.hostname, " ", _jsx("span", { className: "ml-1", children: _jsx(StatusBadge, { status: host.status }) })] }, host.host_id)) }), _jsx("div", { className: "grid grid-cols-1 gap-4 lg:grid-cols-2", children: METRICS.map(metric => _jsx(Panel, { title: metric.label, subtitle: `${data[metric.id]?.length ?? 0} samples`, children: _jsx(TimeSeriesPanel, { series: [{ name: metric.label, color: metric.color, data: (data[metric.id] ?? []).map(point => ({ timestamp: point.timestamp, value: point.value })) }], range: { start: Date.now() - 30 * 60_000, end: Date.now() }, height: 220 }) }, metric.id)) })] })] });
}
