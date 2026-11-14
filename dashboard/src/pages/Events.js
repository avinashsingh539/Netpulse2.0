import { Fragment as _Fragment, jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useCallback, useEffect, useRef, useState } from 'react';
import { RefreshCw, Search, X } from 'lucide-react';
import { liveDataSource } from '../data/api/client';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, formatTimestamp } from '../components/ui/PagePrimitives';
// ── helpers ───────────────────────────────────────────────────────────────────
const EVENT_TYPE_LABELS = {
    'host.enrolled': 'Enrolled',
    'host.first_seen': 'First seen',
    'host.online': 'Online',
    'host.stale': 'Stale',
    'host.offline': 'Offline',
    'host.recovered': 'Recovered',
    'agent.heartbeat': 'Heartbeat',
    'metrics.batch': 'Metrics',
    'alert.fired': 'Alert fired',
    'alert.resolved': 'Alert resolved',
    'alert.acknowledged': 'Acknowledged',
    'alert.silenced': 'Silenced',
};
const SEVERITY_DOT = {
    critical: 'bg-[var(--color-critical)]',
    warning: 'bg-[var(--color-warning)]',
    info: 'bg-[var(--color-success)]',
};
const EVENT_TYPE_GROUPS = [
    { label: 'All types', value: '' },
    { label: 'Host lifecycle', value: 'host.' },
    { label: 'Alerts', value: 'alert.' },
    { label: 'Heartbeat', value: 'agent.heartbeat' },
    { label: 'Metrics', value: 'metrics.batch' },
];
function dot(severity) {
    return `h-2 w-2 shrink-0 mt-1.5 rounded-full ${SEVERITY_DOT[severity] ?? 'bg-[var(--color-text-muted)]'}`;
}
// ── Event detail overlay ──────────────────────────────────────────────────────
function EventDetail({ event, onClose }) {
    return (_jsx("div", { className: "fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4", children: _jsxs("div", { className: "w-full max-w-md rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] shadow-xl", children: [_jsxs("div", { className: "flex items-center justify-between border-b border-[var(--color-border)] px-5 py-4", children: [_jsx("span", { className: "text-sm font-semibold", children: "Event detail" }), _jsx("button", { onClick: onClose, children: _jsx(X, { className: "h-4 w-4" }) })] }), _jsxs("div", { className: "p-5 space-y-3 text-xs", children: [_jsxs("dl", { className: "grid grid-cols-2 gap-x-4 gap-y-2", children: [_jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Type" }), _jsx("dd", { className: "mt-0.5 font-mono", children: event.event_type })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Severity" }), _jsx("dd", { className: "mt-0.5 capitalize", children: event.severity })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Time" }), _jsx("dd", { className: "mt-0.5", children: formatTimestamp(event.timestamp) })] }), event.host_id && _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Host" }), _jsx("dd", { className: "mt-0.5 font-mono", children: event.host_id })] }), event.actor && _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Actor" }), _jsx("dd", { className: "mt-0.5", children: event.actor })] }), event.correlation_id && _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Correlation" }), _jsx("dd", { className: "mt-0.5 font-mono text-[10px] break-all", children: event.correlation_id })] })] }), _jsxs("div", { children: [_jsx("p", { className: "text-[var(--color-text-muted)]", children: "Summary" }), _jsx("p", { className: "mt-1 text-[var(--color-text)]", children: event.summary })] }), event.detail && (_jsxs("div", { children: [_jsx("p", { className: "text-[var(--color-text-muted)]", children: "Detail" }), _jsx("pre", { className: "mt-1 overflow-x-auto rounded-md bg-[var(--color-bg)] p-3 text-[10px] text-[var(--color-text-secondary)]", children: JSON.stringify(event.detail, null, 2) })] }))] })] }) }));
}
// ── Main page ─────────────────────────────────────────────────────────────────
const PAGE_SIZE = 50;
export default function Events() {
    const [events, setEvents] = useState([]);
    const [hosts, setHosts] = useState([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const [selected, setSelected] = useState(null);
    // Filters
    const [search, setSearch] = useState('');
    const [hostFilter, setHostFilter] = useState('');
    const [typeFilter, setTypeFilter] = useState('');
    const [severityFilter, setSeverityFilter] = useState('');
    const [offset, setOffset] = useState(0);
    const timerRef = useRef(null);
    const refresh = useCallback(async () => {
        try {
            const params = { limit: PAGE_SIZE, offset };
            if (hostFilter)
                params.host_id = hostFilter;
            if (typeFilter)
                params.event_type = typeFilter;
            if (severityFilter)
                params.severity = severityFilter;
            if (search)
                params.search = search;
            const [evs, hostList] = await Promise.all([
                liveDataSource.listEvents(params),
                liveDataSource.listHosts(),
            ]);
            setEvents(evs);
            setHosts(hostList);
            setError(null);
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Could not load events');
        }
        finally {
            setLoading(false);
        }
    }, [search, hostFilter, typeFilter, severityFilter, offset]);
    useEffect(() => {
        setOffset(0);
    }, [search, hostFilter, typeFilter, severityFilter]);
    useEffect(() => {
        void refresh();
        timerRef.current = window.setInterval(() => {
            // Auto-refresh only when on first page and no search active.
            if (offset === 0 && !search)
                void refresh();
        }, 15000);
        return () => { if (timerRef.current)
            window.clearInterval(timerRef.current); };
    }, [refresh, offset, search]);
    if (loading)
        return _jsx(LoadingState, { label: "Loading event history\u2026" });
    const hasPrev = offset > 0;
    const hasNext = events.length === PAGE_SIZE;
    return (_jsxs("div", { children: [_jsx(PageHeader, { title: "Events & history", description: "Append-only operational event log. Records are never modified after creation.", action: _jsxs("button", { onClick: () => void refresh(), className: "inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]", children: [_jsx(RefreshCw, { className: "h-3.5 w-3.5" }), "Refresh"] }) }), error && _jsx("div", { className: "mb-4", children: _jsx(ErrorState, { message: error, onRetry: () => void refresh() }) }), _jsxs(Panel, { children: [_jsxs("div", { className: "mb-4 flex flex-wrap items-center gap-2", children: [_jsxs("div", { className: "relative", children: [_jsx(Search, { className: "absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--color-text-muted)]" }), _jsx("input", { value: search, onChange: e => setSearch(e.target.value), placeholder: "Search summaries\u2026", className: "h-8 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] pl-8 pr-3 text-xs focus:outline-none focus:ring-1 focus:ring-[var(--color-accent)]" })] }), _jsxs("select", { value: hostFilter, onChange: e => setHostFilter(e.target.value), className: "h-8 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-xs", children: [_jsx("option", { value: "", children: "All hosts" }), hosts.map(h => _jsx("option", { value: h.host_id, children: h.hostname }, h.host_id))] }), _jsx("select", { value: typeFilter, onChange: e => setTypeFilter(e.target.value), className: "h-8 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-xs", children: EVENT_TYPE_GROUPS.map(g => (_jsx("option", { value: g.value, children: g.label }, g.value))) }), _jsxs("select", { value: severityFilter, onChange: e => setSeverityFilter(e.target.value), className: "h-8 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-xs", children: [_jsx("option", { value: "", children: "All severities" }), _jsx("option", { value: "critical", children: "Critical" }), _jsx("option", { value: "warning", children: "Warning" }), _jsx("option", { value: "info", children: "Info" })] }), (search || hostFilter || typeFilter || severityFilter) && (_jsxs("button", { onClick: () => { setSearch(''); setHostFilter(''); setTypeFilter(''); setSeverityFilter(''); }, className: "inline-flex items-center gap-1 rounded-md border border-[var(--color-border)] px-2 py-1.5 text-xs text-[var(--color-text-muted)] hover:bg-[var(--color-hover)]", children: [_jsx(X, { className: "h-3 w-3" }), "Clear"] }))] }), events.length === 0 ? (_jsx(EmptyState, { title: "No events recorded", description: "The event log captures agent enrollments, heartbeats, host lifecycle transitions and alert activity. Events appear as the system runs." })) : (_jsxs(_Fragment, { children: [_jsx("div", { className: "space-y-0 divide-y divide-[var(--color-border)]/60", children: events.map(ev => (_jsxs("div", { onClick: () => setSelected(ev), className: "flex cursor-pointer items-start gap-3 py-3 px-1 hover:bg-[var(--color-hover)] transition-colors rounded-sm", children: [_jsx("span", { className: dot(ev.severity) }), _jsxs("div", { className: "min-w-0 flex-1", children: [_jsxs("div", { className: "flex flex-wrap items-center gap-2", children: [_jsx("span", { className: "text-xs font-medium leading-snug", children: ev.summary }), ev.event_type && (_jsx("span", { className: "rounded-full bg-[var(--color-surface)] px-1.5 py-0.5 text-[10px] text-[var(--color-text-muted)] border border-[var(--color-border)]", children: EVENT_TYPE_LABELS[ev.event_type] ?? ev.event_type }))] }), _jsxs("p", { className: "mt-0.5 text-[10px] text-[var(--color-text-muted)]", children: [formatTimestamp(ev.timestamp), ev.host_id && ` · ${ev.host_id}`, ev.actor && ` · by ${ev.actor}`] })] })] }, ev.id))) }), _jsxs("div", { className: "mt-4 flex items-center justify-between gap-3 border-t border-[var(--color-border)] pt-3", children: [_jsxs("span", { className: "text-xs text-[var(--color-text-muted)]", children: ["Showing ", offset + 1, "\u2013", offset + events.length, !hasNext ? ` of ${offset + events.length}` : '+'] }), _jsxs("div", { className: "flex gap-2", children: [_jsx("button", { disabled: !hasPrev, onClick: () => setOffset(o => Math.max(0, o - PAGE_SIZE)), className: "rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs disabled:opacity-40 hover:bg-[var(--color-hover)]", children: "\u2190 Previous" }), _jsx("button", { disabled: !hasNext, onClick: () => setOffset(o => o + PAGE_SIZE), className: "rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs disabled:opacity-40 hover:bg-[var(--color-hover)]", children: "Next \u2192" })] })] })] }))] }), selected && _jsx(EventDetail, { event: selected, onClose: () => setSelected(null) })] }));
}
