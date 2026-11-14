import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useCallback, useEffect, useState } from 'react';
import { liveDataSource } from '../data/api/client';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge } from '../components/ui/PagePrimitives';
function latestInterfaceTotal(points) {
    if (points.length === 0)
        return null;
    const latestByInterface = new Map();
    for (const point of points) {
        const key = point.dimensions?.interface ?? 'host';
        const previous = latestByInterface.get(key);
        if (!previous || point.timestamp >= previous.timestamp)
            latestByInterface.set(key, point);
    }
    return [...latestByInterface.values()].reduce((total, point) => total + point.value, 0);
}
export default function NetworkHealth() {
    const [rows, setRows] = useState([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const refresh = useCallback(async () => {
        try {
            const hosts = await liveDataSource.listHosts();
            const result = await Promise.all(hosts.map(async (host) => {
                const ids = ['net.rx', 'net.tx', 'probe.latency', 'probe.loss', 'probe.gateway', 'probe.dns'];
                const values = await Promise.all(ids.map(async (id) => {
                    const response = await liveDataSource.getHostMetrics(host.host_id, id, 200);
                    if (id === 'net.rx' || id === 'net.tx')
                        return latestInterfaceTotal(response.points);
                    return response.points.at(-1)?.value ?? null;
                }));
                return { host, rx: values[0], tx: values[1], latency: values[2], loss: values[3], gateway: values[4], dns: values[5] };
            }));
            setRows(result);
            setError(null);
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Unable to read network metrics');
        }
        finally {
            setLoading(false);
        }
    }, []);
    useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 10000); return () => window.clearInterval(timer); }, [refresh]);
    if (loading)
        return _jsx(LoadingState, { label: "Checking host network health\u2026" });
    return _jsxs("div", { children: [_jsx(PageHeader, { title: "Network health", description: "Per-host throughput, latency, packet loss, gateway and DNS signals." }), error && _jsx("div", { className: "mb-4", children: _jsx(ErrorState, { message: error, onRetry: () => void refresh() }) }), _jsx(Panel, { title: "Network health by host", subtitle: "Values are the most recent samples stored by the backend.", children: rows.length === 0 ? _jsx(EmptyState, { title: "No network telemetry yet", description: "Hosts will appear here after their agents submit network and probe metrics." }) : _jsx("div", { className: "overflow-x-auto", children: _jsxs("table", { className: "w-full min-w-[900px] text-left text-xs", children: [_jsx("thead", { className: "border-b border-[var(--color-border)] text-[var(--color-text-muted)]", children: _jsx("tr", { children: ['HOST', 'STATUS', 'RX (B/S)', 'TX (B/S)', 'LATENCY (MS)', 'LOSS (%)', 'GATEWAY', 'DNS'].map(label => _jsx("th", { className: "px-3 py-3 font-medium", children: label }, label)) }) }), _jsx("tbody", { children: rows.map(row => _jsxs("tr", { className: "border-b border-[var(--color-border)]/70", children: [_jsxs("td", { className: "px-3 py-3", children: [_jsx("div", { className: "font-medium", children: row.host.hostname }), _jsx("div", { className: "mt-1 font-mono text-[10px] text-[var(--color-text-muted)]", children: row.host.host_id })] }), _jsx("td", { className: "px-3 py-3", children: _jsx(StatusBadge, { status: row.host.status }) }), _jsx("td", { className: "px-3 py-3 font-mono", children: row.rx?.toFixed(1) ?? '—' }), _jsx("td", { className: "px-3 py-3 font-mono", children: row.tx?.toFixed(1) ?? '—' }), _jsx("td", { className: "px-3 py-3 font-mono", children: row.latency?.toFixed(2) ?? '—' }), _jsx("td", { className: "px-3 py-3 font-mono", children: row.loss?.toFixed(1) ?? '—' }), _jsx("td", { className: "px-3 py-3", children: row.gateway == null ? '—' : _jsx(StatusBadge, { status: row.gateway > 0 ? 'reachable' : 'unreachable' }) }), _jsx("td", { className: "px-3 py-3", children: row.dns == null ? '—' : _jsx(StatusBadge, { status: row.dns > 0 ? 'resolved' : 'failed' }) })] }, row.host.host_id)) })] }) }) })] });
}
