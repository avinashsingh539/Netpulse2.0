import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, BookOpen, CheckCircle, ChevronDown, ChevronRight, Clock, Download, Play, XCircle } from 'lucide-react';
import { liveDataSource } from '../data/api/client';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, formatTimestamp } from '../components/ui/PagePrimitives';
import { RunbookDialog } from '../components/RunbookDialog';
function statusColor(status) {
    switch (status) {
        case 'pass': return 'text-[var(--color-success)]';
        case 'warning': return 'text-[var(--color-warning)]';
        case 'failure': return 'text-[var(--color-critical)]';
        case 'pending':
        case 'running': return 'text-[var(--color-info)]';
        case 'unavailable': return 'text-[var(--color-text-muted)]';
        default: return 'text-[var(--color-text-muted)]';
    }
}
function statusBg(status) {
    switch (status) {
        case 'pass': return 'bg-[var(--color-success-bg)] border-[var(--color-success)]/30';
        case 'warning': return 'bg-[var(--color-warning-bg)] border-[var(--color-warning)]/30';
        case 'failure': return 'bg-[var(--color-critical-bg)] border-[var(--color-critical)]/30';
        case 'pending':
        case 'running': return 'bg-[var(--color-info-bg)] border-[var(--color-info)]/30';
        default: return 'bg-[var(--color-surface)] border-[var(--color-border)]';
    }
}
function StatusIcon({ status }) {
    switch (status) {
        case 'pass': return _jsx(CheckCircle, { className: "h-4 w-4 text-[var(--color-success)]" });
        case 'warning': return _jsx(AlertTriangle, { className: "h-4 w-4 text-[var(--color-warning)]" });
        case 'failure': return _jsx(XCircle, { className: "h-4 w-4 text-[var(--color-critical)]" });
        case 'running': return _jsx("div", { className: "h-4 w-4 rounded-full border-2 border-[var(--color-info)] border-t-transparent animate-spin" });
        case 'pending': return _jsx(Clock, { className: "h-4 w-4 text-[var(--color-text-muted)]" });
        default: return _jsx("span", { className: "h-4 w-4 text-[10px] text-[var(--color-text-muted)]", children: "\u2014" });
    }
}
// ── Check result card ─────────────────────────────────────────────────────────
function CheckCard({ result, expanded, onToggle }) {
    return (_jsxs("div", { className: `rounded-md border ${statusBg(result.status)} overflow-hidden`, children: [_jsxs("button", { onClick: onToggle, className: "flex w-full items-center gap-3 px-4 py-3 text-left", children: [_jsx(StatusIcon, { status: result.status }), _jsxs("div", { className: "min-w-0 flex-1", children: [_jsxs("div", { className: "flex items-center gap-2", children: [_jsx("span", { className: "text-xs font-semibold", children: result.check_name }), _jsx("span", { className: `text-[10px] font-mono uppercase ${statusColor(result.status)}`, children: result.status }), result.duration_ms != null && (_jsxs("span", { className: "ml-auto text-[10px] text-[var(--color-text-muted)]", children: [result.duration_ms, " ms"] }))] }), result.explanation && (_jsx("p", { className: "mt-0.5 text-xs text-[var(--color-text-secondary)] line-clamp-1", children: result.explanation }))] }), expanded ? _jsx(ChevronDown, { className: "h-3.5 w-3.5 shrink-0 text-[var(--color-text-muted)]" }) : _jsx(ChevronRight, { className: "h-3.5 w-3.5 shrink-0 text-[var(--color-text-muted)]" })] }), expanded && (_jsxs("div", { className: "border-t border-[var(--color-border)]/40 px-4 py-3 space-y-3", children: [result.explanation && (_jsxs("div", { children: [_jsx("p", { className: "mb-1 text-[10px] font-semibold uppercase text-[var(--color-text-muted)]", children: "Explanation" }), _jsx("p", { className: "text-xs", children: result.explanation })] })), result.recommendation && (_jsxs("div", { className: "rounded-md border border-[var(--color-warning)]/30 bg-[var(--color-warning-bg)] p-3", children: [_jsx("p", { className: "mb-1 text-[10px] font-semibold uppercase text-[var(--color-warning)]", children: "Recommendation" }), _jsx("p", { className: "text-xs", children: result.recommendation })] })), result.evidence && (_jsxs("div", { children: [_jsx("p", { className: "mb-1 text-[10px] font-semibold uppercase text-[var(--color-text-muted)]", children: "Evidence" }), _jsx("pre", { className: "overflow-x-auto rounded-md bg-[var(--color-bg)] p-3 text-[10px] font-mono text-[var(--color-text-secondary)] border border-[var(--color-border)]", children: JSON.stringify(result.evidence, null, 2) })] })), result.error_detail && (_jsxs("div", { children: [_jsx("p", { className: "mb-1 text-[10px] font-semibold uppercase text-[var(--color-critical)]", children: "Error" }), _jsx("p", { className: "text-xs text-[var(--color-critical)]", children: result.error_detail })] })), _jsxs("div", { className: "flex gap-4 text-[10px] text-[var(--color-text-muted)]", children: [result.result_value != null && (_jsxs("span", { className: "font-mono", children: [result.result_value, " ", result.result_unit ?? ''] })), result.completed_at && _jsxs("span", { children: ["Completed: ", formatTimestamp(result.completed_at)] })] })] }))] }));
}
// ── Main page ─────────────────────────────────────────────────────────────────
const CATEGORIES = [
    { value: 'full', label: 'Full diagnostic' },
    { value: 'network', label: 'Network only' },
    { value: 'resource', label: 'Resources only' },
    { value: 'windows', label: 'Windows events' },
];
export default function Troubleshooting() {
    const [hosts, setHosts] = useState([]);
    const [selectedHost, setSelectedHost] = useState('');
    const [category, setCategory] = useState('full');
    const [runs, setRuns] = useState([]);
    const [selectedRunId, setSelectedRunId] = useState('');
    const [runDetail, setRunDetail] = useState(null);
    const [runbooks, setRunbooks] = useState([]);
    const [selectedRunbook, setSelectedRunbook] = useState(null);
    const [expandedChecks, setExpandedChecks] = useState(new Set());
    const [loading, setLoading] = useState(true);
    const [running, setRunning] = useState(false);
    const [error, setError] = useState(null);
    const pollRef = useRef(null);
    const loadHosts = useCallback(async () => {
        const list = await liveDataSource.listHosts();
        setHosts(list);
        if (!selectedHost && list[0])
            setSelectedHost(list[0].host_id);
    }, [selectedHost]);
    const loadRuns = useCallback(async (hostId) => {
        const list = await liveDataSource.listDiagnosticRuns(hostId || selectedHost, 20);
        setRuns(list);
    }, [selectedHost]);
    const loadRunbooks = useCallback(async () => {
        try {
            const list = await liveDataSource.listRunbooks();
            setRunbooks(list);
        }
        catch { /* non-fatal */ }
    }, []);
    useEffect(() => {
        void Promise.all([loadHosts(), loadRunbooks()]).finally(() => setLoading(false));
    }, [loadHosts, loadRunbooks]);
    useEffect(() => {
        if (selectedHost)
            void loadRuns(selectedHost);
    }, [selectedHost, loadRuns]);
    // Poll the selected run until it completes
    useEffect(() => {
        if (!selectedRunId)
            return;
        const poll = async () => {
            try {
                const detail = await liveDataSource.getDiagnosticRun(selectedRunId);
                setRunDetail(detail);
                if (detail.status === 'completed' || detail.status === 'failed') {
                    if (pollRef.current)
                        window.clearInterval(pollRef.current);
                    setRunning(false);
                }
            }
            catch { /* ignore */ }
        };
        void poll();
        pollRef.current = window.setInterval(poll, 2000);
        return () => { if (pollRef.current)
            window.clearInterval(pollRef.current); };
    }, [selectedRunId]);
    const handleRun = useCallback(async () => {
        if (!selectedHost)
            return;
        setRunning(true);
        setError(null);
        setRunDetail(null);
        setExpandedChecks(new Set());
        try {
            const run = await liveDataSource.createDiagnosticRun(selectedHost, category);
            setSelectedRunId(run.id);
            await loadRuns(selectedHost);
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Failed to start diagnostic run');
            setRunning(false);
        }
    }, [selectedHost, category, loadRuns]);
    const handleExport = useCallback(() => {
        if (!runDetail)
            return;
        const data = JSON.stringify(runDetail, null, 2);
        const blob = new Blob([data], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `diagnostic-${runDetail.id}.json`;
        a.click();
        URL.revokeObjectURL(url);
    }, [runDetail]);
    const toggleCheck = (id) => {
        setExpandedChecks(prev => {
            const next = new Set(prev);
            if (next.has(id))
                next.delete(id);
            else
                next.add(id);
            return next;
        });
    };
    const results = runDetail?.results ?? [];
    const failCount = results.filter(r => r.status === 'failure').length;
    const warnCount = results.filter(r => r.status === 'warning').length;
    const passCount = results.filter(r => r.status === 'pass').length;
    if (loading)
        return _jsx(LoadingState, { label: "Loading diagnostics\u2026" });
    return (_jsxs("div", { children: [_jsx(PageHeader, { title: "Diagnostics", description: "Run evidence-based checks against monitored hosts. All results are derived from real telemetry \u2014 never fabricated." }), error && _jsx("div", { className: "mb-4", children: _jsx(ErrorState, { message: error, onRetry: handleRun }) }), _jsxs("div", { className: "grid grid-cols-1 gap-4 xl:grid-cols-[380px_minmax(0,1fr)]", children: [_jsxs("div", { className: "space-y-4", children: [_jsx(Panel, { title: "Run diagnostics", children: _jsxs("div", { className: "space-y-3", children: [_jsxs("div", { children: [_jsx("label", { className: "mb-1.5 block text-xs text-[var(--color-text-muted)]", children: "Host" }), _jsx("select", { value: selectedHost, onChange: e => { setSelectedHost(e.target.value); setRunDetail(null); setSelectedRunId(''); }, className: "w-full rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 py-2 text-xs", children: hosts.map(h => (_jsxs("option", { value: h.host_id, children: [h.hostname, " (", h.host_id, ")"] }, h.host_id))) })] }), _jsxs("div", { children: [_jsx("label", { className: "mb-1.5 block text-xs text-[var(--color-text-muted)]", children: "Category" }), _jsx("div", { className: "grid grid-cols-2 gap-2", children: CATEGORIES.map(cat => (_jsx("button", { onClick: () => setCategory(cat.value), className: `rounded-md border px-3 py-2 text-xs transition-colors ${category === cat.value
                                                            ? 'border-[var(--color-accent)] bg-[var(--color-accent-bg)] text-[var(--color-accent)] font-medium'
                                                            : 'border-[var(--color-border)] text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]'}`, children: cat.label }, cat.value))) })] }), _jsxs("button", { onClick: handleRun, disabled: running || !selectedHost, className: "flex w-full items-center justify-center gap-2 rounded-md bg-[var(--color-accent)] px-4 py-2.5 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-50", children: [_jsx(Play, { className: "h-3.5 w-3.5" }), running ? 'Running…' : 'Run diagnostics'] })] }) }), runs.length > 0 && (_jsx(Panel, { title: "Recent runs", subtitle: `${runs.length} run(s) for selected host`, children: _jsx("div", { className: "space-y-1", children: runs.map(run => (_jsxs("button", { onClick: () => setSelectedRunId(run.id), className: `w-full rounded-md border px-3 py-2 text-left text-xs transition-colors ${selectedRunId === run.id
                                            ? 'border-[var(--color-accent)] bg-[var(--color-accent-bg)]'
                                            : 'border-[var(--color-border)] hover:bg-[var(--color-hover)]'}`, children: [_jsxs("div", { className: "flex items-center justify-between", children: [_jsx("span", { className: "font-medium capitalize", children: run.category }), _jsx("span", { className: `text-[10px] font-mono ${run.status === 'completed' ? 'text-[var(--color-success)]' :
                                                            run.status === 'failed' ? 'text-[var(--color-critical)]' :
                                                                'text-[var(--color-info)]'}`, children: run.status })] }), _jsx("div", { className: "mt-0.5 text-[10px] text-[var(--color-text-muted)]", children: formatTimestamp(run.started_at) })] }, run.id))) }) })), runbooks.length > 0 && (_jsx(Panel, { title: "Runbooks", subtitle: "Troubleshooting playbooks", children: _jsx("div", { className: "space-y-1", children: runbooks.map(rb => (_jsxs("button", { onClick: () => setSelectedRunbook(rb), className: "flex w-full items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-left text-xs hover:bg-[var(--color-hover)]", children: [_jsx(BookOpen, { className: "h-3.5 w-3.5 shrink-0 text-[var(--color-accent)]" }), _jsx("span", { children: rb.title })] }, rb.id))) }) }))] }), _jsx("div", { children: runDetail ? (_jsxs(Panel, { title: `Diagnostic run — ${runDetail.category}`, subtitle: `${runDetail.hostname ?? runDetail.host_id} · ${formatTimestamp(runDetail.started_at)}`, children: [_jsxs("div", { className: "mb-4 flex items-center justify-between", children: [_jsxs("div", { className: "flex gap-4 text-xs", children: [_jsxs("span", { className: "text-[var(--color-success)]", children: ["\u2713 ", passCount, " passed"] }), _jsxs("span", { className: "text-[var(--color-warning)]", children: ["\u26A0 ", warnCount, " warnings"] }), _jsxs("span", { className: "text-[var(--color-critical)]", children: ["\u2715 ", failCount, " failures"] }), _jsxs("span", { className: "text-[var(--color-text-muted)]", children: [results.filter(r => r.status === 'unavailable').length, " unavailable"] })] }), _jsxs("div", { className: "flex gap-2", children: [running && (_jsxs("div", { className: "flex items-center gap-1 text-xs text-[var(--color-info)]", children: [_jsx("div", { className: "h-3 w-3 rounded-full border-2 border-[var(--color-info)] border-t-transparent animate-spin" }), "Running\u2026"] })), (runDetail.status === 'completed' || runDetail.status === 'failed') && (_jsxs("button", { onClick: handleExport, className: "inline-flex items-center gap-1.5 rounded-md border border-[var(--color-border)] px-2 py-1 text-[10px] text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]", children: [_jsx(Download, { className: "h-3 w-3" }), "Export report"] }))] })] }), results.length === 0 ? (_jsxs("div", { className: "flex items-center justify-center py-8", children: [_jsx("div", { className: "h-6 w-6 rounded-full border-2 border-[var(--color-info)] border-t-transparent animate-spin" }), _jsx("span", { className: "ml-3 text-xs text-[var(--color-text-secondary)]", children: "Checks pending\u2026" })] })) : (_jsx("div", { className: "space-y-2", children: results.map(result => (_jsx(CheckCard, { result: result, expanded: expandedChecks.has(result.id), onToggle: () => toggleCheck(result.id) }, result.id))) }))] })) : (_jsx(Panel, { title: "Diagnostic results", subtitle: "Select or run a diagnostic to see results.", children: _jsx(EmptyState, { title: "No diagnostic selected", description: "Select a host and category, then click Run diagnostics. Results appear as each check completes." }) })) })] }), selectedRunbook && (_jsx(RunbookDialog, { runbook: selectedRunbook, onClose: () => setSelectedRunbook(null) }))] }));
}
