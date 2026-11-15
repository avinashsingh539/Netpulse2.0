import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useCallback, useEffect, useState } from 'react';
import { Activity, AlertTriangle, Monitor, RefreshCw, Server, Wifi } from 'lucide-react';
import { Link } from 'react-router-dom';
import { liveDataSource } from '../data/api/client';
import { formatTime } from '../data/format';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge, formatTimestamp } from '../components/ui/PagePrimitives';
function Kpi({ label, value, icon: Icon, tone }) {
    return _jsxs("div", { className: "panel flex items-center justify-between gap-4", children: [_jsxs("div", { children: [_jsx("p", { className: "text-xs text-[var(--color-text-secondary)]", children: label }), _jsx("p", { className: "mt-2 font-mono text-2xl font-semibold text-[var(--color-text)]", children: value })] }), _jsx("div", { className: `rounded-lg p-3 ${tone}`, children: _jsx(Icon, { className: "h-5 w-5" }) })] });
}
export default function Overview() {
    const [summary, setSummary] = useState(null);
    const [hosts, setHosts] = useState([]);
    const [alerts, setAlerts] = useState([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const [updatedAt, setUpdatedAt] = useState(null);
    const refresh = useCallback(async () => {
        try {
            const [nextSummary, nextHosts, nextAlerts] = await Promise.all([
                liveDataSource.fleetSummary(), liveDataSource.listHosts(), liveDataSource.listAlerts(),
            ]);
            setSummary(nextSummary);
            setHosts(nextHosts);
            setAlerts(nextAlerts);
            setUpdatedAt(Date.now());
            setError(null);
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Unable to reach the NetPulse API.');
        }
        finally {
            setLoading(false);
        }
    }, []);
    useEffect(() => {
        void refresh();
        const timer = window.setInterval(() => void refresh(), 5000);
        return () => window.clearInterval(timer);
    }, [refresh]);
    if (loading)
        return _jsx(LoadingState, { label: "Loading live fleet telemetry\u2026" });
    if (error && !summary)
        return _jsx(ErrorState, { message: error, onRetry: () => void refresh() });
    return _jsxs("div", { children: [_jsx(PageHeader, { title: "Fleet overview", description: "Live infrastructure health from enrolled NetPulse agents.", action: _jsxs("button", { onClick: () => void refresh(), className: "inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]", children: [_jsx(RefreshCw, { className: "h-3.5 w-3.5" }), "Refresh"] }) }), error && _jsx("div", { className: "mb-4", children: _jsx(ErrorState, { message: `Refresh failed: ${error}`, onRetry: () => void refresh() }) }), _jsxs("div", { className: "mb-6 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4", children: [_jsx(Kpi, { label: "Monitored hosts", value: summary?.total_hosts ?? hosts.length, icon: Monitor, tone: "bg-[var(--color-accent-bg)] text-[var(--color-accent)]" }), _jsx(Kpi, { label: "Online", value: summary?.online_hosts ?? 0, icon: Wifi, tone: "bg-[var(--color-success-bg)] text-[var(--color-success)]" }), _jsx(Kpi, { label: "Offline", value: (summary?.offline_hosts ?? 0) + (summary?.stale_hosts ?? 0), icon: Server, tone: "bg-[var(--color-warning-bg)] text-[var(--color-warning)]" }), _jsx(Kpi, { label: "Active alerts", value: summary?.active_alerts ?? 0, icon: AlertTriangle, tone: "bg-[var(--color-critical-bg)] text-[var(--color-critical)]" })] }), _jsxs("div", { className: "grid grid-cols-1 gap-4 xl:grid-cols-[1.5fr_1fr]", children: [_jsx(Panel, { title: "Host inventory", subtitle: `Last refreshed ${updatedAt ? formatTime(updatedAt) : '—'}`, children: hosts.length === 0 ? _jsx(EmptyState, { title: "No agents enrolled", description: "Create an enrollment token and start a NetPulse agent to populate the fleet." }) : _jsx("div", { className: "overflow-x-auto", children: _jsxs("table", { className: "w-full min-w-[560px] text-left text-xs", children: [_jsx("thead", { className: "border-b border-[var(--color-border)] text-[var(--color-text-muted)]", children: _jsxs("tr", { children: [_jsx("th", { className: "px-3 py-3 font-medium", children: "HOST" }), _jsx("th", { className: "px-3 py-3 font-medium", children: "STATUS" }), _jsx("th", { className: "px-3 py-3 font-medium", children: "SUBNET" }), _jsx("th", { className: "px-3 py-3 font-medium", children: "LAST SEEN" })] }) }), _jsx("tbody", { children: hosts.map(host => _jsxs("tr", { className: "border-b border-[var(--color-border)]/70 hover:bg-[var(--color-hover)]/50", children: [_jsxs("td", { className: "px-3 py-3", children: [_jsx(Link, { className: "font-medium text-[var(--color-accent)] hover:underline", to: `/devices/${encodeURIComponent(host.host_id)}`, children: host.hostname }), _jsx("div", { className: "mt-1 font-mono text-[10px] text-[var(--color-text-muted)]", children: host.host_id })] }), _jsx("td", { className: "px-3 py-3", children: _jsx(StatusBadge, { status: host.status }) }), _jsx("td", { className: "px-3 py-3 font-mono text-[var(--color-text-secondary)]", children: host.subnet_id ?? 'Unassigned' }), _jsx("td", { className: "px-3 py-3 text-[var(--color-text-secondary)]", children: formatTimestamp(host.last_seen) })] }, host.host_id)) })] }) }) }), _jsx(Panel, { title: "Recent alerts", subtitle: `${alerts.length} persisted alert records`, children: alerts.length === 0 ? _jsx(EmptyState, { title: "No alerts recorded", description: "Alert records will appear here when alert rules generate incidents." }) : _jsx("div", { className: "space-y-2", children: alerts.slice(0, 8).map(alert => _jsxs("div", { className: "rounded-md border border-[var(--color-border)] p-3", children: [_jsxs("div", { className: "flex items-center justify-between gap-2", children: [_jsx("span", { className: "text-xs font-semibold text-[var(--color-text)]", children: alert.title || alert.code }), _jsx(StatusBadge, { status: alert.status })] }), _jsxs("div", { className: "mt-1 flex items-center justify-between gap-2 text-[10px] text-[var(--color-text-muted)]", children: [_jsx("span", { className: "font-mono", children: alert.host_id }), _jsx("span", { children: formatTimestamp(alert.created_at) })] })] }, alert.id)) }) })] }), _jsxs("p", { className: "mt-4 flex items-center gap-2 text-[10px] text-[var(--color-text-muted)]", children: [_jsx(Activity, { className: "h-3 w-3" }), "Data source: NetPulse V2 API \u00B7 auto-refresh: 5 seconds"] })] });
}
