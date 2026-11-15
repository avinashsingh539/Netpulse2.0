import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { AlertCircle, LoaderCircle, RefreshCw } from 'lucide-react';
import { formatTimestamp } from '../../data/format';
export { formatTimestamp };
export function PageHeader({ title, description, action }) {
    return (_jsxs("div", { className: "mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between", children: [_jsxs("div", { children: [_jsx("h1", { className: "text-2xl font-semibold tracking-tight text-[var(--color-text)]", children: title }), description && _jsx("p", { className: "mt-1 text-sm text-[var(--color-text-secondary)]", children: description })] }), action] }));
}
export function Panel({ title, subtitle, children, className = '' }) {
    return (_jsxs("section", { className: `panel min-w-0 ${className}`, children: [(title || subtitle) && _jsx("div", { className: "mb-4 flex items-start justify-between gap-3", children: _jsxs("div", { children: [title && _jsx("h2", { className: "text-sm font-semibold text-[var(--color-text)]", children: title }), subtitle && _jsx("p", { className: "mt-1 text-xs text-[var(--color-text-muted)]", children: subtitle })] }) }), children] }));
}
export function LoadingState({ label = 'Loading data…' }) {
    return _jsxs("div", { className: "flex min-h-48 items-center justify-center gap-2 text-sm text-[var(--color-text-secondary)]", children: [_jsx(LoaderCircle, { className: "h-4 w-4 animate-spin" }), label] });
}
export function ErrorState({ message, onRetry }) {
    return _jsxs("div", { className: "panel flex items-center justify-between gap-4 border-[var(--color-critical)]/40 text-sm text-[var(--color-critical)]", children: [_jsxs("span", { className: "flex items-center gap-2", children: [_jsx(AlertCircle, { className: "h-4 w-4 shrink-0" }), message] }), onRetry && _jsxs("button", { onClick: onRetry, className: "inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-1.5 text-[var(--color-text)] hover:bg-[var(--color-hover)]", children: [_jsx(RefreshCw, { className: "h-3.5 w-3.5" }), "Retry"] })] });
}
export function EmptyState({ title, description }) {
    return _jsxs("div", { className: "panel-empty min-h-36 text-center", children: [_jsx("span", { className: "text-sm font-medium text-[var(--color-text-secondary)]", children: title }), description && _jsx("span", { className: "max-w-lg text-xs text-[var(--color-text-muted)]", children: description })] });
}
export function StatusBadge({ status }) {
    const normalized = status.toLowerCase();
    const tone = ['online', 'active', 'resolved', 'pass', 'healthy', 'reachable'].includes(normalized)
        ? 'success'
        : ['stale', 'acknowledged', 'warning', 'warn'].includes(normalized)
            ? 'warning'
            : ['offline', 'critical', 'failed', 'fail', 'unreachable', 'error'].includes(normalized)
                ? 'critical'
                : 'info';
    return _jsx("span", { className: "status-pill", style: { backgroundColor: `var(--color-${tone}-bg)`, color: `var(--color-${tone})` }, children: status });
}
