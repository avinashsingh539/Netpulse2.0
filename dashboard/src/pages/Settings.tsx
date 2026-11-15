import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Bell, Database, Monitor, Plus, Save, Server, Settings as SettingsIcon, Shield, X } from 'lucide-react';
import { liveDataSource } from '../data/api/client';
import type { DatabaseInfo, NotificationChannel, SecuritySettings, Settings } from '../data/types';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, formatTimestamp } from '../components/ui/PagePrimitives';
import { useApplicationSettingsStore, useThemeStore } from '../app/store';
import { configureDateDisplay, DEFAULT_DISPLAY_TIMEZONE } from '../data/format';

// ── Tab definitions ────────────────────────────────────────────────────────────

const TABS = [
  { id: 'general', label: 'General', icon: SettingsIcon },
  { id: 'monitoring', label: 'Monitoring', icon: Monitor },
  { id: 'alerting', label: 'Alerting', icon: Bell },
  { id: 'notifications', label: 'Notifications', icon: Bell },
  { id: 'agents', label: 'Agent management', icon: Server },
  { id: 'security', label: 'Access & security', icon: Shield },
  { id: 'data', label: 'Data management', icon: Database },
] as const;
type TabId = (typeof TABS)[number]['id'];

// ── Setting row ────────────────────────────────────────────────────────────────

function SettingRow({
  label,
  settingKey,
  value,
  type = 'text',
  options,
  unit,
  pending,
  onChange,
}: {
  label: string;
  settingKey: string;
  value: unknown;
  type?: 'text' | 'number' | 'boolean' | 'select';
  options?: string[];
  unit?: string;
  pending: boolean;
  onChange: (key: string, val: unknown) => void;
}) {
  const displayValue = type === 'boolean'
    ? (value === true || value === 'true')
    : (value !== null && value !== undefined ? String(value) : '');

  return (
    <div className="flex items-center justify-between gap-4 rounded-md border border-[var(--color-border)] px-4 py-3">
      <div className="min-w-0">
        <p className="text-xs font-medium">{label}</p>
        <p className="mt-0.5 text-[10px] font-mono text-[var(--color-text-muted)]">{settingKey}</p>
      </div>
      <div className="flex shrink-0 items-center gap-2">
        {type === 'boolean' ? (
          <button
            onClick={() => onChange(settingKey, !displayValue)}
            disabled={pending}
            aria-label={`Toggle ${label}`}
            className={`relative inline-flex h-5 w-9 items-center rounded-full transition-colors ${
              displayValue ? 'bg-[var(--color-accent)]' : 'bg-[var(--color-border)]'
            } disabled:opacity-50`}
          >
            <span className={`inline-block h-3.5 w-3.5 rounded-full bg-white shadow transition-transform ${
              displayValue ? 'translate-x-4' : 'translate-x-0.5'
            }`} />
          </button>
        ) : type === 'select' ? (
          <select
            value={String(displayValue)}
            disabled={pending}
            aria-label={label}
            onChange={e => onChange(settingKey, e.target.value)}
            className="w-48 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-2 py-1 text-xs"
          >
            {options?.map(option => <option key={option} value={option}>{option}</option>)}
          </select>
        ) : type === 'number' ? (
          <div className="flex items-center gap-1">
            <input
              type="number"
              value={displayValue as string}
              disabled={pending}
              aria-label={label}
              onChange={e => onChange(settingKey, Number(e.target.value))}
              className="w-20 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-2 py-1 text-right text-xs font-mono"
            />
            {unit && <span className="text-xs text-[var(--color-text-muted)]">{unit}</span>}
          </div>
        ) : (
          <input
            type="text"
            value={displayValue as string}
            disabled={pending}
            aria-label={label}
            onChange={e => onChange(settingKey, e.target.value)}
            className="w-40 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-2 py-1 text-xs"
          />
        )}
      </div>
    </div>
  );
}

type ChannelType = NotificationChannel['channel_type'];
type ChannelFormValue = string | boolean;

const CHANNEL_FIELDS: Record<ChannelType, Array<{ key: string; label: string; secret?: boolean; boolean?: boolean }>> = {
  email: [
    { key: 'smtp_host', label: 'SMTP host' },
    { key: 'smtp_port', label: 'SMTP port' },
    { key: 'from_email', label: 'From address' },
    { key: 'to_email', label: 'Test recipient' },
    { key: 'username', label: 'SMTP username' },
    { key: 'password', label: 'SMTP password', secret: true },
    { key: 'use_tls', label: 'Use STARTTLS', boolean: true },
  ],
  webhook: [
    { key: 'url', label: 'Webhook URL' },
    { key: 'token', label: 'Bearer token', secret: true },
  ],
  in_app: [],
};

function ChannelEditor({
  initial,
  saving,
  onSave,
  onCancel,
}: {
  initial?: NotificationChannel;
  saving: boolean;
  onSave: (value: { channel_type: ChannelType; name: string; config: Record<string, unknown> }) => void;
  onCancel: () => void;
}) {
  const [channelType, setChannelType] = useState<ChannelType>(initial?.channel_type ?? 'webhook');
  const [name, setName] = useState(initial?.name ?? '');
  const [config, setConfig] = useState<Record<string, ChannelFormValue>>(() => {
    if (!initial) return { use_tls: true };
    const values: Record<string, ChannelFormValue> = {};
    for (const [key, value] of Object.entries(initial?.config ?? {})) {
      if (typeof value === 'boolean' || (value !== null && !String(value).includes('configured'))) {
        values[key] = typeof value === 'boolean' ? value : String(value);
      }
    }
    return values;
  });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const submitted: Record<string, unknown> = {};
    for (const field of CHANNEL_FIELDS[channelType]) {
      const value = config[field.key];
      if (field.boolean) submitted[field.key] = value === true;
      else if (typeof value === 'string' && value.trim()) {
        submitted[field.key] = field.key === 'smtp_port' ? Number(value) : value.trim();
      }
    }
    onSave({ channel_type: channelType, name: name.trim(), config: submitted });
  };

  const inputClass = 'w-full rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-2 py-1.5 text-xs';
  return (
    <form onSubmit={submit} className="space-y-3 rounded-md border border-[var(--color-border)] p-4">
      <div className="grid gap-3 md:grid-cols-2">
        <label className="space-y-1 text-[10px] text-[var(--color-text-secondary)]">
          Channel type
          <select
            value={channelType}
            disabled={!!initial || saving}
            onChange={event => {
              const next = event.target.value as ChannelType;
              setChannelType(next);
              setConfig(next === 'email' ? { use_tls: true } : {});
            }}
            className={inputClass}
          >
            <option value="webhook">Webhook</option>
            <option value="email">Email (SMTP)</option>
            <option value="in_app">In-app event</option>
          </select>
        </label>
        <label className="space-y-1 text-[10px] text-[var(--color-text-secondary)]">
          Channel name
          <input required maxLength={100} value={name} onChange={event => setName(event.target.value)} className={inputClass} />
        </label>
        {CHANNEL_FIELDS[channelType].map(field => (
          <label key={field.key} className="space-y-1 text-[10px] text-[var(--color-text-secondary)]">
            {field.label}{field.secret && initial && <span className="ml-1">(leave blank to keep configured value)</span>}
            {field.boolean ? (
              <input
                type="checkbox"
                checked={config[field.key] === true}
                onChange={event => setConfig(prev => ({ ...prev, [field.key]: event.target.checked }))}
                className="ml-2 h-3.5 w-3.5"
              />
            ) : (
              <input
                type={field.secret ? 'password' : field.key === 'smtp_port' ? 'number' : 'text'}
                required={!initial && (field.key === 'url' || ['smtp_host', 'from_email', 'to_email'].includes(field.key))}
                value={String(config[field.key] ?? '')}
                autoComplete="new-password"
                onChange={event => setConfig(prev => ({ ...prev, [field.key]: event.target.value }))}
                className={inputClass}
              />
            )}
          </label>
        ))}
      </div>
      {initial && <p className="text-[10px] text-[var(--color-text-muted)]">Secret values are never returned by the API. Leave a secret field blank to preserve its current value.</p>}
      <div className="flex justify-end gap-2">
        <button type="button" onClick={onCancel} disabled={saving} className="inline-flex items-center gap-1 rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs">
          <X className="h-3 w-3" />Cancel
        </button>
        <button type="submit" disabled={saving || !name.trim()} className="rounded-md bg-[var(--color-accent)] px-3 py-1.5 text-xs text-white disabled:opacity-50">
          {saving ? 'Saving…' : initial ? 'Update channel' : 'Create channel'}
        </button>
      </div>
    </form>
  );
}

// ── Main component ─────────────────────────────────────────────────────────────

export default function SettingsPage() {
  const [activeTab, setActiveTab] = useState<TabId>('general');
  const [settings, setSettings] = useState<Settings>({});
  const [pendingUpdates, setPendingUpdates] = useState<Record<string, unknown>>({});
  const [channels, setChannels] = useState<NotificationChannel[]>([]);
  const [dbInfo, setDbInfo] = useState<DatabaseInfo | null>(null);
  const [agents, setAgents] = useState<Array<Record<string, unknown>>>([]);
  const [security, setSecurity] = useState<SecuritySettings | null>(null);
  const [securityError, setSecurityError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [channelSaving, setChannelSaving] = useState(false);
  const [testingChannel, setTestingChannel] = useState<string | null>(null);
  const [channelEditor, setChannelEditor] = useState<string | null>(null);
  const [channelError, setChannelError] = useState<string | null>(null);
  const [databaseError, setDatabaseError] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<Record<string, { result: string; error: string | null }>>({});
  const [error, setError] = useState<string | null>(null);
  const [saveSuccess, setSaveSuccess] = useState(false);
  const setAppName = useApplicationSettingsStore(state => state.setAppName);
  const setTheme = useThemeStore(state => state.setTheme);

  const refresh = useCallback(async () => {
    try {
      const [s, ch, ag] = await Promise.all([
        liveDataSource.getSettings(),
        liveDataSource.listNotificationChannels(),
        liveDataSource.listAgents(),
      ]);
      setSettings(s);
      setChannels(ch);
      setAgents(ag);
      try {
        setSecurity(await liveDataSource.getSecuritySettings());
        setSecurityError(null);
      } catch (cause) {
        setSecurity(null);
        setSecurityError(cause instanceof Error ? cause.message : 'Security capabilities could not be loaded');
      }
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Failed to load settings');
    } finally {
      setLoading(false);
    }
  }, []);

  const refreshDb = useCallback(async () => {
    try {
      const info = await liveDataSource.getDatabaseInfo();
      setDbInfo(info);
      setDatabaseError(null);
    } catch (cause) {
      setDatabaseError(cause instanceof Error ? cause.message : 'Failed to load database information');
    }
  }, []);

  useEffect(() => {
    void refresh();
    void refreshDb();
  }, [refresh, refreshDb]);

  const handleChange = useCallback((key: string, val: unknown) => {
    setPendingUpdates(prev => ({ ...prev, [key]: val }));
    // Also update local settings view
    setSettings(prev => {
      const cat = key.split('.')[0];
      const subKey = key.split('.').slice(1).join('.');
      if (!prev[cat]) return prev;
      return {
        ...prev,
        [cat]: {
          ...prev[cat],
          [subKey]: { ...prev[cat][subKey], value: val, raw_key: key },
        },
      };
    });
  }, []);

  const handleSave = useCallback(async () => {
    if (Object.keys(pendingUpdates).length === 0) return;
    setSaving(true);
    setSaveSuccess(false);
    try {
      await liveDataSource.updateSettings(pendingUpdates);
      const saved = await liveDataSource.getSettings();
      setSettings(saved);
      const general = saved.general ?? {};
      setAppName(String(general.app_name?.value ?? 'NetPulse'));
      configureDateDisplay(
        String(general.timezone?.value ?? DEFAULT_DISPLAY_TIMEZONE),
        String(general.date_format?.value ?? 'YYYY-MM-DD HH:mm:ss'),
      );
      const defaultTheme = general.default_theme?.value;
      if (!useThemeStore.getState().userPreference && (defaultTheme === 'dark' || defaultTheme === 'light')) {
        setTheme(defaultTheme);
      }
      setPendingUpdates({});
      setSaveSuccess(true);
      setTimeout(() => setSaveSuccess(false), 3000);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Failed to save settings');
    } finally {
      setSaving(false);
    }
  }, [pendingUpdates, setAppName, setTheme]);

  const handleSaveChannel = useCallback(async (value: {
    channel_type: ChannelType;
    name: string;
    config: Record<string, unknown>;
  }) => {
    setChannelSaving(true);
    setChannelError(null);
    try {
      if (channelEditor && channelEditor !== 'new') {
        await liveDataSource.updateNotificationChannel(channelEditor, { name: value.name, config: value.config });
      } else {
        await liveDataSource.createNotificationChannel({ ...value, enabled: true });
      }
      setChannels(await liveDataSource.listNotificationChannels());
      setChannelEditor(null);
    } catch (cause) {
      setChannelError(cause instanceof Error ? cause.message : 'Failed to save notification channel');
    } finally {
      setChannelSaving(false);
    }
  }, [channelEditor]);

  const handleToggleChannel = useCallback(async (channel: NotificationChannel) => {
    setChannelSaving(true);
    setChannelError(null);
    try {
      await liveDataSource.updateNotificationChannel(channel.id, { enabled: !channel.enabled });
      setChannels(await liveDataSource.listNotificationChannels());
    } catch (cause) {
      setChannelError(cause instanceof Error ? cause.message : 'Failed to update notification channel');
    } finally {
      setChannelSaving(false);
    }
  }, []);

  const handleTestChannel = useCallback(async (channelId: string) => {
    setTestingChannel(channelId);
    try {
      const result = await liveDataSource.testNotificationChannel(channelId);
      setTestResult(prev => ({
        ...prev,
        [channelId]: { result: result.result, error: result.error },
      }));
      setChannels(await liveDataSource.listNotificationChannels());
    } catch (cause) {
      setTestResult(prev => ({
        ...prev,
        [channelId]: { result: 'failure', error: cause instanceof Error ? cause.message : 'Unknown error' },
      }));
    } finally {
      setTestingChannel(null);
    }
  }, []);

  const getVal = (category: string, subKey: string): unknown => {
    return settings[category]?.[subKey]?.value;
  };

  const hasPending = Object.keys(pendingUpdates).length > 0;

  if (loading) return <LoadingState label="Loading settings…" />;

  return (
    <div>
      <PageHeader
        title="Settings"
        description="Application configuration, monitoring parameters, alerting thresholds, and system information."
        action={
          hasPending ? (
            <button
              onClick={handleSave}
              disabled={saving}
              className="inline-flex items-center gap-2 rounded-md bg-[var(--color-accent)] px-4 py-2 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" />
              {saving ? 'Saving…' : 'Save changes'}
            </button>
          ) : saveSuccess ? (
            <span className="text-xs text-[var(--color-success)]">✓ Saved</span>
          ) : undefined
        }
      />

      {error && <div className="mb-4"><ErrorState message={error} onRetry={refresh} /></div>}

      {/* Tab bar */}
      <div className="mb-4 flex gap-1 overflow-x-auto border-b border-[var(--color-border)] pb-px">
        {TABS.map(tab => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={`flex shrink-0 items-center gap-1.5 rounded-t-md px-3 py-2 text-xs transition-colors ${
              activeTab === tab.id
                ? 'border-b-2 border-[var(--color-accent)] font-semibold text-[var(--color-accent)]'
                : 'text-[var(--color-text-secondary)] hover:text-[var(--color-text)]'
            }`}
          >
            <tab.icon className="h-3.5 w-3.5" />
            {tab.label}
          </button>
        ))}
      </div>

      {/* General */}
      {activeTab === 'general' && (
        <div className="space-y-3">
          <Panel title="General settings">
            <div className="space-y-2">
              <SettingRow label="Application name" settingKey="general.app_name" value={getVal('general', 'app_name')} pending={saving} onChange={handleChange} />
              <SettingRow label="Default appearance" settingKey="general.default_theme" value={getVal('general', 'default_theme')} type="select" options={['dark', 'light']} pending={saving} onChange={handleChange} />
              <SettingRow label="Timezone" settingKey="general.timezone" value={getVal('general', 'timezone')} pending={saving} onChange={handleChange} />
              <SettingRow label="Date format" settingKey="general.date_format" value={getVal('general', 'date_format')} type="select" options={['YYYY-MM-DD HH:mm:ss', 'MM/DD/YYYY HH:mm:ss', 'DD/MM/YYYY HH:mm:ss', 'locale']} pending={saving} onChange={handleChange} />
              <p className="text-[10px] text-[var(--color-text-muted)]">Timezone accepts an IANA name; the default is Asia/Kolkata (IST). Timestamps remain stored as UTC instants and are converted for display.</p>
            </div>
          </Panel>
        </div>
      )}

      {/* Monitoring */}
      {activeTab === 'monitoring' && (
        <div className="space-y-3">
          <Panel title="Collection intervals" subtitle="All values in seconds">
            <div className="space-y-2">
              <SettingRow label="Heartbeat interval" settingKey="monitoring.heartbeat_interval" value={getVal('monitoring', 'heartbeat_interval')} type="number" unit="s" pending={saving} onChange={handleChange} />
              <SettingRow label="Metric collection" settingKey="monitoring.metric_interval" value={getVal('monitoring', 'metric_interval')} type="number" unit="s" pending={saving} onChange={handleChange} />
              <SettingRow label="Process collection" settingKey="monitoring.process_interval" value={getVal('monitoring', 'process_interval')} type="number" unit="s" pending={saving} onChange={handleChange} />
              <SettingRow label="Probe interval" settingKey="monitoring.probe_interval" value={getVal('monitoring', 'probe_interval')} type="number" unit="s" pending={saving} onChange={handleChange} />
            </div>
          </Panel>
          <Panel title="Host status thresholds">
            <div className="space-y-2">
              <SettingRow label="Stale threshold" settingKey="monitoring.stale_threshold" value={getVal('monitoring', 'stale_threshold')} type="number" unit="s" pending={saving} onChange={handleChange} />
              <SettingRow label="Offline threshold" settingKey="monitoring.offline_threshold" value={getVal('monitoring', 'offline_threshold')} type="number" unit="s" pending={saving} onChange={handleChange} />
            </div>
          </Panel>
          <Panel title="Data retention">
            <div className="space-y-2">
              <SettingRow label="Raw metrics retention" settingKey="monitoring.retention_raw_days" value={getVal('monitoring', 'retention_raw_days')} type="number" unit="days" pending={saving} onChange={handleChange} />
              <SettingRow label="1-minute aggregates" settingKey="monitoring.retention_1m_days" value={getVal('monitoring', 'retention_1m_days')} type="number" unit="days" pending={saving} onChange={handleChange} />
              <SettingRow label="1-hour aggregates" settingKey="monitoring.retention_1h_days" value={getVal('monitoring', 'retention_1h_days')} type="number" unit="days" pending={saving} onChange={handleChange} />
            </div>
          </Panel>
          <p className="px-1 text-[10px] text-[var(--color-text-muted)]">These monitoring and retention values are persisted as central policy. Current agents do not report or consume a centrally pushed collection schedule, so changing them does not alter an agent's runtime intervals.</p>
        </div>
      )}

      {/* Alerting */}
      {activeTab === 'alerting' && (
        <div className="space-y-3">
          <Panel title="Alert evaluation">
            <div className="space-y-2">
              <SettingRow label="Default rules enabled" settingKey="alerting.default_enabled" value={getVal('alerting', 'default_enabled')} type="boolean" pending={saving} onChange={handleChange} />
              <SettingRow label="Evaluation window" settingKey="alerting.eval_window_seconds" value={getVal('alerting', 'eval_window_seconds')} type="number" unit="s" pending={saving} onChange={handleChange} />
              <SettingRow label="Grace period" settingKey="alerting.grace_period_seconds" value={getVal('alerting', 'grace_period_seconds')} type="number" unit="s" pending={saving} onChange={handleChange} />
              <SettingRow label="Default silence duration" settingKey="alerting.silence_default_minutes" value={getVal('alerting', 'silence_default_minutes')} type="number" unit="minutes" pending={saving} onChange={handleChange} />
            </div>
          </Panel>
          <Panel title="Default thresholds — CPU">
            <div className="space-y-2">
              <SettingRow label="Warning threshold" settingKey="alerting.cpu_warn_threshold" value={getVal('alerting', 'cpu_warn_threshold')} type="number" unit="%" pending={saving} onChange={handleChange} />
              <SettingRow label="Critical threshold" settingKey="alerting.cpu_critical_threshold" value={getVal('alerting', 'cpu_critical_threshold')} type="number" unit="%" pending={saving} onChange={handleChange} />
            </div>
          </Panel>
          <Panel title="Default thresholds — Memory">
            <div className="space-y-2">
              <SettingRow label="Warning threshold" settingKey="alerting.mem_warn_threshold" value={getVal('alerting', 'mem_warn_threshold')} type="number" unit="%" pending={saving} onChange={handleChange} />
              <SettingRow label="Critical threshold" settingKey="alerting.mem_critical_threshold" value={getVal('alerting', 'mem_critical_threshold')} type="number" unit="%" pending={saving} onChange={handleChange} />
            </div>
          </Panel>
          <Panel title="Default thresholds — Disk">
            <div className="space-y-2">
              <SettingRow label="Warning threshold" settingKey="alerting.disk_warn_threshold" value={getVal('alerting', 'disk_warn_threshold')} type="number" unit="%" pending={saving} onChange={handleChange} />
              <SettingRow label="Critical threshold" settingKey="alerting.disk_critical_threshold" value={getVal('alerting', 'disk_critical_threshold')} type="number" unit="%" pending={saving} onChange={handleChange} />
            </div>
          </Panel>
          <p className="px-1 text-[10px] text-[var(--color-text-muted)]">The alert silence duration is used by the alert detail action. Threshold, evaluation and enablement values are saved as defaults; they do not overwrite existing alert rules.</p>
        </div>
      )}

      {/* Notifications */}
      {activeTab === 'notifications' && (
        <div className="space-y-3">
          <Panel title="Notification preferences" subtitle="Delivery channels are tested below; preferences are stored for future rule-based delivery.">
            <div className="space-y-2">
              <SettingRow label="In-app notifications" settingKey="notifications.in_app_enabled" value={getVal('notifications', 'in_app_enabled')} type="boolean" pending={saving} onChange={handleChange} />
              <SettingRow label="Email notifications" settingKey="notifications.email_enabled" value={getVal('notifications', 'email_enabled')} type="boolean" pending={saving} onChange={handleChange} />
              <SettingRow label="Webhook notifications" settingKey="notifications.webhook_enabled" value={getVal('notifications', 'webhook_enabled')} type="boolean" pending={saving} onChange={handleChange} />
            </div>
          </Panel>
          <Panel title="Notification channels" subtitle="Secrets are stored server-side and never returned to the browser.">
            <div className="mb-3 flex items-center justify-between gap-3">
              <p className="text-[10px] text-[var(--color-text-muted)]">Webhook tests send an HTTP request, email tests send via SMTP, and in-app tests create an event.</p>
              <button
                onClick={() => { setChannelError(null); setChannelEditor('new'); }}
                disabled={channelSaving || channelEditor !== null}
                className="inline-flex shrink-0 items-center gap-1 rounded-md bg-[var(--color-accent)] px-3 py-1.5 text-xs text-white disabled:opacity-50"
              >
                <Plus className="h-3 w-3" />Add channel
              </button>
            </div>
            {channelError && <p role="alert" className="mb-3 text-xs text-[var(--color-critical)]">{channelError}</p>}
            {channels.length === 0 ? (
              <EmptyState title="No channels configured" description="Add a webhook, SMTP email, or in-app event channel to enable real delivery tests." />
            ) : (
              <div className="space-y-2">
                {channels.map(channel => (
                  <div key={channel.id} className="rounded-md border border-[var(--color-border)] p-4">
                    <div className="flex items-center justify-between gap-4">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-semibold">{channel.name}</span>
                          <span className="rounded-full bg-[var(--color-accent-bg)] px-2 py-0.5 text-[10px] text-[var(--color-accent)]">{channel.channel_type}</span>
                          <span className={`rounded-full px-2 py-0.5 text-[10px] ${channel.enabled ? 'bg-[var(--color-success-bg)] text-[var(--color-success)]' : 'bg-[var(--color-border)] text-[var(--color-text-muted)]'}`}>
                            {channel.enabled ? 'enabled' : 'disabled'}
                          </span>
                        </div>
                        {channel.last_test_at && (
                          <p className="mt-1 text-[10px] text-[var(--color-text-muted)]">
                            Last test: {formatTimestamp(channel.last_test_at)} —{' '}
                            <span className={channel.last_test_result === 'success' ? 'text-[var(--color-success)]' : 'text-[var(--color-critical)]'}>
                              {channel.last_test_result}
                            </span>
                            {channel.last_test_error && <span> ({channel.last_test_error})</span>}
                          </p>
                        )}
                      </div>
                      <div className="flex flex-wrap items-center justify-end gap-1">
                        <button
                          onClick={() => { setChannelError(null); setChannelEditor(channel.id); }}
                          disabled={channelSaving || channelEditor !== null}
                          className="rounded-md border border-[var(--color-border)] px-3 py-1 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)] disabled:opacity-50"
                        >
                          Edit
                        </button>
                        <button
                          onClick={() => void handleToggleChannel(channel)}
                          disabled={channelSaving || testingChannel === channel.id}
                          className="rounded-md border border-[var(--color-border)] px-3 py-1 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)] disabled:opacity-50"
                        >
                          {channel.enabled ? 'Disable' : 'Enable'}
                        </button>
                        <button
                          onClick={() => void handleTestChannel(channel.id)}
                          disabled={testingChannel === channel.id}
                          className="rounded-md border border-[var(--color-border)] px-3 py-1 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)] disabled:opacity-50"
                        >
                          {testingChannel === channel.id ? 'Testing…' : 'Test'}
                        </button>
                        {testResult[channel.id] && (
                          <span className={`text-[10px] ${testResult[channel.id].result === 'success' ? 'text-[var(--color-success)]' : 'text-[var(--color-critical)]'}`}>
                            {testResult[channel.id].result}{testResult[channel.id].error ? ` — ${testResult[channel.id].error}` : ''}
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="mt-3">
                      <p className="mb-1 text-[10px] text-[var(--color-text-muted)]">Configuration (secrets masked)</p>
                      <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-[10px]">
                        {Object.entries(channel.config).map(([k, v]) => (
                          <div key={k} className="flex gap-2">
                            <dt className="text-[var(--color-text-muted)]">{k}:</dt>
                            <dd className="font-mono">{v === null || v === undefined ? '—' : String(v)}</dd>
                          </div>
                        ))}
                      </dl>
                    </div>
                    {channelEditor === channel.id && (
                      <div className="mt-3">
                        <ChannelEditor
                          initial={channel}
                          saving={channelSaving}
                          onSave={value => void handleSaveChannel(value)}
                          onCancel={() => setChannelEditor(null)}
                        />
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
            {channelEditor === 'new' && (
              <div className="mt-3">
                <ChannelEditor
                  saving={channelSaving}
                  onSave={value => void handleSaveChannel(value)}
                  onCancel={() => setChannelEditor(null)}
                />
              </div>
            )}
          </Panel>
        </div>
      )}

      {/* Agent management */}
      {activeTab === 'agents' && (
        <Panel title="Registered agents" subtitle="Agents are hosts that have enrolled and are sending telemetry.">
          {agents.length === 0 ? (
            <EmptyState title="No agents registered" description="Agents enroll via the enrollment token system." />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[980px] text-left text-xs">
                <thead className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]">
                  <tr>
                    <th className="px-3 py-3">HOST</th>
                    <th className="px-3 py-3">STATUS</th>
                    <th className="px-3 py-3">OS</th>
                    <th className="px-3 py-3">AGENT VERSION</th>
                    <th className="px-3 py-3">LAST SEEN</th>
                    <th className="px-3 py-3">OBSERVED METRICS</th>
                    <th className="px-3 py-3">POLICY STATUS</th>
                  </tr>
                </thead>
                <tbody>
                  {agents.map(agent => (
                    <tr key={String(agent.host_id)} className="border-b border-[var(--color-border)]/70">
                      <td className="px-3 py-3">
                        <div className="font-medium">{String(agent.hostname ?? agent.host_id)}</div>
                        <div className="font-mono text-[10px] text-[var(--color-text-muted)]">{String(agent.host_id)}</div>
                      </td>
                      <td className="px-3 py-3">
                        <span className={`rounded-full px-2 py-0.5 text-[10px] ${
                          agent.status === 'online' ? 'bg-[var(--color-success-bg)] text-[var(--color-success)]' :
                          agent.status === 'stale' ? 'bg-[var(--color-warning-bg)] text-[var(--color-warning)]' :
                          'bg-[var(--color-critical-bg)] text-[var(--color-critical)]'
                        }`}>{String(agent.status)}</span>
                      </td>
                      <td className="px-3 py-3 text-[var(--color-text-secondary)]">
                        {agent.os_name ? `${agent.os_name} ${agent.os_version ?? ''}`.trim() : '—'}
                      </td>
                      <td className="px-3 py-3 text-[var(--color-text-muted)]">
                        {agent.agent_version ? String(agent.agent_version) : 'Not reported'}
                      </td>
                      <td className="px-3 py-3 text-[var(--color-text-secondary)]">
                        {agent.last_seen ? formatTimestamp(Number(agent.last_seen)) : '—'}
                      </td>
                      <td className="px-3 py-3 font-mono text-[10px]">
                        {Array.isArray(agent.observed_metric_types) && agent.observed_metric_types.length
                          ? agent.observed_metric_types.map(String).join(', ')
                          : 'No recent metric types observed'}
                      </td>
                      <td className="px-3 py-3 text-[10px] text-[var(--color-text-muted)]">
                        {String(agent.configuration_status ?? 'Not reported')}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="mt-3 text-[10px] text-[var(--color-text-muted)]">Observed metric types come from telemetry received during the active window. Agent version and policy synchronization are not currently reported by the agent protocol.</p>
        </Panel>
      )}

      {/* Access and security */}
      {activeTab === 'security' && (
        <div className="space-y-3">
          <Panel title="Authentication and sessions" subtitle="Effective server authentication behavior; credentials are not exposed here.">
            {security ? (
              <dl className="grid gap-3 text-xs md:grid-cols-2">
                <div><dt className="text-[var(--color-text-muted)]">Authentication</dt><dd className="mt-1">{security.authentication_mode}</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">Active sessions</dt><dd className="mt-1 font-mono">{security.active_sessions}</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">Session lifetime</dt><dd className="mt-1 font-mono">{Math.floor(security.session_ttl_seconds / 60)} minutes</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">Role-based authorization</dt><dd className="mt-1">{security.role_based_authorization_enforced ? 'Enforced' : 'Not enforced by current shared-token login flow'}</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">Stored user roles</dt><dd className="mt-1">{Object.entries(security.stored_operator_roles).map(([role, count]) => `${role}: ${count}`).join(', ') || 'No user role records'}</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">Remote actions</dt><dd className="mt-1">{security.remote_actions_enabled ? 'Enabled' : 'Disabled'}</dd></div>
              </dl>
            ) : <p className="text-xs text-[var(--color-critical)]">Security status is unavailable: {securityError ?? 'no security capability response was returned'}</p>}
          </Panel>
          <p className="px-1 text-[10px] text-[var(--color-text-muted)]">Roles may be present in the database, but the current dashboard authentication flow uses a shared token and does not enforce per-role permissions. No remote execution or process termination controls are enabled.</p>
        </div>
      )}

      {/* Data management */}
      {activeTab === 'data' && (
        <div className="space-y-3">
          <Panel title="Database information" subtitle="Read-only diagnostic information about the NetPulse database.">
            {databaseError && <div className="mb-3"><ErrorState message={databaseError} onRetry={() => void refreshDb()} /></div>}
            {dbInfo ? (
              <dl className="grid grid-cols-1 gap-y-3 text-xs md:grid-cols-2">
                <div><dt className="text-[var(--color-text-muted)]">Database path</dt><dd className="font-mono mt-1 break-all">{dbInfo.db_path}</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">Size</dt><dd className="font-mono mt-1">{(dbInfo.db_size_bytes / (1024 * 1024)).toFixed(2)} MB</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">Schema version</dt><dd className="font-mono mt-1">v{dbInfo.schema_version}</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">WAL mode</dt><dd className="mt-1">{dbInfo.wal_mode ? 'Enabled' : 'Disabled'}</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">SQLite quick check</dt><dd className={`mt-1 ${dbInfo.health_status === 'healthy' ? 'text-[var(--color-success)]' : dbInfo.health_status === 'failure' ? 'text-[var(--color-critical)]' : 'text-[var(--color-text-muted)]'}`}>{dbInfo.health_status ? `${dbInfo.health_status}: ${dbInfo.health_details ?? ''}` : 'Not reported'}</dd></div>
                <div><dt className="text-[var(--color-text-muted)]">Backup status</dt><dd className="mt-1">{dbInfo.backup_status === 'not_configured' ? 'No application-managed backup is configured' : dbInfo.backup_status ?? 'Not reported'}</dd></div>
              </dl>
            ) : (
              <p className="text-xs text-[var(--color-text-secondary)]">Loading database info…</p>
            )}
          </Panel>
          {dbInfo && (
            <Panel title="Table row counts" subtitle="Current record counts per table.">
              <div className="grid grid-cols-2 gap-2 md:grid-cols-3 lg:grid-cols-4">
                {Object.entries(dbInfo.table_counts).map(([tbl, count]) => (
                  <div key={tbl} className="rounded-md border border-[var(--color-border)] p-3">
                    <div className="text-[10px] text-[var(--color-text-muted)]">{tbl}</div>
                    <div className="mt-1 font-mono text-lg font-semibold">{count === -1 ? '—' : count.toLocaleString()}</div>
                  </div>
                ))}
              </div>
            </Panel>
          )}
          <Panel title="Architecture">
            <dl className="space-y-2 text-xs">
              {[['Dashboard', 'React · TypeScript · Vite'], ['API', 'FastAPI · REST · V2'], ['Storage', 'SQLite · WAL'], ['Deployment', 'Local-first']].map(([k, v]) => (
                <div key={k} className="flex justify-between gap-4">
                  <dt className="text-[var(--color-text-muted)]">{k}</dt>
                  <dd>{v}</dd>
                </div>
              ))}
            </dl>
          </Panel>
        </div>
      )}
    </div>
  );
}
