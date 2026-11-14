import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useCallback, useEffect, useMemo, useState } from 'react';
import { RefreshCw, Search } from 'lucide-react';
import { Link } from 'react-router-dom';
import { liveDataSource } from '../data/api/client';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge, formatTimestamp } from '../components/ui/PagePrimitives';
export default function Devices() {
    const [hosts, setHosts] = useState([]);
    const [search, setSearch] = useState('');
    const [status, setStatus] = useState('all');
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const refresh = useCallback(async () => {
        try {
            setHosts(await liveDataSource.listHosts());
            setError(null);
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Failed to load hosts');
        }
        finally {
            setLoading(false);
        }
    }, []);
    useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 5000); return () => window.clearInterval(timer); }, [refresh]);
    const filtered = useMemo(() => hosts.filter(host => (status === 'all' || host.status === status) && `${host.host_id} ${host.hostname} ${host.last_ip ?? ''}`.toLowerCase().includes(search.toLowerCase())), [hosts, search, status]);
    if (loading)
        return _jsx(LoadingState, { label: "Loading hosts\u2026" });
    return _jsxs("div", { children: [_jsx(PageHeader, { title: "Hosts", description: "Enrolled devices and their current heartbeat status.", action: _jsxs("button", { onClick: () => void refresh(), className: "inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)]", children: [_jsx(RefreshCw, { className: "h-3.5 w-3.5" }), "Refresh"] }) }), error && _jsx("div", { className: "mb-4", children: _jsx(ErrorState, { message: error, onRetry: () => void refresh() }) }), _jsxs(Panel, { children: [_jsxs("div", { className: "mb-4 flex flex-col gap-3 sm:flex-row sm:items-center", children: [_jsxs("div", { className: "relative max-w-md flex-1", children: [_jsx(Search, { className: "absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--color-text-muted)]" }), _jsx("input", { value: search, onChange: event => setSearch(event.target.value), placeholder: "Search hostname, ID or IP", className: "w-full rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] py-2 pl-9 pr-3 text-xs text-[var(--color-text)] outline-none focus:border-[var(--color-accent)]" })] }), _jsxs("select", { value: status, onChange: event => setStatus(event.target.value), className: "rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 py-2 text-xs text-[var(--color-text)]", children: [_jsx("option", { value: "all", children: "All statuses" }), _jsx("option", { value: "online", children: "Online" }), _jsx("option", { value: "stale", children: "Stale" }), _jsx("option", { value: "offline", children: "Offline" }), _jsx("option", { value: "unknown", children: "Unknown" })] })] }), filtered.length === 0 ? _jsx(EmptyState, { title: "No matching hosts", description: "Check the filter or enroll a new monitoring agent." }) : _jsx("div", { className: "overflow-x-auto", children: _jsxs("table", { className: "w-full min-w-[680px] text-left text-xs", children: [_jsx("thead", { className: "border-b border-[var(--color-border)] text-[var(--color-text-muted)]", children: _jsx("tr", { children: ['HOST', 'STATUS', 'IP ADDRESS', 'SUBNET', 'LAST SEEN'].map(x => _jsx("th", { className: "px-3 py-3 font-medium", children: x }, x)) }) }), _jsx("tbody", { children: filtered.map(host => _jsxs("tr", { className: "border-b border-[var(--color-border)]/70 hover:bg-[var(--color-hover)]/50", children: [_jsxs("td", { className: "px-3 py-3", children: [_jsx(Link, { to: `/devices/${encodeURIComponent(host.host_id)}`, className: "font-medium text-[var(--color-accent)] hover:underline", children: host.hostname }), _jsx("p", { className: "mt-1 font-mono text-[10px] text-[var(--color-text-muted)]", children: host.host_id })] }), _jsx("td", { className: "px-3 py-3", children: _jsx(StatusBadge, { status: host.status }) }), _jsx("td", { className: "px-3 py-3 font-mono", children: host.last_ip ?? '—' }), _jsx("td", { className: "px-3 py-3", children: host.subnet_id ?? '—' }), _jsx("td", { className: "px-3 py-3 text-[var(--color-text-secondary)]", children: formatTimestamp(host.last_seen) })] }, host.host_id)) })] }) })] })] });
}
