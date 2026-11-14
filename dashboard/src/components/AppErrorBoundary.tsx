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

import { Component, type ErrorInfo, type ReactNode } from 'react';

interface Props {
  children: ReactNode;
}

interface State {
  hasError: boolean;
  error: Error | null;
  errorInfo: ErrorInfo | null;
  /** Incremented on retry to force a full remount of the child tree. */
  generation: number;
}

export class AppErrorBoundary extends Component<Props, State> {
  constructor(props: Props) {
    super(props);
    this.state = { hasError: false, error: null, errorInfo: null, generation: 0 };
  }

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    this.setState({ errorInfo: info });
    // Never silently swallow — always visible in the browser console.
    console.error('[AppErrorBoundary] Application error:', error);
    console.error('[AppErrorBoundary] Component stack:', info.componentStack);
  }

  private handleRetry = () => {
    this.setState(s => ({
      hasError: false,
      error: null,
      errorInfo: null,
      generation: s.generation + 1,
    }));
  };

  private handleReload = () => {
    window.location.reload();
  };

  render() {
    if (!this.state.hasError) {
      // Wrap children in a keyed fragment so that incrementing `generation`
      // on retry forces a complete remount and resets all child state.
      return (
        <div key={this.state.generation} style={{ display: 'contents' }}>
          {this.props.children}
        </div>
      );
    }

    const { error, errorInfo } = this.state;
    const message = error?.message ?? 'An unexpected error occurred.';
    const stack = errorInfo?.componentStack ?? '';

    return (
      <div
        data-testid="app-error-boundary-fallback"
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          minHeight: '100vh',
          fontFamily: '-apple-system, "Segoe UI", system-ui, sans-serif',
          background: '#0d1117',
          color: '#e6edf3',
          padding: '24px',
        }}
      >
        <div style={{ maxWidth: 560, width: '100%' }}>
          <div style={{ marginBottom: 8, fontSize: 11, fontWeight: 600, letterSpacing: '0.08em', textTransform: 'uppercase', color: '#f85149' }}>
            Application error
          </div>
          <h1 style={{ fontSize: 20, fontWeight: 700, marginBottom: 12 }}>
            NetPulse failed to render
          </h1>
          <p style={{ fontSize: 13, color: '#8b949e', marginBottom: 20, lineHeight: 1.6 }}>
            An unexpected error stopped the application from rendering. Use the
            buttons below to recover without losing your session.
          </p>

          <div
            style={{
              background: '#161b22',
              border: '1px solid #30363d',
              borderRadius: 6,
              padding: '12px 14px',
              marginBottom: 20,
              fontFamily: 'Consolas, "Courier New", monospace',
              fontSize: 12,
              overflowX: 'auto',
            }}
          >
            <div style={{ color: '#f85149', fontWeight: 600, marginBottom: 4 }}>
              {error?.name ?? 'Error'}: {message}
            </div>
            {stack && (
              <pre style={{ color: '#8b949e', margin: 0, whiteSpace: 'pre-wrap', fontSize: 11 }}>
                {stack.trim()}
              </pre>
            )}
          </div>

          <div style={{ display: 'flex', gap: 10 }}>
            <button
              data-testid="app-error-retry"
              onClick={this.handleRetry}
              style={{
                padding: '8px 16px',
                background: '#1f6feb',
                color: '#fff',
                border: 'none',
                borderRadius: 6,
                fontSize: 13,
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              Retry
            </button>
            <button
              data-testid="app-error-reload"
              onClick={this.handleReload}
              style={{
                padding: '8px 16px',
                background: 'transparent',
                color: '#e6edf3',
                border: '1px solid #30363d',
                borderRadius: 6,
                fontSize: 13,
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              Reload page
            </button>
          </div>
        </div>
      </div>
    );
  }
}
