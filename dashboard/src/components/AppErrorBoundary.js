import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
/**
 * Application-level React ErrorBoundary.
 *
 * Sits above <Shell> in the component tree. If Shell or any other top-level
 * component throws during render, this boundary catches the error and shows a
 * recoverable fallback instead of a completely white browser page.
 *
 * Keep this separate from ChartErrorBoundary — chart failures are isolated
 * inside DeviceDetail; this boundary is a last-resort safety net for the whole
 * app shell.
 */
import { Component } from 'react';
export class AppErrorBoundary extends Component {
    constructor(props) {
        super(props);
        this.state = { hasError: false, error: null, errorInfo: null, generation: 0 };
    }
    static getDerivedStateFromError(error) {
        return { hasError: true, error };
    }
    componentDidCatch(error, info) {
        this.setState({ errorInfo: info });
        // Never silently swallow — always visible in the browser console.
        console.error('[AppErrorBoundary] Application error:', error);
        console.error('[AppErrorBoundary] Component stack:', info.componentStack);
    }
    handleRetry = () => {
        this.setState(s => ({
            hasError: false,
            error: null,
            errorInfo: null,
            generation: s.generation + 1,
        }));
    };
    handleReload = () => {
        window.location.reload();
    };
    render() {
        if (!this.state.hasError) {
            // Wrap children in a keyed fragment so that incrementing `generation`
            // on retry forces a complete remount and resets all child state.
            return (_jsx("div", { style: { display: 'contents' }, children: this.props.children }, this.state.generation));
        }
        const { error, errorInfo } = this.state;
        const message = error?.message ?? 'An unexpected error occurred.';
        const stack = errorInfo?.componentStack ?? '';
        return (_jsx("div", { "data-testid": "app-error-boundary-fallback", style: {
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                minHeight: '100vh',
                fontFamily: '-apple-system, "Segoe UI", system-ui, sans-serif',
                background: '#0d1117',
                color: '#e6edf3',
                padding: '24px',
            }, children: _jsxs("div", { style: { maxWidth: 560, width: '100%' }, children: [_jsx("div", { style: { marginBottom: 8, fontSize: 11, fontWeight: 600, letterSpacing: '0.08em', textTransform: 'uppercase', color: '#f85149' }, children: "Application error" }), _jsx("h1", { style: { fontSize: 20, fontWeight: 700, marginBottom: 12 }, children: "NetPulse failed to render" }), _jsx("p", { style: { fontSize: 13, color: '#8b949e', marginBottom: 20, lineHeight: 1.6 }, children: "An unexpected error stopped the application from rendering. Use the buttons below to recover without losing your session." }), _jsxs("div", { style: {
                            background: '#161b22',
                            border: '1px solid #30363d',
                            borderRadius: 6,
                            padding: '12px 14px',
                            marginBottom: 20,
                            fontFamily: 'Consolas, "Courier New", monospace',
                            fontSize: 12,
                            overflowX: 'auto',
                        }, children: [_jsxs("div", { style: { color: '#f85149', fontWeight: 600, marginBottom: 4 }, children: [error?.name ?? 'Error', ": ", message] }), stack && (_jsx("pre", { style: { color: '#8b949e', margin: 0, whiteSpace: 'pre-wrap', fontSize: 11 }, children: stack.trim() }))] }), _jsxs("div", { style: { display: 'flex', gap: 10 }, children: [_jsx("button", { "data-testid": "app-error-retry", onClick: this.handleRetry, style: {
                                    padding: '8px 16px',
                                    background: '#1f6feb',
                                    color: '#fff',
                                    border: 'none',
                                    borderRadius: 6,
                                    fontSize: 13,
                                    fontWeight: 600,
                                    cursor: 'pointer',
                                }, children: "Retry" }), _jsx("button", { "data-testid": "app-error-reload", onClick: this.handleReload, style: {
                                    padding: '8px 16px',
                                    background: 'transparent',
                                    color: '#e6edf3',
                                    border: '1px solid #30363d',
                                    borderRadius: 6,
                                    fontSize: 13,
                                    fontWeight: 600,
                                    cursor: 'pointer',
                                }, children: "Reload page" })] })] }) }));
    }
}
