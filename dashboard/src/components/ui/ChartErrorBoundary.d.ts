import { Component, type ErrorInfo, type ReactNode } from 'react';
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
export declare class ChartErrorBoundary extends Component<Props, State> {
    constructor(props: Props);
    static getDerivedStateFromError(error: Error): State;
    componentDidCatch(error: Error, info: ErrorInfo): void;
    private handleRetry;
    render(): ReactNode;
}
export {};
