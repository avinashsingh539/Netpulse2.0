import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { Component } from 'react';
import { AlertCircle, RefreshCw } from 'lucide-react';
/**
 * Error boundary that wraps an individual chart.
 *
 * - Catches synchronous render errors thrown inside any descendant.
 * - Logs the error with a diagnostic message (never silently swallows it).
 * - Shows a card-level error state with a Retry button.
 * - Does NOT crash the parent page or application shell.
 */
export class ChartErrorBoundary extends Component {
    constructor(props) {
        super(props);
        this.state = { hasError: false, error: null };
    }
    static getDerivedStateFromError(error) {
        return { hasError: true, error };
    }
    componentDidCatch(error, info) {
        const { chartName = 'Chart' } = this.props;
        // Structured diagnostic log — visible in the browser devtools console.
        console.error(`[ChartErrorBoundary] ${chartName} threw an error.\n` +
            `  message: ${error.message}\n` +
            `  component stack: ${info.componentStack ?? '(unavailable)'}`, error);
    }
    handleRetry = () => {
        this.setState({ hasError: false, error: null });
    };
    render() {
        if (!this.state.hasError) {
            return this.props.children;
        }
        const { chartName = 'Chart' } = this.props;
        const message = this.state.error?.message ?? 'An unexpected error occurred.';
        return (_jsxs("div", { role: "alert", className: "flex min-h-[120px] flex-col items-center justify-center gap-3 rounded-md border border-[var(--color-critical)]/40 bg-[var(--color-critical)]/5 p-4 text-center", children: [_jsxs("div", { className: "flex items-center gap-2 text-[var(--color-critical)]", children: [_jsx(AlertCircle, { className: "h-4 w-4 shrink-0" }), _jsxs("span", { className: "text-sm font-medium", children: [chartName, " failed to render"] })] }), _jsx("p", { className: "max-w-sm text-xs text-[var(--color-text-muted)]", children: message }), _jsxs("button", { onClick: this.handleRetry, className: "inline-flex items-center gap-1.5 rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]", children: [_jsx(RefreshCw, { className: "h-3 w-3" }), "Retry"] })] }));
    }
}
