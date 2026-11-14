import { Component, type ErrorInfo, type ReactNode } from 'react';
import { AlertCircle, RefreshCw } from 'lucide-react';

interface Props {
  /** Human-readable name shown in the error card (e.g. "CPU Heatmap"). */
  chartName?: string;
  children: ReactNode;
}

interface State {
  hasError: boolean;
  error: Error | null;
}

/**
 * Error boundary that wraps an individual chart.
 *
 * - Catches synchronous render errors thrown inside any descendant.
 * - Logs the error with a diagnostic message (never silently swallows it).
 * - Shows a card-level error state with a Retry button.
 * - Does NOT crash the parent page or application shell.
 */
export class ChartErrorBoundary extends Component<Props, State> {
  constructor(props: Props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    const { chartName = 'Chart' } = this.props;
    // Structured diagnostic log — visible in the browser devtools console.
    console.error(
      `[ChartErrorBoundary] ${chartName} threw an error.\n` +
        `  message: ${error.message}\n` +
        `  component stack: ${info.componentStack ?? '(unavailable)'}`,
      error,
    );
  }

  private handleRetry = (): void => {
    this.setState({ hasError: false, error: null });
  };

  render(): ReactNode {
    if (!this.state.hasError) {
      return this.props.children;
    }

    const { chartName = 'Chart' } = this.props;
    const message = this.state.error?.message ?? 'An unexpected error occurred.';

    return (
      <div
        role="alert"
        className="flex min-h-[120px] flex-col items-center justify-center gap-3 rounded-md border border-[var(--color-critical)]/40 bg-[var(--color-critical)]/5 p-4 text-center"
      >
        <div className="flex items-center gap-2 text-[var(--color-critical)]">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span className="text-sm font-medium">{chartName} failed to render</span>
        </div>
        <p className="max-w-sm text-xs text-[var(--color-text-muted)]">{message}</p>
        <button
          onClick={this.handleRetry}
          className="inline-flex items-center gap-1.5 rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]"
        >
          <RefreshCw className="h-3 w-3" />
          Retry
        </button>
      </div>
    );
  }
}
