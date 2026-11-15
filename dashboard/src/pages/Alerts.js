import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useCallback, useEffect, useRef, useState } from 'react';
import { AlertCircle, Bell, BellOff, Check, ChevronRight, Edit2, Plus, RefreshCw, Settings, Trash2, X } from 'lucide-react';
import { liveDataSource } from '../data/api/client';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge, formatTimestamp } from '../components/ui/PagePrimitives';
import { RunbookDialog } from '../components/RunbookDialog';
// ── helpers ──────────────────────────────────────────────────────────────────
function severityColor(s) {
    if (s === 'critical')
        return 'text-[var(--color-critical)]';
    if (s === 'warning')
        return 'text-[var(--color-warning)]';
    return 'text-[var(--color-text-secondary)]';
}
function severityBg(s) {
    if (s === 'critical')
        return 'bg-[var(--color-critical)]/10 border-[var(--color-critical)]/30';
    if (s === 'warning')
        return 'bg-[var(--color-warning)]/10 border-[var(--color-warning)]/30';
    return 'bg-[var(--color-surface)] border-[var(--color-border)]';
}
function durationLabel(ms) {
    const s = Math.floor(ms / 1000);
    if (s < 60)
        return `${s}s`;
    if (s < 3600)
        return `${Math.floor(s / 60)}m`;
    return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
}
const OPERATORS = {
    gt: '>', gte: '≥', lt: '<', lte: '≤', eq: '=',
    heartbeat_missed: 'missed', missing: 'absent',
};
const CATEGORIES = [
    'availability', 'resource', 'network',
    'windows_os', 'application', 'hardware', 'storage', 'thermal', 'battery',
];
const SEVERITIES = ['info', 'warning', 'critical'];
const METRIC_OPTIONS = [
    'cpu.total', 'mem.used_pct', 'disk.used_pct', 'net.rx', 'net.tx',
    'probe.latency', 'probe.loss',
];
const CATEGORY_LABELS = {
    availability: 'Availability',
    resource: 'Resource',
    network: 'Network',
    windows_os: 'Windows OS',
    application: 'Application',
    hardware: 'Hardware',
    storage: 'Storage',
    thermal: 'Thermal',
    battery: 'Battery',
};
function relatedRunbookId(alert) {
    const metricId = (alert.metric_id ?? '').toLowerCase();
    const code = alert.code.toLowerCase();
    if (code.includes('heartbeat') || code.includes('offline'))
        return 'rb-host-not-responding';
    if (metricId === 'cpu.total')
        return 'rb-high-cpu';
    if (metricId === 'mem.used_pct')
        return 'rb-high-memory';
    if (metricId === 'disk.used_pct' || alert.code.toLowerCase().includes('disk'))
        return 'rb-low-disk';
    if (metricId === 'probe.loss' || code.includes('packet_loss'))
        return 'rb-packet-loss';
    if (metricId.startsWith('probe.') || metricId.startsWith('net.') || /dns|internet|network/.test(code)) {
        return 'rb-internet-unavailable';
    }
    return null;
}
// ── Alert detail panel ────────────────────────────────────────────────────────
function AlertDetail({ alert, onClose, onAck, onResolve, onSilence, silenceMinutes }) {
    const [full, setFull] = useState(null);
    const [loading, setLoading] = useState(true);
    const [runbook, setRunbook] = useState(null);
    const [runbookError, setRunbookError] = useState(null);
    const [showRunbook, setShowRunbook] = useState(false);
    useEffect(() => {
        setLoading(true);
        liveDataSource.getAlert(alert.id)
            .then(d => setFull(d))
            .catch(() => setFull(alert))
            .finally(() => setLoading(false));
    }, [alert.id]);
    const a = full ?? alert;
    const dur = a.created_at ? durationLabel(Date.now() - a.created_at) : '—';
    const isSilenced = a.silenced_until && a.silenced_until > Date.now();
    const runbookId = relatedRunbookId(a);
    useEffect(() => {
        if (!runbookId) {
            setRunbook(null);
            setRunbookError(null);
            return;
        }
        let active = true;
        setRunbook(null);
        setRunbookError(null);
        liveDataSource.getRunbook(runbookId)
            .then(value => { if (active)
            setRunbook(value); })
            .catch(cause => {
            if (active)
                setRunbookError(cause instanceof Error ? cause.message : 'Failed to load related runbook');
        });
        return () => { active = false; };
    }, [runbookId]);
    // Parse evidence JSON if present
    let evidence = null;
    if (a.evidence) {
        try {
            evidence = typeof a.evidence === 'string'
                ? JSON.parse(a.evidence)
                : a.evidence;
        }
        catch {
            evidence = null;
        }
    }
    return (_jsxs("aside", { className: "fixed inset-y-0 right-0 z-50 flex w-full max-w-[520px] flex-col border-l border-[var(--color-border)] bg-[var(--color-surface)] shadow-xl", children: [_jsxs("div", { className: "flex h-14 items-center justify-between border-b border-[var(--color-border)] px-4", children: [_jsx("span", { className: "text-sm font-semibold", children: "Alert detail" }), _jsx("button", { onClick: onClose, className: "rounded-md p-1.5 hover:bg-[var(--color-hover)]", children: _jsx(X, { className: "h-4 w-4" }) })] }), loading ? _jsx("div", { className: "flex flex-1 items-center justify-center", children: _jsx(LoadingState, {}) }) : (_jsxs("div", { className: "flex-1 overflow-y-auto p-4 space-y-4", children: [_jsx("div", { className: `rounded-lg border p-4 ${severityBg(a.severity)}`, children: _jsxs("div", { className: "flex items-start gap-3", children: [_jsx(AlertCircle, { className: `mt-0.5 h-5 w-5 shrink-0 ${severityColor(a.severity)}` }), _jsxs("div", { className: "min-w-0", children: [_jsx("p", { className: "font-semibold text-sm leading-snug", children: a.title }), a.description && _jsx("p", { className: "mt-1 text-xs text-[var(--color-text-secondary)]", children: a.description })] })] }) }), _jsxs("dl", { className: "grid grid-cols-2 gap-x-4 gap-y-3 text-xs", children: [_jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Host" }), _jsx("dd", { className: "mt-0.5 font-mono font-medium", children: a.hostname || a.host_id })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Status" }), _jsx("dd", { className: "mt-0.5", children: _jsx(StatusBadge, { status: a.status }) })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Severity" }), _jsx("dd", { className: `mt-0.5 font-semibold uppercase text-[10px] tracking-wide ${severityColor(a.severity)}`, children: a.severity })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Duration" }), _jsx("dd", { className: "mt-0.5", children: dur })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Started" }), _jsx("dd", { className: "mt-0.5", children: formatTimestamp(a.created_at) })] }), a.resolved_at && _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Resolved" }), _jsx("dd", { className: "mt-0.5", children: formatTimestamp(a.resolved_at) })] }), a.value != null && _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Current value" }), _jsx("dd", { className: "mt-0.5 font-mono", children: a.value })] }), a.threshold != null && _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Threshold" }), _jsx("dd", { className: "mt-0.5 font-mono", children: a.threshold })] }), a.last_seen && _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Last heartbeat" }), _jsx("dd", { className: "mt-0.5", children: formatTimestamp(a.last_seen) })] }), a.acknowledged_by && _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Acked by" }), _jsx("dd", { className: "mt-0.5", children: a.acknowledged_by })] }), isSilenced && _jsxs("div", { className: "col-span-2", children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Silenced until" }), _jsx("dd", { className: "mt-0.5", children: formatTimestamp(a.silenced_until) })] })] }), evidence && evidence.type === 'heartbeat_missed' && (_jsxs(Panel, { title: "Heartbeat evidence", children: [_jsxs("dl", { className: "grid grid-cols-2 gap-x-4 gap-y-2 text-xs", children: [_jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Last heartbeat" }), _jsx("dd", { className: "mt-0.5 font-mono", children: evidence.last_heartbeat_ms ? formatTimestamp(evidence.last_heartbeat_ms) : 'never' })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Age at detection" }), _jsx("dd", { className: "mt-0.5 font-mono", children: evidence.age_seconds != null ? `${String(evidence.age_seconds)}s` : '—' })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Configured timeout" }), _jsxs("dd", { className: "mt-0.5 font-mono", children: [String(evidence.configured_timeout_seconds), "s"] })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Detected at" }), _jsx("dd", { className: "mt-0.5 font-mono", children: evidence.detected_at_ms ? formatTimestamp(evidence.detected_at_ms) : '—' })] })] }), _jsx("p", { className: "mt-2 text-[10px] text-[var(--color-text-muted)]", children: "Assessment: This alert was triggered by a missed heartbeat. The root cause (agent stopped, OS shutdown, network disconnect, OS unresponsive) cannot be determined from a missed heartbeat alone." })] })), evidence && evidence.type === 'windows_event' && (_jsxs(Panel, { title: "Windows event evidence", children: [_jsxs("dl", { className: "grid grid-cols-2 gap-x-4 gap-y-2 text-xs", children: [_jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Channel" }), _jsx("dd", { className: "mt-0.5 font-mono", children: String(evidence.channel ?? '—') })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Provider" }), _jsx("dd", { className: "mt-0.5 font-mono break-all", children: String(evidence.provider ?? '—') })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Event ID" }), _jsx("dd", { className: "mt-0.5 font-mono", children: String(evidence.event_id ?? '—') })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Record ID" }), _jsx("dd", { className: "mt-0.5 font-mono", children: String(evidence.event_record_id ?? '—') })] }), !!evidence.stop_code_hex && _jsxs("div", { className: "col-span-2", children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Stop code" }), _jsxs("dd", { className: "mt-0.5 font-mono font-semibold text-[var(--color-critical)]", children: [String(evidence.stop_code_hex), " \u2014 ", String(evidence.stop_code_name ?? 'unknown')] })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Event time" }), _jsx("dd", { className: "mt-0.5", children: evidence.event_time_ms ? formatTimestamp(evidence.event_time_ms) : '—' })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Detected at" }), _jsx("dd", { className: "mt-0.5", children: evidence.detected_at_ms ? formatTimestamp(evidence.detected_at_ms) : '—' })] }), !!evidence.confidence && _jsxs("div", { className: "col-span-2", children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Confidence" }), _jsx("dd", { className: "mt-0.5 font-mono", children: String(evidence.confidence) })] }), !!evidence.app_name && _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Application" }), _jsx("dd", { className: "mt-0.5 font-mono", children: String(evidence.app_name) })] }), !!evidence.exception_code && _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Exception code" }), _jsx("dd", { className: "mt-0.5 font-mono", children: String(evidence.exception_code) })] })] }), _jsx("p", { className: "mt-2 text-[10px] text-[var(--color-text-muted)]", children: "Assessment: Evidence is sourced from actual Windows Event Log records uploaded by the agent after system recovery. The root cause requires further investigation." })] })), evidence && evidence.type === 'disk_health' && (() => {
                        const hs = String(evidence.health_status ?? 'unknown');
                        const relOk = !!evidence.reliability_supported;
                        return (_jsx(Panel, { title: "Disk health evidence", children: _jsxs("dl", { className: "grid grid-cols-2 gap-x-4 gap-y-2 text-xs", children: [_jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Device" }), _jsx("dd", { className: "mt-0.5 font-mono", children: String(evidence.device_id ?? '—') })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Model" }), _jsx("dd", { className: "mt-0.5", children: String(evidence.model ?? '—') })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Health status" }), _jsx("dd", { className: `mt-0.5 font-semibold ${hs === 'Unhealthy' ? 'text-[var(--color-critical)]' : 'text-[var(--color-warning)]'}`, children: hs })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Op. status" }), _jsx("dd", { className: "mt-0.5", children: String(evidence.operational_status ?? '—') })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Reliability data" }), _jsx("dd", { className: "mt-0.5", children: relOk ? 'Supported' : 'Not available from this hardware/driver' })] }), evidence.uncorrected_read_errors != null && _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Uncorrected reads" }), _jsx("dd", { className: "mt-0.5 font-mono", children: String(evidence.uncorrected_read_errors) })] }), evidence.uncorrected_write_errors != null && _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Uncorrected writes" }), _jsx("dd", { className: "mt-0.5 font-mono", children: String(evidence.uncorrected_write_errors) })] }), evidence.temperature != null && _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Temperature" }), _jsxs("dd", { className: "mt-0.5 font-mono", children: [String(evidence.temperature), "\u00B0C"] })] }), evidence.wear != null && _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Wear" }), _jsxs("dd", { className: "mt-0.5 font-mono", children: [String(evidence.wear), "%"] })] })] }) }));
                    })(), runbookId && (_jsx(Panel, { title: "Related troubleshooting runbook", children: runbookError ? (_jsxs("p", { className: "text-xs text-[var(--color-critical)]", children: ["Could not load the related runbook: ", runbookError] })) : runbook ? (_jsxs("div", { children: [_jsx("p", { className: "text-xs font-medium", children: runbook.title }), _jsx("p", { className: "mt-1 text-xs text-[var(--color-text-secondary)]", children: runbook.description }), _jsx("button", { onClick: () => setShowRunbook(true), className: "mt-3 rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs hover:bg-[var(--color-hover)]", children: "View diagnostic sequence" })] })) : (_jsx("p", { className: "text-xs text-[var(--color-text-secondary)]", children: "Loading related runbook\u2026" })) })), a.status !== 'resolved' && (_jsxs("div", { className: "flex flex-wrap gap-2", children: [a.status !== 'acknowledged' && (_jsxs("button", { onClick: () => onAck(a.id), className: "inline-flex items-center gap-1.5 rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs hover:bg-[var(--color-hover)]", children: [_jsx(Check, { className: "h-3 w-3" }), "Acknowledge"] })), _jsxs("button", { onClick: () => onSilence(a.id), className: "inline-flex items-center gap-1.5 rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs hover:bg-[var(--color-hover)]", children: [_jsx(BellOff, { className: "h-3 w-3" }), "Silence ", silenceMinutes >= 60 && silenceMinutes % 60 === 0 ? `${silenceMinutes / 60}h` : `${silenceMinutes}m`] }), _jsxs("button", { onClick: () => onResolve(a.id), className: "inline-flex items-center gap-1.5 rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs text-[var(--color-critical)] hover:bg-[var(--color-critical)]/10", children: [_jsx(Check, { className: "h-3 w-3" }), "Resolve"] })] })), a.related_events && a.related_events.length > 0 && (_jsx(Panel, { title: "Related events", children: _jsx("div", { className: "space-y-1.5", children: a.related_events.map(ev => (_jsxs("div", { className: "flex items-start gap-3 text-xs", children: [_jsx("span", { className: "mt-0.5 shrink-0 text-[10px] text-[var(--color-text-muted)]", children: formatTimestamp(ev.timestamp) }), _jsx("span", { className: `shrink-0 mt-0.5 ${severityColor(ev.severity)}`, children: "\u25CF" }), _jsx("span", { className: "text-[var(--color-text-secondary)]", children: ev.summary })] }, ev.id))) }) }))] })), showRunbook && runbook && (_jsx(RunbookDialog, { runbook: runbook, onClose: () => setShowRunbook(false) }))] }));
}
// ── Rule editor modal ─────────────────────────────────────────────────────────
function RuleEditor({ initial, onSave, onClose }) {
    const [form, setForm] = useState({
        name: initial?.name ?? '',
        description: initial?.description ?? '',
        category: initial?.category ?? 'resource',
        metric_id: initial?.metric_id ?? 'cpu.total',
        operator: initial?.operator ?? 'gt',
        threshold: initial?.threshold ?? 80,
        duration_seconds: initial?.duration_seconds ?? 0,
        eval_window_seconds: initial?.eval_window_seconds ?? 300,
        severity: initial?.severity ?? 'warning',
        enabled: initial ? initial.enabled === 1 : true,
        grace_period_seconds: initial?.grace_period_seconds ?? 120,
    });
    const [saving, setSaving] = useState(false);
    const field = (key, value) => setForm(prev => ({ ...prev, [key]: value }));
    const handleSubmit = async () => {
        if (!form.name.trim())
            return;
        setSaving(true);
        try {
            onSave(form);
        }
        finally {
            setSaving(false);
        }
    };
    const lbl = 'block text-xs text-[var(--color-text-muted)] mb-1';
    const inp = 'w-full rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 py-2 text-xs focus:outline-none focus:ring-1 focus:ring-[var(--color-accent)]';
    return (_jsx("div", { className: "fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4", children: _jsxs("div", { className: "w-full max-w-lg rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] shadow-xl", children: [_jsxs("div", { className: "flex items-center justify-between border-b border-[var(--color-border)] px-5 py-4", children: [_jsx("h3", { className: "text-sm font-semibold", children: initial ? 'Edit rule' : 'New alert rule' }), _jsx("button", { onClick: onClose, children: _jsx(X, { className: "h-4 w-4" }) })] }), _jsxs("div", { className: "max-h-[70vh] overflow-y-auto p-5 space-y-4", children: [_jsxs("div", { children: [_jsx("label", { className: lbl, children: "Rule name *" }), _jsx("input", { className: inp, value: form.name, onChange: e => field('name', e.target.value), placeholder: "e.g. CPU high" })] }), _jsxs("div", { children: [_jsx("label", { className: lbl, children: "Description" }), _jsx("input", { className: inp, value: form.description ?? '', onChange: e => field('description', e.target.value) })] }), _jsxs("div", { className: "grid grid-cols-2 gap-3", children: [_jsxs("div", { children: [_jsx("label", { className: lbl, children: "Category" }), _jsx("select", { className: inp, value: form.category, onChange: e => field('category', e.target.value), children: CATEGORIES.map(c => _jsx("option", { children: c }, c)) })] }), _jsxs("div", { children: [_jsx("label", { className: lbl, children: "Severity" }), _jsx("select", { className: inp, value: form.severity, onChange: e => field('severity', e.target.value), children: SEVERITIES.map(s => _jsx("option", { children: s }, s)) })] }), _jsxs("div", { children: [_jsx("label", { className: lbl, children: "Metric" }), _jsxs("select", { className: inp, value: form.metric_id ?? '', onChange: e => field('metric_id', e.target.value), children: [_jsx("option", { value: "", children: "\u2014 none \u2014" }), METRIC_OPTIONS.map(m => _jsx("option", { children: m }, m))] })] }), _jsxs("div", { children: [_jsx("label", { className: lbl, children: "Operator" }), _jsx("select", { className: inp, value: form.operator, onChange: e => field('operator', e.target.value), children: Object.entries(OPERATORS).map(([k, v]) => _jsxs("option", { value: k, children: [k, " (", v, ")"] }, k)) })] }), _jsxs("div", { children: [_jsx("label", { className: lbl, children: "Threshold" }), _jsx("input", { type: "number", className: inp, value: form.threshold, onChange: e => field('threshold', Number(e.target.value)) })] }), _jsxs("div", { children: [_jsx("label", { className: lbl, children: "Duration (s)" }), _jsx("input", { type: "number", min: 0, className: inp, value: form.duration_seconds, onChange: e => field('duration_seconds', Number(e.target.value)) })] }), _jsxs("div", { children: [_jsx("label", { className: lbl, children: "Eval window (s)" }), _jsx("input", { type: "number", min: 30, className: inp, value: form.eval_window_seconds, onChange: e => field('eval_window_seconds', Number(e.target.value)) })] }), _jsxs("div", { children: [_jsx("label", { className: lbl, children: "Grace period (s)" }), _jsx("input", { type: "number", min: 0, className: inp, value: form.grace_period_seconds, onChange: e => field('grace_period_seconds', Number(e.target.value)) })] })] }), _jsxs("label", { className: "flex items-center gap-2 text-xs cursor-pointer", children: [_jsx("input", { type: "checkbox", checked: !!form.enabled, onChange: e => field('enabled', e.target.checked), className: "h-3.5 w-3.5" }), "Enabled"] })] }), _jsxs("div", { className: "flex justify-end gap-2 border-t border-[var(--color-border)] px-5 py-4", children: [_jsx("button", { onClick: onClose, className: "rounded-md border border-[var(--color-border)] px-4 py-2 text-xs hover:bg-[var(--color-hover)]", children: "Cancel" }), _jsx("button", { onClick: handleSubmit, disabled: saving || !form.name.trim(), className: "rounded-md bg-[var(--color-accent)] px-4 py-2 text-xs text-white disabled:opacity-50", children: saving ? 'Saving…' : 'Save' })] })] }) }));
}
export default function Alerts() {
    const [tab, setTab] = useState('alerts');
    const [alerts, setAlerts] = useState([]);
    const [rules, setRules] = useState([]);
    const [summary, setSummary] = useState(null);
    const [statusFilter, setStatusFilter] = useState('active');
    const [severityFilter, setSeverityFilter] = useState('all');
    const [categoryFilter, setCategoryFilter] = useState('all');
    const [search, setSearch] = useState('');
    const [selectedAlert, setSelectedAlert] = useState(null);
    const [editRule, setEditRule] = useState(undefined); // undefined=closed, null=new
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const [actionError, setActionError] = useState(null);
    const [silenceMinutes, setSilenceMinutes] = useState(60);
    const timerRef = useRef(null);
    const refreshAlerts = useCallback(async () => {
        try {
            const params = { limit: 300 };
            if (statusFilter !== 'all')
                params.status = statusFilter;
            if (severityFilter !== 'all')
                params.severity = severityFilter;
            const [a, s] = await Promise.all([
                liveDataSource.listAlerts(params),
                liveDataSource.alertSummary().catch(() => null),
            ]);
            setAlerts(a);
            setSummary(s);
            setError(null);
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Could not load alerts');
        }
        finally {
            setLoading(false);
        }
    }, [statusFilter, severityFilter]);
    const refreshRules = useCallback(async () => {
        try {
            setRules(await liveDataSource.listAlertRules());
        }
        catch { /* non-fatal */ }
    }, []);
    useEffect(() => {
        void refreshAlerts();
        void refreshRules();
        liveDataSource.getSettings('alerting')
            .then(settings => {
            const configured = Number(settings.alerting?.silence_default_minutes?.value);
            if (Number.isFinite(configured) && configured > 0)
                setSilenceMinutes(configured);
        })
            .catch(cause => setActionError(cause instanceof Error ? cause.message : 'Failed to load alert silence setting'));
        timerRef.current = window.setInterval(() => { void refreshAlerts(); }, 10000);
        return () => { if (timerRef.current)
            window.clearInterval(timerRef.current); };
    }, [refreshAlerts, refreshRules]);
    const doAck = useCallback(async (id) => {
        try {
            await liveDataSource.acknowledgeAlert(id);
            void refreshAlerts();
            setSelectedAlert(null);
        }
        catch (e) {
            setActionError(e instanceof Error ? e.message : 'Failed');
        }
    }, [refreshAlerts]);
    const doResolve = useCallback(async (id) => {
        try {
            await liveDataSource.resolveAlert(id);
            void refreshAlerts();
            setSelectedAlert(null);
        }
        catch (e) {
            setActionError(e instanceof Error ? e.message : 'Failed');
        }
    }, [refreshAlerts]);
    const doSilence = useCallback(async (id) => {
        try {
            await liveDataSource.silenceAlert(id, silenceMinutes * 60);
            void refreshAlerts();
        }
        catch (e) {
            setActionError(e instanceof Error ? e.message : 'Failed');
        }
    }, [refreshAlerts, silenceMinutes]);
    const doSaveRule = useCallback(async (data) => {
        try {
            if (editRule?.id) {
                await liveDataSource.updateAlertRule(editRule.id, data);
            }
            else {
                await liveDataSource.createAlertRule(data);
            }
            setEditRule(undefined);
            void refreshRules();
        }
        catch (e) {
            setActionError(e instanceof Error ? e.message : 'Failed to save rule');
        }
    }, [editRule, refreshRules]);
    const doToggleRule = useCallback(async (rule) => {
        try {
            await liveDataSource.updateAlertRule(rule.id, { enabled: rule.enabled !== 1 });
            void refreshRules();
        }
        catch (e) {
            setActionError(e instanceof Error ? e.message : 'Failed');
        }
    }, [refreshRules]);
    const doDeleteRule = useCallback(async (id) => {
        if (!confirm('Delete this alert rule?'))
            return;
        try {
            await liveDataSource.deleteAlertRule(id);
            void refreshRules();
        }
        catch (e) {
            setActionError(e instanceof Error ? e.message : 'Failed');
        }
    }, [refreshRules]);
    const filtered = alerts.filter(a => {
        if (search && !a.title.toLowerCase().includes(search.toLowerCase()) &&
            !a.host_id.toLowerCase().includes(search.toLowerCase()))
            return false;
        if (categoryFilter !== 'all' && a.category && a.category !== categoryFilter)
            return false;
        return true;
    });
    if (loading)
        return _jsx(LoadingState, { label: "Loading alerts\u2026" });
    return (_jsxs("div", { children: [_jsx(PageHeader, { title: "Alerts", description: "Active alerts, rule configuration and alert history.", action: _jsx("div", { className: "flex items-center gap-2", children: _jsxs("button", { onClick: () => { void refreshAlerts(); void refreshRules(); }, className: "inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]", children: [_jsx(RefreshCw, { className: "h-3.5 w-3.5" }), "Refresh"] }) }) }), summary && (_jsx("div", { className: "mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4", children: [
                    { label: 'Active', value: summary.active, color: 'text-[var(--color-critical)]' },
                    { label: 'Acknowledged', value: summary.acknowledged, color: 'text-[var(--color-warning)]' },
                    { label: 'Critical', value: summary.critical, color: 'text-[var(--color-critical)]' },
                    { label: 'Warning', value: summary.warning, color: 'text-[var(--color-warning)]' },
                ].map(item => (_jsxs("div", { className: "panel text-center", children: [_jsx("p", { className: `font-mono text-2xl font-semibold ${item.color}`, children: item.value }), _jsx("p", { className: "mt-1 text-xs text-[var(--color-text-muted)]", children: item.label })] }, item.label))) })), error && _jsx("div", { className: "mb-4", children: _jsx(ErrorState, { message: error, onRetry: () => void refreshAlerts() }) }), actionError && (_jsxs("div", { className: "mb-4 flex items-center justify-between rounded-md border border-[var(--color-critical)]/40 bg-[var(--color-critical)]/5 px-4 py-2 text-xs text-[var(--color-critical)]", children: [actionError, _jsx("button", { onClick: () => setActionError(null), children: _jsx(X, { className: "h-3.5 w-3.5" }) })] })), _jsx("div", { className: "mb-4 flex gap-0 border-b border-[var(--color-border)]", children: ['alerts', 'rules'].map(t => (_jsx("button", { onClick: () => setTab(t), className: `px-4 py-2.5 text-xs font-medium border-b-2 -mb-px transition-colors ${tab === t ? 'border-[var(--color-accent)] text-[var(--color-accent)]'
                        : 'border-transparent text-[var(--color-text-secondary)] hover:text-[var(--color-text)]'}`, children: t === 'alerts' ? (_jsxs("span", { className: "flex items-center gap-2", children: [_jsx(Bell, { className: "h-3.5 w-3.5" }), "Alerts", summary && summary.active > 0 && tab !== 'alerts' && (_jsx("span", { className: "rounded-full bg-[var(--color-critical)] px-1.5 py-0.5 text-[10px] text-white", children: summary.active }))] })) : (_jsxs("span", { className: "flex items-center gap-2", children: [_jsx(Settings, { className: "h-3.5 w-3.5" }), "Alert rules"] })) }, t))) }), tab === 'alerts' && (_jsxs(Panel, { children: [_jsxs("div", { className: "mb-4 flex flex-wrap items-center gap-2", children: [_jsx("input", { value: search, onChange: e => setSearch(e.target.value), placeholder: "Search alerts\u2026", className: "h-8 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-xs focus:outline-none focus:ring-1 focus:ring-[var(--color-accent)]" }), _jsxs("select", { value: statusFilter, onChange: e => setStatusFilter(e.target.value), className: "h-8 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-xs", children: [_jsx("option", { value: "all", children: "All statuses" }), _jsx("option", { value: "active", children: "Active" }), _jsx("option", { value: "acknowledged", children: "Acknowledged" }), _jsx("option", { value: "resolved", children: "Resolved" })] }), _jsxs("select", { value: severityFilter, onChange: e => setSeverityFilter(e.target.value), className: "h-8 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-xs", children: [_jsx("option", { value: "all", children: "All severities" }), _jsx("option", { value: "critical", children: "Critical" }), _jsx("option", { value: "warning", children: "Warning" }), _jsx("option", { value: "info", children: "Info" })] }), _jsxs("select", { value: categoryFilter, onChange: e => setCategoryFilter(e.target.value), className: "h-8 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-xs", children: [_jsx("option", { value: "all", children: "All categories" }), CATEGORIES.map(c => _jsx("option", { value: c, children: CATEGORY_LABELS[c] ?? c }, c))] }), _jsxs("span", { className: "ml-auto text-xs text-[var(--color-text-muted)]", children: [filtered.length, " alert", filtered.length !== 1 ? 's' : ''] })] }), filtered.length === 0 ? (_jsx(EmptyState, { title: "No alerts match", description: "Alerts fire automatically when configured rule conditions are sustained. No conditions are currently breached." })) : (_jsx("div", { className: "space-y-1.5", children: filtered.map(a => (_jsxs("div", { onClick: () => setSelectedAlert(a), className: `flex cursor-pointer items-start gap-3 rounded-lg border p-3 transition-colors hover:bg-[var(--color-hover)] ${severityBg(a.severity)}`, children: [_jsx(AlertCircle, { className: `mt-0.5 h-4 w-4 shrink-0 ${severityColor(a.severity)}` }), _jsxs("div", { className: "min-w-0 flex-1", children: [_jsxs("div", { className: "flex flex-wrap items-center gap-2", children: [_jsx("span", { className: "text-xs font-semibold leading-snug", children: a.title }), _jsx(StatusBadge, { status: a.status }), _jsx("span", { className: `text-[10px] font-semibold uppercase tracking-wide ${severityColor(a.severity)}`, children: a.severity })] }), _jsxs("p", { className: "mt-0.5 text-[11px] text-[var(--color-text-muted)]", children: [a.hostname || a.host_id, " \u00B7 ", formatTimestamp(a.created_at), a.value != null && ` · value: ${a.value}`, a.threshold != null && ` / threshold: ${a.threshold}`] })] }), _jsx(ChevronRight, { className: "h-3.5 w-3.5 shrink-0 text-[var(--color-text-muted)]" })] }, a.id))) }))] })), tab === 'rules' && (_jsxs(Panel, { title: "Alert rules", subtitle: "Define conditions that generate alerts. Rules are evaluated every 15 seconds.", className: "", children: [_jsx("div", { className: "mb-4 flex justify-end", children: _jsxs("button", { onClick: () => setEditRule(null), className: "inline-flex items-center gap-2 rounded-md border border-[var(--color-accent)] px-3 py-2 text-xs text-[var(--color-accent)] hover:bg-[var(--color-accent-bg)]", children: [_jsx(Plus, { className: "h-3.5 w-3.5" }), "New rule"] }) }), rules.length === 0 ? (_jsx(EmptyState, { title: "No alert rules", description: "Create a rule to start monitoring conditions." })) : (_jsx("div", { className: "overflow-x-auto", children: _jsxs("table", { className: "w-full min-w-[700px] text-left text-xs", children: [_jsx("thead", { className: "border-b border-[var(--color-border)] text-[var(--color-text-muted)]", children: _jsx("tr", { children: ['NAME', 'CATEGORY', 'CONDITION', 'SEVERITY', 'ENABLED', ''].map(h => (_jsx("th", { className: "px-3 py-3 font-medium", children: h }, h))) }) }), _jsx("tbody", { children: rules.map(r => (_jsxs("tr", { className: "border-b border-[var(--color-border)]/70", children: [_jsxs("td", { className: "px-3 py-3", children: [_jsx("p", { className: "font-medium", children: r.name }), r.description && _jsx("p", { className: "mt-0.5 text-[10px] text-[var(--color-text-muted)]", children: r.description })] }), _jsx("td", { className: "px-3 py-3", children: CATEGORY_LABELS[r.category] ?? r.category }), _jsx("td", { className: "px-3 py-3 font-mono text-[10px]", children: r.metric_id ? `${r.metric_id} ${OPERATORS[r.operator] ?? r.operator} ${r.threshold}` : r.operator === 'event_based' ? 'event-based' : r.operator }), _jsx("td", { className: `px-3 py-3 font-semibold uppercase text-[10px] tracking-wide ${severityColor(r.severity)}`, children: r.severity }), _jsx("td", { className: "px-3 py-3", children: _jsx("button", { onClick: () => doToggleRule(r), className: `rounded-full px-2 py-0.5 text-[10px] font-semibold ${r.enabled ? 'bg-[var(--color-success-bg)] text-[var(--color-success)]' : 'bg-[var(--color-surface)] text-[var(--color-text-muted)]'}`, children: r.enabled ? 'ON' : 'OFF' }) }), _jsx("td", { className: "px-3 py-3", children: _jsxs("div", { className: "flex items-center gap-2", children: [_jsx("button", { onClick: () => setEditRule(r), className: "rounded p-1 hover:bg-[var(--color-hover)]", children: _jsx(Edit2, { className: "h-3 w-3" }) }), _jsx("button", { onClick: () => doDeleteRule(r.id), className: "rounded p-1 hover:bg-[var(--color-critical)]/10 text-[var(--color-critical)]", children: _jsx(Trash2, { className: "h-3 w-3" }) })] }) })] }, r.id))) })] }) }))] })), selectedAlert && (_jsx(AlertDetail, { alert: selectedAlert, onClose: () => setSelectedAlert(null), onAck: doAck, onResolve: doResolve, onSilence: doSilence, silenceMinutes: silenceMinutes })), editRule !== undefined && (_jsx(RuleEditor, { initial: editRule, onSave: doSaveRule, onClose: () => setEditRule(undefined) }))] }));
}
