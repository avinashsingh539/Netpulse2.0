import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useCallback, useEffect, useState } from 'react';
import { liveDataSource } from '../data/api/client';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge, formatTimestamp } from '../components/ui/PagePrimitives';
export default function Troubleshooting() {
    const [hosts, setHosts] = useState([]);
    const [selected, setSelected] = useState('');
    const [checks, setChecks] = useState([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const refresh = useCallback(async () => {
        try {
            const list = await liveDataSource.listHosts();
            setHosts(list);
            const id = selected || list[0]?.host_id;
            if (id) {
                if (!selected)
                    setSelected(id);
                setChecks(await liveDataSource.listDiagnostics(id));
            }
            else
                setChecks([]);
            setError(null);
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Could not load diagnostics');
        }
        finally {
            setLoading(false);
        }
    }, [selected]);
    useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 15000); return () => window.clearInterval(timer); }, [refresh]);
    if (loading)
        return _jsx(LoadingState, { label: "Loading diagnostics\u2026" });
    return _jsxs("div", { children: [_jsx(PageHeader, { title: "Troubleshooting", description: "Diagnostic records associated with monitored hosts." }), error && _jsx("div", { className: "mb-4", children: _jsx(ErrorState, { message: error, onRetry: () => void refresh() }) }), _jsxs(Panel, { title: "Diagnostic checks", subtitle: "Only persisted backend diagnostics are shown; recommendations are not fabricated.", children: [_jsx("div", { className: "mb-4", children: _jsx("select", { value: selected, onChange: event => setSelected(event.target.value), className: "max-w-sm rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 py-2 text-xs", children: hosts.map(host => _jsxs("option", { value: host.host_id, children: [host.hostname, " (", host.host_id, ")"] }, host.host_id)) }) }), checks.length === 0 ? _jsx(EmptyState, { title: "No diagnostic records", description: "The diagnostics table is currently empty for this host. Network and resource telemetry remains available in the other views." }) : _jsx("div", { className: "space-y-2", children: checks.map(check => _jsxs("div", { className: "flex flex-col gap-2 rounded-md border border-[var(--color-border)] p-3 sm:flex-row sm:items-center sm:justify-between", children: [_jsxs("div", { children: [_jsx("p", { className: "text-xs font-medium", children: check.check_name }), _jsx("p", { className: "mt-1 text-xs text-[var(--color-text-secondary)]", children: check.message ?? 'No additional details' }), _jsx("p", { className: "mt-1 text-[10px] text-[var(--color-text-muted)]", children: formatTimestamp(check.timestamp) })] }), _jsxs("div", { className: "flex gap-2", children: [_jsx(StatusBadge, { status: check.result }), _jsx(StatusBadge, { status: check.severity })] })] }, check.id)) })] })] });
}
