import { useCallback, useEffect, useRef, useState } from 'react';
import { AlertCircle, Bell, BellOff, Check, ChevronRight, Edit2, Plus, RefreshCw, Settings, Trash2, X } from 'lucide-react';
import { liveDataSource } from '../data/api/client';
import type { Alert, AlertRule, AlertRuleCreate, AlertSummary, Runbook } from '../data/types';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge, formatTimestamp } from '../components/ui/PagePrimitives';
import { RunbookDialog } from '../components/RunbookDialog';

// ── helpers ──────────────────────────────────────────────────────────────────

function severityColor(s: string) {
  if (s === 'critical') return 'text-[var(--color-critical)]';
  if (s === 'warning') return 'text-[var(--color-warning)]';
  return 'text-[var(--color-text-secondary)]';
}
function severityBg(s: string) {
  if (s === 'critical') return 'bg-[var(--color-critical)]/10 border-[var(--color-critical)]/30';
  if (s === 'warning') return 'bg-[var(--color-warning)]/10 border-[var(--color-warning)]/30';
  return 'bg-[var(--color-surface)] border-[var(--color-border)]';
}
function durationLabel(ms: number) {
  const s = Math.floor(ms / 1000);
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
}
const OPERATORS: Record<string, string> = {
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

const CATEGORY_LABELS: Record<string, string> = {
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

function relatedRunbookId(alert: Alert): string | null {
  const metricId = (alert.metric_id ?? '').toLowerCase();
  const code = alert.code.toLowerCase();
  if (code.includes('heartbeat') || code.includes('offline')) return 'rb-host-not-responding';
  if (metricId === 'cpu.total') return 'rb-high-cpu';
  if (metricId === 'mem.used_pct') return 'rb-high-memory';
  if (metricId === 'disk.used_pct' || alert.code.toLowerCase().includes('disk')) return 'rb-low-disk';
  if (metricId === 'probe.loss' || code.includes('packet_loss')) return 'rb-packet-loss';
  if (metricId.startsWith('probe.') || metricId.startsWith('net.') || /dns|internet|network/.test(code)) {
    return 'rb-internet-unavailable';
  }
  return null;
}

// ── Alert detail panel ────────────────────────────────────────────────────────

function AlertDetail({ alert, onClose, onAck, onResolve, onSilence, silenceMinutes }: {
  alert: Alert;
  onClose: () => void;
  onAck: (id: string) => void;
  onResolve: (id: string) => void;
  onSilence: (id: string) => void;
  silenceMinutes: number;
}) {
  const [full, setFull] = useState<Alert | null>(null);
  const [loading, setLoading] = useState(true);
  const [runbook, setRunbook] = useState<Runbook | null>(null);
  const [runbookError, setRunbookError] = useState<string | null>(null);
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
      .then(value => { if (active) setRunbook(value); })
      .catch(cause => {
        if (active) setRunbookError(cause instanceof Error ? cause.message : 'Failed to load related runbook');
      });
    return () => { active = false; };
  }, [runbookId]);

  // Parse evidence JSON if present
  let evidence: Record<string, unknown> | null = null;
  if ((a as any).evidence) {
    try {
      evidence = typeof (a as any).evidence === 'string'
        ? JSON.parse((a as any).evidence)
        : (a as any).evidence;
    } catch { evidence = null; }
  }

  return (
    <aside className="fixed inset-y-0 right-0 z-50 flex w-full max-w-[520px] flex-col border-l border-[var(--color-border)] bg-[var(--color-surface)] shadow-xl">
      <div className="flex h-14 items-center justify-between border-b border-[var(--color-border)] px-4">
        <span className="text-sm font-semibold">Alert detail</span>
        <button onClick={onClose} className="rounded-md p-1.5 hover:bg-[var(--color-hover)]"><X className="h-4 w-4" /></button>
      </div>
      {loading ? <div className="flex flex-1 items-center justify-center"><LoadingState /></div> : (
        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          <div className={`rounded-lg border p-4 ${severityBg(a.severity)}`}>
            <div className="flex items-start gap-3">
              <AlertCircle className={`mt-0.5 h-5 w-5 shrink-0 ${severityColor(a.severity)}`} />
              <div className="min-w-0">
                <p className="font-semibold text-sm leading-snug">{a.title}</p>
                {a.description && <p className="mt-1 text-xs text-[var(--color-text-secondary)]">{a.description}</p>}
              </div>
            </div>
          </div>

          <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-xs">
            <div><dt className="text-[var(--color-text-muted)]">Host</dt><dd className="mt-0.5 font-mono font-medium">{a.hostname || a.host_id}</dd></div>
            <div><dt className="text-[var(--color-text-muted)]">Status</dt><dd className="mt-0.5"><StatusBadge status={a.status} /></dd></div>
            <div><dt className="text-[var(--color-text-muted)]">Severity</dt><dd className={`mt-0.5 font-semibold uppercase text-[10px] tracking-wide ${severityColor(a.severity)}`}>{a.severity}</dd></div>
            <div><dt className="text-[var(--color-text-muted)]">Duration</dt><dd className="mt-0.5">{dur}</dd></div>
            <div><dt className="text-[var(--color-text-muted)]">Started</dt><dd className="mt-0.5">{formatTimestamp(a.created_at)}</dd></div>
            {a.resolved_at && <div><dt className="text-[var(--color-text-muted)]">Resolved</dt><dd className="mt-0.5">{formatTimestamp(a.resolved_at)}</dd></div>}
            {a.value != null && <div><dt className="text-[var(--color-text-muted)]">Current value</dt><dd className="mt-0.5 font-mono">{a.value}</dd></div>}
            {a.threshold != null && <div><dt className="text-[var(--color-text-muted)]">Threshold</dt><dd className="mt-0.5 font-mono">{a.threshold}</dd></div>}
            {a.last_seen && <div><dt className="text-[var(--color-text-muted)]">Last heartbeat</dt><dd className="mt-0.5">{formatTimestamp(a.last_seen)}</dd></div>}
            {a.acknowledged_by && <div><dt className="text-[var(--color-text-muted)]">Acked by</dt><dd className="mt-0.5">{a.acknowledged_by}</dd></div>}
            {isSilenced && <div className="col-span-2"><dt className="text-[var(--color-text-muted)]">Silenced until</dt><dd className="mt-0.5">{formatTimestamp(a.silenced_until!)}</dd></div>}
          </dl>

          {/* Structured evidence section */}
          {evidence && evidence.type === 'heartbeat_missed' && (
            <Panel title="Heartbeat evidence">
              <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
                <div><dt className="text-[var(--color-text-muted)]">Last heartbeat</dt>
                  <dd className="mt-0.5 font-mono">{evidence.last_heartbeat_ms ? formatTimestamp(evidence.last_heartbeat_ms as number) : 'never'}</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">Age at detection</dt>
                  <dd className="mt-0.5 font-mono">{evidence.age_seconds != null ? `${String(evidence.age_seconds)}s` : '—'}</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">Configured timeout</dt>
                  <dd className="mt-0.5 font-mono">{String(evidence.configured_timeout_seconds)}s</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">Detected at</dt>
                  <dd className="mt-0.5 font-mono">{evidence.detected_at_ms ? formatTimestamp(evidence.detected_at_ms as number) : '—'}</dd></div>
              </dl>
              <p className="mt-2 text-[10px] text-[var(--color-text-muted)]">
                Assessment: This alert was triggered by a missed heartbeat. The root cause
                (agent stopped, OS shutdown, network disconnect, OS unresponsive) cannot be
                determined from a missed heartbeat alone.
              </p>
            </Panel>
          )}

          {evidence && evidence.type === 'windows_event' && (
            <Panel title="Windows event evidence">
              <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
                <div><dt className="text-[var(--color-text-muted)]">Channel</dt><dd className="mt-0.5 font-mono">{String(evidence.channel ?? '—')}</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">Provider</dt><dd className="mt-0.5 font-mono break-all">{String(evidence.provider ?? '—')}</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">Event ID</dt><dd className="mt-0.5 font-mono">{String(evidence.event_id ?? '—')}</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">Record ID</dt><dd className="mt-0.5 font-mono">{String(evidence.event_record_id ?? '—')}</dd></div>
                {!!evidence.stop_code_hex && <div className="col-span-2">
                  <dt className="text-[var(--color-text-muted)]">Stop code</dt>
                  <dd className="mt-0.5 font-mono font-semibold text-[var(--color-critical)]">
                    {String(evidence.stop_code_hex)} — {String(evidence.stop_code_name ?? 'unknown')}
                  </dd>
                </div>}
                <div><dt className="text-[var(--color-text-muted)]">Event time</dt>
                  <dd className="mt-0.5">{evidence.event_time_ms ? formatTimestamp(evidence.event_time_ms as number) : '—'}</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">Detected at</dt>
                  <dd className="mt-0.5">{evidence.detected_at_ms ? formatTimestamp(evidence.detected_at_ms as number) : '—'}</dd></div>
                {!!evidence.confidence && <div className="col-span-2">
                  <dt className="text-[var(--color-text-muted)]">Confidence</dt>
                  <dd className="mt-0.5 font-mono">{String(evidence.confidence)}</dd>
                </div>}
                {!!evidence.app_name && <div>
                  <dt className="text-[var(--color-text-muted)]">Application</dt>
                  <dd className="mt-0.5 font-mono">{String(evidence.app_name)}</dd>
                </div>}
                {!!evidence.exception_code && <div>
                  <dt className="text-[var(--color-text-muted)]">Exception code</dt>
                  <dd className="mt-0.5 font-mono">{String(evidence.exception_code)}</dd>
                </div>}
              </dl>
              <p className="mt-2 text-[10px] text-[var(--color-text-muted)]">
                Assessment: Evidence is sourced from actual Windows Event Log records uploaded
                by the agent after system recovery. The root cause requires further investigation.
              </p>
            </Panel>
          )}

          {evidence && evidence.type === 'disk_health' && (() => {
            const hs = String(evidence.health_status ?? 'unknown');
            const relOk = !!evidence.reliability_supported;
            return (
              <Panel title="Disk health evidence">
                <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
                  <div><dt className="text-[var(--color-text-muted)]">Device</dt><dd className="mt-0.5 font-mono">{String(evidence.device_id ?? '—')}</dd></div>
                  <div><dt className="text-[var(--color-text-muted)]">Model</dt><dd className="mt-0.5">{String(evidence.model ?? '—')}</dd></div>
                  <div><dt className="text-[var(--color-text-muted)]">Health status</dt>
                    <dd className={`mt-0.5 font-semibold ${hs === 'Unhealthy' ? 'text-[var(--color-critical)]' : 'text-[var(--color-warning)]'}`}>
                      {hs}
                    </dd></div>
                  <div><dt className="text-[var(--color-text-muted)]">Op. status</dt><dd className="mt-0.5">{String(evidence.operational_status ?? '—')}</dd></div>
                  <div><dt className="text-[var(--color-text-muted)]">Reliability data</dt>
                    <dd className="mt-0.5">{relOk ? 'Supported' : 'Not available from this hardware/driver'}</dd></div>
                  {evidence.uncorrected_read_errors != null && <div>
                    <dt className="text-[var(--color-text-muted)]">Uncorrected reads</dt>
                    <dd className="mt-0.5 font-mono">{String(evidence.uncorrected_read_errors)}</dd>
                  </div>}
                  {evidence.uncorrected_write_errors != null && <div>
                    <dt className="text-[var(--color-text-muted)]">Uncorrected writes</dt>
                    <dd className="mt-0.5 font-mono">{String(evidence.uncorrected_write_errors)}</dd>
                  </div>}
                  {evidence.temperature != null && <div>
                    <dt className="text-[var(--color-text-muted)]">Temperature</dt>
                    <dd className="mt-0.5 font-mono">{String(evidence.temperature)}°C</dd>
                  </div>}
                  {evidence.wear != null && <div>
                    <dt className="text-[var(--color-text-muted)]">Wear</dt>
                    <dd className="mt-0.5 font-mono">{String(evidence.wear)}%</dd>
                  </div>}
                </dl>
              </Panel>
            );
          })()}

          {runbookId && (
            <Panel title="Related troubleshooting runbook">
              {runbookError ? (
                <p className="text-xs text-[var(--color-critical)]">Could not load the related runbook: {runbookError}</p>
              ) : runbook ? (
                <div>
                  <p className="text-xs font-medium">{runbook.title}</p>
                  <p className="mt-1 text-xs text-[var(--color-text-secondary)]">{runbook.description}</p>
                  <button
                    onClick={() => setShowRunbook(true)}
                    className="mt-3 rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs hover:bg-[var(--color-hover)]"
                  >
                    View diagnostic sequence
                  </button>
                </div>
              ) : (
                <p className="text-xs text-[var(--color-text-secondary)]">Loading related runbook…</p>
              )}
            </Panel>
          )}

          {a.status !== 'resolved' && (
            <div className="flex flex-wrap gap-2">
              {a.status !== 'acknowledged' && (
                <button onClick={() => onAck(a.id)} className="inline-flex items-center gap-1.5 rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs hover:bg-[var(--color-hover)]">
                  <Check className="h-3 w-3" />Acknowledge
                </button>
              )}
              <button onClick={() => onSilence(a.id)} className="inline-flex items-center gap-1.5 rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs hover:bg-[var(--color-hover)]">
                <BellOff className="h-3 w-3" />Silence {silenceMinutes >= 60 && silenceMinutes % 60 === 0 ? `${silenceMinutes / 60}h` : `${silenceMinutes}m`}
              </button>
              <button onClick={() => onResolve(a.id)} className="inline-flex items-center gap-1.5 rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs text-[var(--color-critical)] hover:bg-[var(--color-critical)]/10">
                <Check className="h-3 w-3" />Resolve
              </button>
            </div>
          )}

          {a.related_events && a.related_events.length > 0 && (
            <Panel title="Related events">
              <div className="space-y-1.5">
                {a.related_events.map(ev => (
                  <div key={ev.id} className="flex items-start gap-3 text-xs">
                    <span className="mt-0.5 shrink-0 text-[10px] text-[var(--color-text-muted)]">{formatTimestamp(ev.timestamp)}</span>
                    <span className={`shrink-0 mt-0.5 ${severityColor(ev.severity)}`}>●</span>
                    <span className="text-[var(--color-text-secondary)]">{ev.summary}</span>
                  </div>
                ))}
              </div>
            </Panel>
          )}
        </div>
      )}
      {showRunbook && runbook && (
        <RunbookDialog runbook={runbook} onClose={() => setShowRunbook(false)} />
      )}
    </aside>
  );
}

// ── Rule editor modal ─────────────────────────────────────────────────────────

function RuleEditor({ initial, onSave, onClose }: {
  initial?: AlertRule | null;
  onSave: (rule: AlertRuleCreate) => void;
  onClose: () => void;
}) {
  const [form, setForm] = useState<AlertRuleCreate>({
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

  const field = (key: keyof AlertRuleCreate, value: unknown) =>
    setForm(prev => ({ ...prev, [key]: value }));

  const handleSubmit = async () => {
    if (!form.name.trim()) return;
    setSaving(true);
    try { onSave(form); } finally { setSaving(false); }
  };

  const lbl = 'block text-xs text-[var(--color-text-muted)] mb-1';
  const inp = 'w-full rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 py-2 text-xs focus:outline-none focus:ring-1 focus:ring-[var(--color-accent)]';

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="w-full max-w-lg rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] shadow-xl">
        <div className="flex items-center justify-between border-b border-[var(--color-border)] px-5 py-4">
          <h3 className="text-sm font-semibold">{initial ? 'Edit rule' : 'New alert rule'}</h3>
          <button onClick={onClose}><X className="h-4 w-4" /></button>
        </div>
        <div className="max-h-[70vh] overflow-y-auto p-5 space-y-4">
          <div>
            <label className={lbl}>Rule name *</label>
            <input className={inp} value={form.name} onChange={e => field('name', e.target.value)} placeholder="e.g. CPU high" />
          </div>
          <div>
            <label className={lbl}>Description</label>
            <input className={inp} value={form.description ?? ''} onChange={e => field('description', e.target.value)} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={lbl}>Category</label>
              <select className={inp} value={form.category} onChange={e => field('category', e.target.value)}>
                {CATEGORIES.map(c => <option key={c}>{c}</option>)}
              </select>
            </div>
            <div>
              <label className={lbl}>Severity</label>
              <select className={inp} value={form.severity} onChange={e => field('severity', e.target.value)}>
                {SEVERITIES.map(s => <option key={s}>{s}</option>)}
              </select>
            </div>
            <div>
              <label className={lbl}>Metric</label>
              <select className={inp} value={form.metric_id ?? ''} onChange={e => field('metric_id', e.target.value)}>
                <option value="">— none —</option>
                {METRIC_OPTIONS.map(m => <option key={m}>{m}</option>)}
              </select>
            </div>
            <div>
              <label className={lbl}>Operator</label>
              <select className={inp} value={form.operator} onChange={e => field('operator', e.target.value)}>
                {Object.entries(OPERATORS).map(([k, v]) => <option key={k} value={k}>{k} ({v})</option>)}
              </select>
            </div>
            <div>
              <label className={lbl}>Threshold</label>
              <input type="number" className={inp} value={form.threshold} onChange={e => field('threshold', Number(e.target.value))} />
            </div>
            <div>
              <label className={lbl}>Duration (s)</label>
              <input type="number" min={0} className={inp} value={form.duration_seconds} onChange={e => field('duration_seconds', Number(e.target.value))} />
            </div>
            <div>
              <label className={lbl}>Eval window (s)</label>
              <input type="number" min={30} className={inp} value={form.eval_window_seconds} onChange={e => field('eval_window_seconds', Number(e.target.value))} />
            </div>
            <div>
              <label className={lbl}>Grace period (s)</label>
              <input type="number" min={0} className={inp} value={form.grace_period_seconds} onChange={e => field('grace_period_seconds', Number(e.target.value))} />
            </div>
          </div>
          <label className="flex items-center gap-2 text-xs cursor-pointer">
            <input type="checkbox" checked={!!form.enabled} onChange={e => field('enabled', e.target.checked)} className="h-3.5 w-3.5" />
            Enabled
          </label>
        </div>
        <div className="flex justify-end gap-2 border-t border-[var(--color-border)] px-5 py-4">
          <button onClick={onClose} className="rounded-md border border-[var(--color-border)] px-4 py-2 text-xs hover:bg-[var(--color-hover)]">Cancel</button>
          <button onClick={handleSubmit} disabled={saving || !form.name.trim()} className="rounded-md bg-[var(--color-accent)] px-4 py-2 text-xs text-white disabled:opacity-50">
            {saving ? 'Saving…' : 'Save'}
          </button>
        </div>
      </div>
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

type Tab = 'alerts' | 'rules';
type StatusFilter = 'all' | 'active' | 'acknowledged' | 'resolved';

export default function Alerts() {
  const [tab, setTab] = useState<Tab>('alerts');
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [rules, setRules] = useState<AlertRule[]>([]);
  const [summary, setSummary] = useState<AlertSummary | null>(null);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('active');
  const [severityFilter, setSeverityFilter] = useState('all');
  const [categoryFilter, setCategoryFilter] = useState('all');
  const [search, setSearch] = useState('');
  const [selectedAlert, setSelectedAlert] = useState<Alert | null>(null);
  const [editRule, setEditRule] = useState<AlertRule | null | undefined>(undefined); // undefined=closed, null=new
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [silenceMinutes, setSilenceMinutes] = useState(60);
  const timerRef = useRef<number | null>(null);

  const refreshAlerts = useCallback(async () => {
    try {
      const params: Record<string, unknown> = { limit: 300 };
      if (statusFilter !== 'all') params.status = statusFilter;
      if (severityFilter !== 'all') params.severity = severityFilter;
      const [a, s] = await Promise.all([
        liveDataSource.listAlerts(params),
        liveDataSource.alertSummary().catch(() => null),
      ]);
      setAlerts(a);
      setSummary(s);
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load alerts');
    } finally { setLoading(false); }
  }, [statusFilter, severityFilter]);

  const refreshRules = useCallback(async () => {
    try {
      setRules(await liveDataSource.listAlertRules());
    } catch { /* non-fatal */ }
  }, []);

  useEffect(() => {
    void refreshAlerts();
    void refreshRules();
    liveDataSource.getSettings('alerting')
      .then(settings => {
        const configured = Number(settings.alerting?.silence_default_minutes?.value);
        if (Number.isFinite(configured) && configured > 0) setSilenceMinutes(configured);
      })
      .catch(cause => setActionError(cause instanceof Error ? cause.message : 'Failed to load alert silence setting'));
    timerRef.current = window.setInterval(() => { void refreshAlerts(); }, 10000);
    return () => { if (timerRef.current) window.clearInterval(timerRef.current); };
  }, [refreshAlerts, refreshRules]);

  const doAck = useCallback(async (id: string) => {
    try {
      await liveDataSource.acknowledgeAlert(id);
      void refreshAlerts();
      setSelectedAlert(null);
    } catch (e) { setActionError(e instanceof Error ? e.message : 'Failed'); }
  }, [refreshAlerts]);

  const doResolve = useCallback(async (id: string) => {
    try {
      await liveDataSource.resolveAlert(id);
      void refreshAlerts();
      setSelectedAlert(null);
    } catch (e) { setActionError(e instanceof Error ? e.message : 'Failed'); }
  }, [refreshAlerts]);

  const doSilence = useCallback(async (id: string) => {
    try {
      await liveDataSource.silenceAlert(id, silenceMinutes * 60);
      void refreshAlerts();
    } catch (e) { setActionError(e instanceof Error ? e.message : 'Failed'); }
  }, [refreshAlerts, silenceMinutes]);

  const doSaveRule = useCallback(async (data: AlertRuleCreate) => {
    try {
      if (editRule?.id) {
        await liveDataSource.updateAlertRule(editRule.id, data);
      } else {
        await liveDataSource.createAlertRule(data);
      }
      setEditRule(undefined);
      void refreshRules();
    } catch (e) { setActionError(e instanceof Error ? e.message : 'Failed to save rule'); }
  }, [editRule, refreshRules]);

  const doToggleRule = useCallback(async (rule: AlertRule) => {
    try {
      await liveDataSource.updateAlertRule(rule.id, { enabled: rule.enabled !== 1 });
      void refreshRules();
    } catch (e) { setActionError(e instanceof Error ? e.message : 'Failed'); }
  }, [refreshRules]);

  const doDeleteRule = useCallback(async (id: string) => {
    if (!confirm('Delete this alert rule?')) return;
    try {
      await liveDataSource.deleteAlertRule(id);
      void refreshRules();
    } catch (e) { setActionError(e instanceof Error ? e.message : 'Failed'); }
  }, [refreshRules]);

  const filtered = alerts.filter(a => {
    if (search && !a.title.toLowerCase().includes(search.toLowerCase()) &&
        !a.host_id.toLowerCase().includes(search.toLowerCase())) return false;
    if (categoryFilter !== 'all' && (a as any).category && (a as any).category !== categoryFilter) return false;
    return true;
  });

  if (loading) return <LoadingState label="Loading alerts…" />;

  return (
    <div>
      <PageHeader
        title="Alerts"
        description="Active alerts, rule configuration and alert history."
        action={
          <div className="flex items-center gap-2">
            <button onClick={() => { void refreshAlerts(); void refreshRules(); }}
              className="inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]">
              <RefreshCw className="h-3.5 w-3.5" />Refresh
            </button>
          </div>
        }
      />

      {/* Summary strip */}
      {summary && (
        <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[
            { label: 'Active', value: summary.active, color: 'text-[var(--color-critical)]' },
            { label: 'Acknowledged', value: summary.acknowledged, color: 'text-[var(--color-warning)]' },
            { label: 'Critical', value: summary.critical, color: 'text-[var(--color-critical)]' },
            { label: 'Warning', value: summary.warning, color: 'text-[var(--color-warning)]' },
          ].map(item => (
            <div key={item.label} className="panel text-center">
              <p className={`font-mono text-2xl font-semibold ${item.color}`}>{item.value}</p>
              <p className="mt-1 text-xs text-[var(--color-text-muted)]">{item.label}</p>
            </div>
          ))}
        </div>
      )}

      {error && <div className="mb-4"><ErrorState message={error} onRetry={() => void refreshAlerts()} /></div>}
      {actionError && (
        <div className="mb-4 flex items-center justify-between rounded-md border border-[var(--color-critical)]/40 bg-[var(--color-critical)]/5 px-4 py-2 text-xs text-[var(--color-critical)]">
          {actionError}
          <button onClick={() => setActionError(null)}><X className="h-3.5 w-3.5" /></button>
        </div>
      )}

      {/* Tab bar */}
      <div className="mb-4 flex gap-0 border-b border-[var(--color-border)]">
        {(['alerts', 'rules'] as Tab[]).map(t => (
          <button key={t} onClick={() => setTab(t)}
            className={`px-4 py-2.5 text-xs font-medium border-b-2 -mb-px transition-colors ${
              tab === t ? 'border-[var(--color-accent)] text-[var(--color-accent)]'
                : 'border-transparent text-[var(--color-text-secondary)] hover:text-[var(--color-text)]'
            }`}>
            {t === 'alerts' ? (
              <span className="flex items-center gap-2"><Bell className="h-3.5 w-3.5" />Alerts
                {summary && summary.active > 0 && tab !== 'alerts' && (
                  <span className="rounded-full bg-[var(--color-critical)] px-1.5 py-0.5 text-[10px] text-white">{summary.active}</span>
                )}
              </span>
            ) : (
              <span className="flex items-center gap-2"><Settings className="h-3.5 w-3.5" />Alert rules</span>
            )}
          </button>
        ))}
      </div>

      {tab === 'alerts' && (
        <Panel>
          {/* Filters */}
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search alerts…"
              className="h-8 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-xs focus:outline-none focus:ring-1 focus:ring-[var(--color-accent)]" />
            <select value={statusFilter} onChange={e => setStatusFilter(e.target.value as StatusFilter)}
              className="h-8 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-xs">
              <option value="all">All statuses</option>
              <option value="active">Active</option>
              <option value="acknowledged">Acknowledged</option>
              <option value="resolved">Resolved</option>
            </select>
            <select value={severityFilter} onChange={e => setSeverityFilter(e.target.value)}
              className="h-8 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-xs">
              <option value="all">All severities</option>
              <option value="critical">Critical</option>
              <option value="warning">Warning</option>
              <option value="info">Info</option>
            </select>
            <select value={categoryFilter} onChange={e => setCategoryFilter(e.target.value)}
              className="h-8 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-xs">
              <option value="all">All categories</option>
              {CATEGORIES.map(c => <option key={c} value={c}>{CATEGORY_LABELS[c] ?? c}</option>)}
            </select>
            <span className="ml-auto text-xs text-[var(--color-text-muted)]">{filtered.length} alert{filtered.length !== 1 ? 's' : ''}</span>
          </div>

          {filtered.length === 0 ? (
            <EmptyState title="No alerts match" description="Alerts fire automatically when configured rule conditions are sustained. No conditions are currently breached." />
          ) : (
            <div className="space-y-1.5">
              {filtered.map(a => (
                <div key={a.id} onClick={() => setSelectedAlert(a)}
                  className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 transition-colors hover:bg-[var(--color-hover)] ${severityBg(a.severity)}`}>
                  <AlertCircle className={`mt-0.5 h-4 w-4 shrink-0 ${severityColor(a.severity)}`} />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-semibold leading-snug">{a.title}</span>
                      <StatusBadge status={a.status} />
                      <span className={`text-[10px] font-semibold uppercase tracking-wide ${severityColor(a.severity)}`}>{a.severity}</span>
                    </div>
                    <p className="mt-0.5 text-[11px] text-[var(--color-text-muted)]">
                      {a.hostname || a.host_id} · {formatTimestamp(a.created_at)}
                      {a.value != null && ` · value: ${a.value}`}
                      {a.threshold != null && ` / threshold: ${a.threshold}`}
                    </p>
                  </div>
                  <ChevronRight className="h-3.5 w-3.5 shrink-0 text-[var(--color-text-muted)]" />
                </div>
              ))}
            </div>
          )}
        </Panel>
      )}

      {tab === 'rules' && (
        <Panel title="Alert rules" subtitle="Define conditions that generate alerts. Rules are evaluated every 15 seconds."
          className=""
        >
          <div className="mb-4 flex justify-end">
            <button onClick={() => setEditRule(null)}
              className="inline-flex items-center gap-2 rounded-md border border-[var(--color-accent)] px-3 py-2 text-xs text-[var(--color-accent)] hover:bg-[var(--color-accent-bg)]">
              <Plus className="h-3.5 w-3.5" />New rule
            </button>
          </div>
          {rules.length === 0 ? (
            <EmptyState title="No alert rules" description="Create a rule to start monitoring conditions." />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[700px] text-left text-xs">
                <thead className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]">
                  <tr>
                    {['NAME', 'CATEGORY', 'CONDITION', 'SEVERITY', 'ENABLED', ''].map(h => (
                      <th key={h} className="px-3 py-3 font-medium">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rules.map(r => (
                    <tr key={r.id} className="border-b border-[var(--color-border)]/70">
                      <td className="px-3 py-3">
                        <p className="font-medium">{r.name}</p>
                        {r.description && <p className="mt-0.5 text-[10px] text-[var(--color-text-muted)]">{r.description}</p>}
                      </td>
                      <td className="px-3 py-3">{CATEGORY_LABELS[r.category] ?? r.category}</td>
                      <td className="px-3 py-3 font-mono text-[10px]">
                        {r.metric_id ? `${r.metric_id} ${OPERATORS[r.operator] ?? r.operator} ${r.threshold}` : r.operator === 'event_based' ? 'event-based' : r.operator}
                      </td>
                      <td className={`px-3 py-3 font-semibold uppercase text-[10px] tracking-wide ${severityColor(r.severity)}`}>{r.severity}</td>
                      <td className="px-3 py-3">
                        <button onClick={() => doToggleRule(r)}
                          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${r.enabled ? 'bg-[var(--color-success-bg)] text-[var(--color-success)]' : 'bg-[var(--color-surface)] text-[var(--color-text-muted)]'}`}>
                          {r.enabled ? 'ON' : 'OFF'}
                        </button>
                      </td>
                      <td className="px-3 py-3">
                        <div className="flex items-center gap-2">
                          <button onClick={() => setEditRule(r)} className="rounded p-1 hover:bg-[var(--color-hover)]"><Edit2 className="h-3 w-3" /></button>
                          <button onClick={() => doDeleteRule(r.id)} className="rounded p-1 hover:bg-[var(--color-critical)]/10 text-[var(--color-critical)]"><Trash2 className="h-3 w-3" /></button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      )}

      {selectedAlert && (
        <AlertDetail
          alert={selectedAlert}
          onClose={() => setSelectedAlert(null)}
          onAck={doAck}
          onResolve={doResolve}
          onSilence={doSilence}
          silenceMinutes={silenceMinutes}
        />
      )}

      {editRule !== undefined && (
        <RuleEditor
          initial={editRule}
          onSave={doSaveRule}
          onClose={() => setEditRule(undefined)}
        />
      )}
    </div>
  );
}
