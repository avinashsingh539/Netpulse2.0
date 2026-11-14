import { useCallback, useEffect, useRef, useState } from 'react';
import { RefreshCw, Search, X } from 'lucide-react';
import { liveDataSource } from '../data/api/client';
import type { EventRecord, Host } from '../data/types';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, formatTimestamp } from '../components/ui/PagePrimitives';

// ── helpers ───────────────────────────────────────────────────────────────────

const EVENT_TYPE_LABELS: Record<string, string> = {
  'host.enrolled': 'Enrolled',
  'host.first_seen': 'First seen',
  'host.online': 'Online',
  'host.stale': 'Stale',
  'host.offline': 'Offline',
  'host.recovered': 'Recovered',
  'agent.heartbeat': 'Heartbeat',
  'metrics.batch': 'Metrics',
  'alert.fired': 'Alert fired',
  'alert.resolved': 'Alert resolved',
  'alert.acknowledged': 'Acknowledged',
  'alert.silenced': 'Silenced',
};

const SEVERITY_DOT: Record<string, string> = {
  critical: 'bg-[var(--color-critical)]',
  warning: 'bg-[var(--color-warning)]',
  info: 'bg-[var(--color-success)]',
};

const EVENT_TYPE_GROUPS = [
  { label: 'All types', value: '' },
  { label: 'Host lifecycle', value: 'host.' },
  { label: 'Alerts', value: 'alert.' },
  { label: 'Heartbeat', value: 'agent.heartbeat' },
  { label: 'Metrics', value: 'metrics.batch' },
];

function dot(severity: string) {
  return `h-2 w-2 shrink-0 mt-1.5 rounded-full ${SEVERITY_DOT[severity] ?? 'bg-[var(--color-text-muted)]'}`;
}

// ── Event detail overlay ──────────────────────────────────────────────────────

function EventDetail({ event, onClose }: { event: EventRecord; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="w-full max-w-md rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] shadow-xl">
        <div className="flex items-center justify-between border-b border-[var(--color-border)] px-5 py-4">
          <span className="text-sm font-semibold">Event detail</span>
          <button onClick={onClose}><X className="h-4 w-4" /></button>
        </div>
        <div className="p-5 space-y-3 text-xs">
          <dl className="grid grid-cols-2 gap-x-4 gap-y-2">
            <div><dt className="text-[var(--color-text-muted)]">Type</dt><dd className="mt-0.5 font-mono">{event.event_type}</dd></div>
            <div><dt className="text-[var(--color-text-muted)]">Severity</dt><dd className="mt-0.5 capitalize">{event.severity}</dd></div>
            <div><dt className="text-[var(--color-text-muted)]">Time</dt><dd className="mt-0.5">{formatTimestamp(event.timestamp)}</dd></div>
            {event.host_id && <div><dt className="text-[var(--color-text-muted)]">Host</dt><dd className="mt-0.5 font-mono">{event.host_id}</dd></div>}
            {event.actor && <div><dt className="text-[var(--color-text-muted)]">Actor</dt><dd className="mt-0.5">{event.actor}</dd></div>}
            {event.correlation_id && <div><dt className="text-[var(--color-text-muted)]">Correlation</dt><dd className="mt-0.5 font-mono text-[10px] break-all">{event.correlation_id}</dd></div>}
          </dl>
          <div>
            <p className="text-[var(--color-text-muted)]">Summary</p>
            <p className="mt-1 text-[var(--color-text)]">{event.summary}</p>
          </div>
          {event.detail && (
            <div>
              <p className="text-[var(--color-text-muted)]">Detail</p>
              <pre className="mt-1 overflow-x-auto rounded-md bg-[var(--color-bg)] p-3 text-[10px] text-[var(--color-text-secondary)]">
                {JSON.stringify(event.detail, null, 2)}
              </pre>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

const PAGE_SIZE = 50;

export default function Events() {
  const [events, setEvents] = useState<EventRecord[]>([]);
  const [hosts, setHosts] = useState<Host[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<EventRecord | null>(null);

  // Filters
  const [search, setSearch] = useState('');
  const [hostFilter, setHostFilter] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [severityFilter, setSeverityFilter] = useState('');
  const [offset, setOffset] = useState(0);
  const [total, setTotal] = useState(0);
  const timerRef = useRef<number | null>(null);

  const refresh = useCallback(async () => {
    try {
      const params: Record<string, unknown> = { limit: PAGE_SIZE, offset };
      if (hostFilter) params.host_id = hostFilter;
      if (typeFilter) params.event_type = typeFilter;
      if (severityFilter) params.severity = severityFilter;
      if (search) params.search = search;

      const [evs, hostList] = await Promise.all([
        liveDataSource.listEvents(params),
        liveDataSource.listHosts(),
      ]);
      setEvents(evs);
      setHosts(hostList);
      // Fetch approximate total for pagination
      setTotal(evs.length < PAGE_SIZE ? offset + evs.length : offset + PAGE_SIZE + 1);
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load events');
    } finally { setLoading(false); }
  }, [search, hostFilter, typeFilter, severityFilter, offset]);

  useEffect(() => {
    setOffset(0);
  }, [search, hostFilter, typeFilter, severityFilter]);

  useEffect(() => {
    void refresh();
    timerRef.current = window.setInterval(() => {
      // Auto-refresh only when on first page and no search active.
      if (offset === 0 && !search) void refresh();
    }, 15000);
    return () => { if (timerRef.current) window.clearInterval(timerRef.current); };
  }, [refresh, offset, search]);

  if (loading) return <LoadingState label="Loading event history…" />;

  const hasPrev = offset > 0;
  const hasNext = events.length === PAGE_SIZE;

  return (
    <div>
      <PageHeader
        title="Events & history"
        description="Append-only operational event log. Records are never modified after creation."
        action={
          <button onClick={() => void refresh()}
            className="inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]">
            <RefreshCw className="h-3.5 w-3.5" />Refresh
          </button>
        }
      />

      {error && <div className="mb-4"><ErrorState message={error} onRetry={() => void refresh()} /></div>}

      <Panel>
        {/* Filters */}
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--color-text-muted)]" />
            <input
              value={search}
              onChange={e => setSearch(e.target.value)}
              placeholder="Search summaries…"
              className="h-8 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] pl-8 pr-3 text-xs focus:outline-none focus:ring-1 focus:ring-[var(--color-accent)]"
            />
          </div>
          <select value={hostFilter} onChange={e => setHostFilter(e.target.value)}
            className="h-8 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-xs">
            <option value="">All hosts</option>
            {hosts.map(h => <option key={h.host_id} value={h.host_id}>{h.hostname}</option>)}
          </select>
          <select value={typeFilter} onChange={e => setTypeFilter(e.target.value)}
            className="h-8 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-xs">
            {EVENT_TYPE_GROUPS.map(g => (
              <option key={g.value} value={g.value}>{g.label}</option>
            ))}
          </select>
          <select value={severityFilter} onChange={e => setSeverityFilter(e.target.value)}
            className="h-8 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-xs">
            <option value="">All severities</option>
            <option value="critical">Critical</option>
            <option value="warning">Warning</option>
            <option value="info">Info</option>
          </select>
          {(search || hostFilter || typeFilter || severityFilter) && (
            <button onClick={() => { setSearch(''); setHostFilter(''); setTypeFilter(''); setSeverityFilter(''); }}
              className="inline-flex items-center gap-1 rounded-md border border-[var(--color-border)] px-2 py-1.5 text-xs text-[var(--color-text-muted)] hover:bg-[var(--color-hover)]">
              <X className="h-3 w-3" />Clear
            </button>
          )}
        </div>

        {events.length === 0 ? (
          <EmptyState
            title="No events recorded"
            description="The event log captures agent enrollments, heartbeats, host lifecycle transitions and alert activity. Events appear as the system runs."
          />
        ) : (
          <>
            <div className="space-y-0 divide-y divide-[var(--color-border)]/60">
              {events.map(ev => (
                <div
                  key={ev.id}
                  onClick={() => setSelected(ev)}
                  className="flex cursor-pointer items-start gap-3 py-3 px-1 hover:bg-[var(--color-hover)] transition-colors rounded-sm"
                >
                  <span className={dot(ev.severity)} />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-medium leading-snug">{ev.summary}</span>
                      {ev.event_type && (
                        <span className="rounded-full bg-[var(--color-surface)] px-1.5 py-0.5 text-[10px] text-[var(--color-text-muted)] border border-[var(--color-border)]">
                          {EVENT_TYPE_LABELS[ev.event_type] ?? ev.event_type}
                        </span>
                      )}
                    </div>
                    <p className="mt-0.5 text-[10px] text-[var(--color-text-muted)]">
                      {formatTimestamp(ev.timestamp)}
                      {ev.host_id && ` · ${ev.host_id}`}
                      {ev.actor && ` · by ${ev.actor}`}
                    </p>
                  </div>
                </div>
              ))}
            </div>

            {/* Pagination */}
            <div className="mt-4 flex items-center justify-between gap-3 border-t border-[var(--color-border)] pt-3">
              <span className="text-xs text-[var(--color-text-muted)]">
                Showing {offset + 1}–{offset + events.length}
                {!hasNext ? ` of ${offset + events.length}` : '+'}
              </span>
              <div className="flex gap-2">
                <button disabled={!hasPrev} onClick={() => setOffset(o => Math.max(0, o - PAGE_SIZE))}
                  className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs disabled:opacity-40 hover:bg-[var(--color-hover)]">
                  ← Previous
                </button>
                <button disabled={!hasNext} onClick={() => setOffset(o => o + PAGE_SIZE)}
                  className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs disabled:opacity-40 hover:bg-[var(--color-hover)]">
                  Next →
                </button>
              </div>
            </div>
          </>
        )}
      </Panel>

      {selected && <EventDetail event={selected} onClose={() => setSelected(null)} />}
    </div>
  );
}
