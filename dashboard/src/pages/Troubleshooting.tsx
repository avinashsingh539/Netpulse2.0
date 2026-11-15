import { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, BookOpen, CheckCircle, ChevronDown, ChevronRight, Clock, Download, Play, XCircle } from 'lucide-react';
import { liveDataSource } from '../data/api/client';
import type { DiagnosticCategory, DiagnosticResult, DiagnosticRun, Host, Runbook } from '../data/types';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, formatTimestamp } from '../components/ui/PagePrimitives';
import { RunbookDialog } from '../components/RunbookDialog';

// ── Status helpers ─────────────────────────────────────────────────────────────

type CheckStatus = DiagnosticResult['status'];

function statusColor(status: CheckStatus): string {
  switch (status) {
    case 'pass': return 'text-[var(--color-success)]';
    case 'warning': return 'text-[var(--color-warning)]';
    case 'failure': return 'text-[var(--color-critical)]';
    case 'pending': case 'running': return 'text-[var(--color-info)]';
    case 'unavailable': return 'text-[var(--color-text-muted)]';
    default: return 'text-[var(--color-text-muted)]';
  }
}

function statusBg(status: CheckStatus): string {
  switch (status) {
    case 'pass': return 'bg-[var(--color-success-bg)] border-[var(--color-success)]/30';
    case 'warning': return 'bg-[var(--color-warning-bg)] border-[var(--color-warning)]/30';
    case 'failure': return 'bg-[var(--color-critical-bg)] border-[var(--color-critical)]/30';
    case 'pending': case 'running': return 'bg-[var(--color-info-bg)] border-[var(--color-info)]/30';
    default: return 'bg-[var(--color-surface)] border-[var(--color-border)]';
  }
}

function StatusIcon({ status }: { status: CheckStatus }) {
  switch (status) {
    case 'pass': return <CheckCircle className="h-4 w-4 text-[var(--color-success)]" />;
    case 'warning': return <AlertTriangle className="h-4 w-4 text-[var(--color-warning)]" />;
    case 'failure': return <XCircle className="h-4 w-4 text-[var(--color-critical)]" />;
    case 'running': return <div className="h-4 w-4 rounded-full border-2 border-[var(--color-info)] border-t-transparent animate-spin" />;
    case 'pending': return <Clock className="h-4 w-4 text-[var(--color-text-muted)]" />;
    default: return <span className="h-4 w-4 text-[10px] text-[var(--color-text-muted)]">—</span>;
  }
}

// ── Check result card ─────────────────────────────────────────────────────────

function CheckCard({ result, expanded, onToggle }: {
  result: DiagnosticResult;
  expanded: boolean;
  onToggle: () => void;
}) {
  return (
    <div className={`rounded-md border ${statusBg(result.status)} overflow-hidden`}>
      <button
        onClick={onToggle}
        className="flex w-full items-center gap-3 px-4 py-3 text-left"
      >
        <StatusIcon status={result.status} />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold">{result.check_name}</span>
            <span className={`text-[10px] font-mono uppercase ${statusColor(result.status)}`}>{result.status}</span>
            {result.duration_ms != null && (
              <span className="ml-auto text-[10px] text-[var(--color-text-muted)]">{result.duration_ms} ms</span>
            )}
          </div>
          {result.explanation && (
            <p className="mt-0.5 text-xs text-[var(--color-text-secondary)] line-clamp-1">{result.explanation}</p>
          )}
        </div>
        {expanded ? <ChevronDown className="h-3.5 w-3.5 shrink-0 text-[var(--color-text-muted)]" /> : <ChevronRight className="h-3.5 w-3.5 shrink-0 text-[var(--color-text-muted)]" />}
      </button>

      {expanded && (
        <div className="border-t border-[var(--color-border)]/40 px-4 py-3 space-y-3">
          {result.explanation && (
            <div>
              <p className="mb-1 text-[10px] font-semibold uppercase text-[var(--color-text-muted)]">Explanation</p>
              <p className="text-xs">{result.explanation}</p>
            </div>
          )}

          {result.recommendation && (
            <div className="rounded-md border border-[var(--color-warning)]/30 bg-[var(--color-warning-bg)] p-3">
              <p className="mb-1 text-[10px] font-semibold uppercase text-[var(--color-warning)]">Recommendation</p>
              <p className="text-xs">{result.recommendation}</p>
            </div>
          )}

          {result.evidence && (
            <div>
              <p className="mb-1 text-[10px] font-semibold uppercase text-[var(--color-text-muted)]">Evidence</p>
              <pre className="overflow-x-auto rounded-md bg-[var(--color-bg)] p-3 text-[10px] font-mono text-[var(--color-text-secondary)] border border-[var(--color-border)]">
                {JSON.stringify(result.evidence, null, 2)}
              </pre>
            </div>
          )}

          {result.error_detail && (
            <div>
              <p className="mb-1 text-[10px] font-semibold uppercase text-[var(--color-critical)]">Error</p>
              <p className="text-xs text-[var(--color-critical)]">{result.error_detail}</p>
            </div>
          )}

          <div className="flex gap-4 text-[10px] text-[var(--color-text-muted)]">
            {result.result_value != null && (
              <span className="font-mono">{result.result_value} {result.result_unit ?? ''}</span>
            )}
            {result.completed_at && <span>Completed: {formatTimestamp(result.completed_at)}</span>}
          </div>
        </div>
      )}
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

const CATEGORIES: { value: DiagnosticCategory; label: string }[] = [
  { value: 'full', label: 'Full diagnostic' },
  { value: 'network', label: 'Network only' },
  { value: 'resource', label: 'Resources only' },
  { value: 'windows', label: 'Windows events' },
];

export default function Troubleshooting() {
  const [hosts, setHosts] = useState<Host[]>([]);
  const [selectedHost, setSelectedHost] = useState('');
  const [category, setCategory] = useState<DiagnosticCategory>('full');
  const [runs, setRuns] = useState<DiagnosticRun[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string>('');
  const [runDetail, setRunDetail] = useState<DiagnosticRun | null>(null);
  const [runbooks, setRunbooks] = useState<Runbook[]>([]);
  const [selectedRunbook, setSelectedRunbook] = useState<Runbook | null>(null);
  const [expandedChecks, setExpandedChecks] = useState<Set<number>>(new Set());
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pollRef = useRef<number | null>(null);

  const loadHosts = useCallback(async () => {
    const list = await liveDataSource.listHosts();
    setHosts(list);
    if (!selectedHost && list[0]) setSelectedHost(list[0].host_id);
  }, [selectedHost]);

  const loadRuns = useCallback(async (hostId?: string) => {
    const list = await liveDataSource.listDiagnosticRuns(hostId || selectedHost, 20);
    setRuns(list);
  }, [selectedHost]);

  const loadRunbooks = useCallback(async () => {
    try {
      const list = await liveDataSource.listRunbooks();
      setRunbooks(list);
    } catch { /* non-fatal */ }
  }, []);

  useEffect(() => {
    void Promise.all([loadHosts(), loadRunbooks()]).finally(() => setLoading(false));
  }, [loadHosts, loadRunbooks]);

  useEffect(() => {
    if (selectedHost) void loadRuns(selectedHost);
  }, [selectedHost, loadRuns]);

  // Poll the selected run until it completes
  useEffect(() => {
    if (!selectedRunId) return;
    const poll = async () => {
      try {
        const detail = await liveDataSource.getDiagnosticRun(selectedRunId);
        setRunDetail(detail);
        if (detail.status === 'completed' || detail.status === 'failed') {
          if (pollRef.current) window.clearInterval(pollRef.current);
          setRunning(false);
        }
      } catch { /* ignore */ }
    };
    void poll();
    pollRef.current = window.setInterval(poll, 2000);
    return () => { if (pollRef.current) window.clearInterval(pollRef.current); };
  }, [selectedRunId]);

  const handleRun = useCallback(async () => {
    if (!selectedHost) return;
    setRunning(true);
    setError(null);
    setRunDetail(null);
    setExpandedChecks(new Set());
    try {
      const run = await liveDataSource.createDiagnosticRun(selectedHost, category);
      setSelectedRunId(run.id);
      await loadRuns(selectedHost);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Failed to start diagnostic run');
      setRunning(false);
    }
  }, [selectedHost, category, loadRuns]);

  const handleExport = useCallback(() => {
    if (!runDetail) return;
    const data = JSON.stringify(runDetail, null, 2);
    const blob = new Blob([data], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `diagnostic-${runDetail.id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }, [runDetail]);

  const toggleCheck = (id: number) => {
    setExpandedChecks(prev => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  };

  const results = runDetail?.results ?? [];
  const failCount = results.filter(r => r.status === 'failure').length;
  const warnCount = results.filter(r => r.status === 'warning').length;
  const passCount = results.filter(r => r.status === 'pass').length;

  if (loading) return <LoadingState label="Loading diagnostics…" />;

  return (
    <div>
      <PageHeader
        title="Diagnostics"
        description="Run evidence-based checks against monitored hosts. All results are derived from real telemetry — never fabricated."
      />
      {error && <div className="mb-4"><ErrorState message={error} onRetry={handleRun} /></div>}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[380px_minmax(0,1fr)]">
        {/* Left: Controls + History */}
        <div className="space-y-4">
          {/* Run controls */}
          <Panel title="Run diagnostics">
            <div className="space-y-3">
              <div>
                <label className="mb-1.5 block text-xs text-[var(--color-text-muted)]">Host</label>
                <select
                  value={selectedHost}
                  onChange={e => { setSelectedHost(e.target.value); setRunDetail(null); setSelectedRunId(''); }}
                  className="w-full rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 py-2 text-xs"
                >
                  {hosts.map(h => (
                    <option key={h.host_id} value={h.host_id}>{h.hostname} ({h.host_id})</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1.5 block text-xs text-[var(--color-text-muted)]">Category</label>
                <div className="grid grid-cols-2 gap-2">
                  {CATEGORIES.map(cat => (
                    <button
                      key={cat.value}
                      onClick={() => setCategory(cat.value)}
                      className={`rounded-md border px-3 py-2 text-xs transition-colors ${
                        category === cat.value
                          ? 'border-[var(--color-accent)] bg-[var(--color-accent-bg)] text-[var(--color-accent)] font-medium'
                          : 'border-[var(--color-border)] text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]'
                      }`}
                    >
                      {cat.label}
                    </button>
                  ))}
                </div>
              </div>
              <button
                onClick={handleRun}
                disabled={running || !selectedHost}
                className="flex w-full items-center justify-center gap-2 rounded-md bg-[var(--color-accent)] px-4 py-2.5 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                {running ? 'Running…' : 'Run diagnostics'}
              </button>
            </div>
          </Panel>

          {/* Previous runs */}
          {runs.length > 0 && (
            <Panel title="Recent runs" subtitle={`${runs.length} run(s) for selected host`}>
              <div className="space-y-1">
                {runs.map(run => (
                  <button
                    key={run.id}
                    onClick={() => setSelectedRunId(run.id)}
                    className={`w-full rounded-md border px-3 py-2 text-left text-xs transition-colors ${
                      selectedRunId === run.id
                        ? 'border-[var(--color-accent)] bg-[var(--color-accent-bg)]'
                        : 'border-[var(--color-border)] hover:bg-[var(--color-hover)]'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-medium capitalize">{run.category}</span>
                      <span className={`text-[10px] font-mono ${
                        run.status === 'completed' ? 'text-[var(--color-success)]' :
                        run.status === 'failed' ? 'text-[var(--color-critical)]' :
                        'text-[var(--color-info)]'
                      }`}>{run.status}</span>
                    </div>
                    <div className="mt-0.5 text-[10px] text-[var(--color-text-muted)]">{formatTimestamp(run.started_at)}</div>
                  </button>
                ))}
              </div>
            </Panel>
          )}

          {/* Runbooks */}
          {runbooks.length > 0 && (
            <Panel title="Runbooks" subtitle="Troubleshooting playbooks">
              <div className="space-y-1">
                {runbooks.map(rb => (
                  <button
                    key={rb.id}
                    onClick={() => setSelectedRunbook(rb)}
                    className="flex w-full items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-left text-xs hover:bg-[var(--color-hover)]"
                  >
                    <BookOpen className="h-3.5 w-3.5 shrink-0 text-[var(--color-accent)]" />
                    <span>{rb.title}</span>
                  </button>
                ))}
              </div>
            </Panel>
          )}
        </div>

        {/* Right: Results */}
        <div>
          {runDetail ? (
            <Panel
              title={`Diagnostic run — ${runDetail.category}`}
              subtitle={`${runDetail.hostname ?? runDetail.host_id} · ${formatTimestamp(runDetail.started_at)}`}
            >
              <div className="mb-4 flex items-center justify-between">
                <div className="flex gap-4 text-xs">
                  <span className="text-[var(--color-success)]">✓ {passCount} passed</span>
                  <span className="text-[var(--color-warning)]">⚠ {warnCount} warnings</span>
                  <span className="text-[var(--color-critical)]">✕ {failCount} failures</span>
                  <span className="text-[var(--color-text-muted)]">{results.filter(r => r.status === 'unavailable').length} unavailable</span>
                </div>
                <div className="flex gap-2">
                  {running && (
                    <div className="flex items-center gap-1 text-xs text-[var(--color-info)]">
                      <div className="h-3 w-3 rounded-full border-2 border-[var(--color-info)] border-t-transparent animate-spin" />
                      Running…
                    </div>
                  )}
                  {(runDetail.status === 'completed' || runDetail.status === 'failed') && (
                    <button
                      onClick={handleExport}
                      className="inline-flex items-center gap-1.5 rounded-md border border-[var(--color-border)] px-2 py-1 text-[10px] text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]"
                    >
                      <Download className="h-3 w-3" />Export report
                    </button>
                  )}
                </div>
              </div>

              {results.length === 0 ? (
                <div className="flex items-center justify-center py-8">
                  <div className="h-6 w-6 rounded-full border-2 border-[var(--color-info)] border-t-transparent animate-spin" />
                  <span className="ml-3 text-xs text-[var(--color-text-secondary)]">Checks pending…</span>
                </div>
              ) : (
                <div className="space-y-2">
                  {results.map(result => (
                    <CheckCard
                      key={result.id}
                      result={result}
                      expanded={expandedChecks.has(result.id)}
                      onToggle={() => toggleCheck(result.id)}
                    />
                  ))}
                </div>
              )}
            </Panel>
          ) : (
            <Panel title="Diagnostic results" subtitle="Select or run a diagnostic to see results.">
              <EmptyState
                title="No diagnostic selected"
                description="Select a host and category, then click Run diagnostics. Results appear as each check completes."
              />
            </Panel>
          )}
        </div>
      </div>

      {selectedRunbook && (
        <RunbookDialog runbook={selectedRunbook} onClose={() => setSelectedRunbook(null)} />
      )}
    </div>
  );
}
