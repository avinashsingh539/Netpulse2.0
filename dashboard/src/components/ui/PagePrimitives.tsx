import type { ReactNode } from 'react';
import { AlertCircle, LoaderCircle, RefreshCw } from 'lucide-react';

export function PageHeader({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-[var(--color-text)]">{title}</h1>
        {description && <p className="mt-1 text-sm text-[var(--color-text-secondary)]">{description}</p>}
      </div>
      {action}
    </div>
  );
}

export function Panel({ title, subtitle, children, className = '' }: { title?: string; subtitle?: string; children: ReactNode; className?: string }) {
  return (
    <section className={`panel min-w-0 ${className}`}>
      {(title || subtitle) && <div className="mb-4 flex items-start justify-between gap-3">
        <div>{title && <h2 className="text-sm font-semibold text-[var(--color-text)]">{title}</h2>}{subtitle && <p className="mt-1 text-xs text-[var(--color-text-muted)]">{subtitle}</p>}</div>
      </div>}
      {children}
    </section>
  );
}

export function LoadingState({ label = 'Loading data…' }: { label?: string }) {
  return <div className="flex min-h-48 items-center justify-center gap-2 text-sm text-[var(--color-text-secondary)]"><LoaderCircle className="h-4 w-4 animate-spin" />{label}</div>;
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return <div className="panel flex items-center justify-between gap-4 border-[var(--color-critical)]/40 text-sm text-[var(--color-critical)]"><span className="flex items-center gap-2"><AlertCircle className="h-4 w-4 shrink-0" />{message}</span>{onRetry && <button onClick={onRetry} className="inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-1.5 text-[var(--color-text)] hover:bg-[var(--color-hover)]"><RefreshCw className="h-3.5 w-3.5" />Retry</button>}</div>;
}

export function EmptyState({ title, description }: { title: string; description?: string }) {
  return <div className="panel-empty min-h-36 text-center"><span className="text-sm font-medium text-[var(--color-text-secondary)]">{title}</span>{description && <span className="max-w-lg text-xs text-[var(--color-text-muted)]">{description}</span>}</div>;
}

export function StatusBadge({ status }: { status: string }) {
  const normalized = status.toLowerCase();
  const tone = ['online', 'active', 'resolved', 'pass', 'healthy', 'reachable'].includes(normalized)
    ? 'success'
    : ['stale', 'acknowledged', 'warning', 'warn'].includes(normalized)
      ? 'warning'
      : ['offline', 'critical', 'failed', 'fail', 'unreachable', 'error'].includes(normalized)
        ? 'critical'
        : 'info';
  return <span className="status-pill" style={{ backgroundColor: `var(--color-${tone}-bg)`, color: `var(--color-${tone})` }}>{status}</span>;
}

export function formatTimestamp(value: number | null | undefined) {
  return value ? new Date(value).toLocaleString() : '—';
}
