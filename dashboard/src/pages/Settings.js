import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useCallback, useEffect, useState } from 'react';
import { Bell, Database, Monitor, Plus, Save, Server, Settings as SettingsIcon, Shield, X } from 'lucide-react';
import { liveDataSource } from '../data/api/client';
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
];
// ── Setting row ────────────────────────────────────────────────────────────────
function SettingRow({ label, settingKey, value, type = 'text', options, unit, pending, onChange, }) {
    const displayValue = type === 'boolean'
        ? (value === true || value === 'true')
        : (value !== null && value !== undefined ? String(value) : '');
    return (_jsxs("div", { className: "flex items-center justify-between gap-4 rounded-md border border-[var(--color-border)] px-4 py-3", children: [_jsxs("div", { className: "min-w-0", children: [_jsx("p", { className: "text-xs font-medium", children: label }), _jsx("p", { className: "mt-0.5 text-[10px] font-mono text-[var(--color-text-muted)]", children: settingKey })] }), _jsx("div", { className: "flex shrink-0 items-center gap-2", children: type === 'boolean' ? (_jsx("button", { onClick: () => onChange(settingKey, !displayValue), disabled: pending, "aria-label": `Toggle ${label}`, className: `relative inline-flex h-5 w-9 items-center rounded-full transition-colors ${displayValue ? 'bg-[var(--color-accent)]' : 'bg-[var(--color-border)]'} disabled:opacity-50`, children: _jsx("span", { className: `inline-block h-3.5 w-3.5 rounded-full bg-white shadow transition-transform ${displayValue ? 'translate-x-4' : 'translate-x-0.5'}` }) })) : type === 'select' ? (_jsx("select", { value: String(displayValue), disabled: pending, "aria-label": label, onChange: e => onChange(settingKey, e.target.value), className: "w-48 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-2 py-1 text-xs", children: options?.map(option => _jsx("option", { value: option, children: option }, option)) })) : type === 'number' ? (_jsxs("div", { className: "flex items-center gap-1", children: [_jsx("input", { type: "number", value: displayValue, disabled: pending, "aria-label": label, onChange: e => onChange(settingKey, Number(e.target.value)), className: "w-20 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-2 py-1 text-right text-xs font-mono" }), unit && _jsx("span", { className: "text-xs text-[var(--color-text-muted)]", children: unit })] })) : (_jsx("input", { type: "text", value: displayValue, disabled: pending, "aria-label": label, onChange: e => onChange(settingKey, e.target.value), className: "w-40 rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-2 py-1 text-xs" })) })] }));
}
const CHANNEL_FIELDS = {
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
function ChannelEditor({ initial, saving, onSave, onCancel, }) {
    const [channelType, setChannelType] = useState(initial?.channel_type ?? 'webhook');
    const [name, setName] = useState(initial?.name ?? '');
    const [config, setConfig] = useState(() => {
        if (!initial)
            return { use_tls: true };
        const values = {};
        for (const [key, value] of Object.entries(initial?.config ?? {})) {
            if (typeof value === 'boolean' || (value !== null && !String(value).includes('configured'))) {
                values[key] = typeof value === 'boolean' ? value : String(value);
            }
        }
        return values;
    });
    const submit = (event) => {
        event.preventDefault();
        const submitted = {};
        for (const field of CHANNEL_FIELDS[channelType]) {
            const value = config[field.key];
            if (field.boolean)
                submitted[field.key] = value === true;
            else if (typeof value === 'string' && value.trim()) {
                submitted[field.key] = field.key === 'smtp_port' ? Number(value) : value.trim();
            }
        }
        onSave({ channel_type: channelType, name: name.trim(), config: submitted });
    };
    const inputClass = 'w-full rounded-md border border-[var(--color-border)] bg-[var(--color-bg)] px-2 py-1.5 text-xs';
    return (_jsxs("form", { onSubmit: submit, className: "space-y-3 rounded-md border border-[var(--color-border)] p-4", children: [_jsxs("div", { className: "grid gap-3 md:grid-cols-2", children: [_jsxs("label", { className: "space-y-1 text-[10px] text-[var(--color-text-secondary)]", children: ["Channel type", _jsxs("select", { value: channelType, disabled: !!initial || saving, onChange: event => {
                                    const next = event.target.value;
                                    setChannelType(next);
                                    setConfig(next === 'email' ? { use_tls: true } : {});
                                }, className: inputClass, children: [_jsx("option", { value: "webhook", children: "Webhook" }), _jsx("option", { value: "email", children: "Email (SMTP)" }), _jsx("option", { value: "in_app", children: "In-app event" })] })] }), _jsxs("label", { className: "space-y-1 text-[10px] text-[var(--color-text-secondary)]", children: ["Channel name", _jsx("input", { required: true, maxLength: 100, value: name, onChange: event => setName(event.target.value), className: inputClass })] }), CHANNEL_FIELDS[channelType].map(field => (_jsxs("label", { className: "space-y-1 text-[10px] text-[var(--color-text-secondary)]", children: [field.label, field.secret && initial && _jsx("span", { className: "ml-1", children: "(leave blank to keep configured value)" }), field.boolean ? (_jsx("input", { type: "checkbox", checked: config[field.key] === true, onChange: event => setConfig(prev => ({ ...prev, [field.key]: event.target.checked })), className: "ml-2 h-3.5 w-3.5" })) : (_jsx("input", { type: field.secret ? 'password' : field.key === 'smtp_port' ? 'number' : 'text', required: !initial && (field.key === 'url' || ['smtp_host', 'from_email', 'to_email'].includes(field.key)), value: String(config[field.key] ?? ''), autoComplete: "new-password", onChange: event => setConfig(prev => ({ ...prev, [field.key]: event.target.value })), className: inputClass }))] }, field.key)))] }), initial && _jsx("p", { className: "text-[10px] text-[var(--color-text-muted)]", children: "Secret values are never returned by the API. Leave a secret field blank to preserve its current value." }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsxs("button", { type: "button", onClick: onCancel, disabled: saving, className: "inline-flex items-center gap-1 rounded-md border border-[var(--color-border)] px-3 py-1.5 text-xs", children: [_jsx(X, { className: "h-3 w-3" }), "Cancel"] }), _jsx("button", { type: "submit", disabled: saving || !name.trim(), className: "rounded-md bg-[var(--color-accent)] px-3 py-1.5 text-xs text-white disabled:opacity-50", children: saving ? 'Saving…' : initial ? 'Update channel' : 'Create channel' })] })] }));
}
// ── Main component ─────────────────────────────────────────────────────────────
export default function SettingsPage() {
    const [activeTab, setActiveTab] = useState('general');
    const [settings, setSettings] = useState({});
    const [pendingUpdates, setPendingUpdates] = useState({});
    const [channels, setChannels] = useState([]);
    const [dbInfo, setDbInfo] = useState(null);
    const [agents, setAgents] = useState([]);
    const [security, setSecurity] = useState(null);
    const [securityError, setSecurityError] = useState(null);
    const [loading, setLoading] = useState(true);
    const [saving, setSaving] = useState(false);
    const [channelSaving, setChannelSaving] = useState(false);
    const [testingChannel, setTestingChannel] = useState(null);
    const [channelEditor, setChannelEditor] = useState(null);
    const [channelError, setChannelError] = useState(null);
    const [databaseError, setDatabaseError] = useState(null);
    const [testResult, setTestResult] = useState({});
    const [error, setError] = useState(null);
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
            }
            catch (cause) {
                setSecurity(null);
                setSecurityError(cause instanceof Error ? cause.message : 'Security capabilities could not be loaded');
            }
            setError(null);
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Failed to load settings');
        }
        finally {
            setLoading(false);
        }
    }, []);
    const refreshDb = useCallback(async () => {
        try {
            const info = await liveDataSource.getDatabaseInfo();
            setDbInfo(info);
            setDatabaseError(null);
        }
        catch (cause) {
            setDatabaseError(cause instanceof Error ? cause.message : 'Failed to load database information');
        }
    }, []);
    useEffect(() => {
        void refresh();
        void refreshDb();
    }, [refresh, refreshDb]);
    const handleChange = useCallback((key, val) => {
        setPendingUpdates(prev => ({ ...prev, [key]: val }));
        // Also update local settings view
        setSettings(prev => {
            const cat = key.split('.')[0];
            const subKey = key.split('.').slice(1).join('.');
            if (!prev[cat])
                return prev;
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
        if (Object.keys(pendingUpdates).length === 0)
            return;
        setSaving(true);
        setSaveSuccess(false);
        try {
            await liveDataSource.updateSettings(pendingUpdates);
            const saved = await liveDataSource.getSettings();
            setSettings(saved);
            const general = saved.general ?? {};
            setAppName(String(general.app_name?.value ?? 'NetPulse'));
            configureDateDisplay(String(general.timezone?.value ?? DEFAULT_DISPLAY_TIMEZONE), String(general.date_format?.value ?? 'YYYY-MM-DD HH:mm:ss'));
            const defaultTheme = general.default_theme?.value;
            if (!useThemeStore.getState().userPreference && (defaultTheme === 'dark' || defaultTheme === 'light')) {
                setTheme(defaultTheme);
            }
            setPendingUpdates({});
            setSaveSuccess(true);
            setTimeout(() => setSaveSuccess(false), 3000);
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Failed to save settings');
        }
        finally {
            setSaving(false);
        }
    }, [pendingUpdates, setAppName, setTheme]);
    const handleSaveChannel = useCallback(async (value) => {
        setChannelSaving(true);
        setChannelError(null);
        try {
            if (channelEditor && channelEditor !== 'new') {
                await liveDataSource.updateNotificationChannel(channelEditor, { name: value.name, config: value.config });
            }
            else {
                await liveDataSource.createNotificationChannel({ ...value, enabled: true });
            }
            setChannels(await liveDataSource.listNotificationChannels());
            setChannelEditor(null);
        }
        catch (cause) {
            setChannelError(cause instanceof Error ? cause.message : 'Failed to save notification channel');
        }
        finally {
            setChannelSaving(false);
        }
    }, [channelEditor]);
    const handleToggleChannel = useCallback(async (channel) => {
        setChannelSaving(true);
        setChannelError(null);
        try {
            await liveDataSource.updateNotificationChannel(channel.id, { enabled: !channel.enabled });
            setChannels(await liveDataSource.listNotificationChannels());
        }
        catch (cause) {
            setChannelError(cause instanceof Error ? cause.message : 'Failed to update notification channel');
        }
        finally {
            setChannelSaving(false);
        }
    }, []);
    const handleTestChannel = useCallback(async (channelId) => {
        setTestingChannel(channelId);
        try {
            const result = await liveDataSource.testNotificationChannel(channelId);
            setTestResult(prev => ({
                ...prev,
                [channelId]: { result: result.result, error: result.error },
            }));
            setChannels(await liveDataSource.listNotificationChannels());
        }
        catch (cause) {
            setTestResult(prev => ({
                ...prev,
                [channelId]: { result: 'failure', error: cause instanceof Error ? cause.message : 'Unknown error' },
            }));
        }
        finally {
            setTestingChannel(null);
        }
    }, []);
    const getVal = (category, subKey) => {
        return settings[category]?.[subKey]?.value;
    };
    const hasPending = Object.keys(pendingUpdates).length > 0;
    if (loading)
        return _jsx(LoadingState, { label: "Loading settings\u2026" });
    return (_jsxs("div", { children: [_jsx(PageHeader, { title: "Settings", description: "Application configuration, monitoring parameters, alerting thresholds, and system information.", action: hasPending ? (_jsxs("button", { onClick: handleSave, disabled: saving, className: "inline-flex items-center gap-2 rounded-md bg-[var(--color-accent)] px-4 py-2 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-50", children: [_jsx(Save, { className: "h-3.5 w-3.5" }), saving ? 'Saving…' : 'Save changes'] })) : saveSuccess ? (_jsx("span", { className: "text-xs text-[var(--color-success)]", children: "\u2713 Saved" })) : undefined }), error && _jsx("div", { className: "mb-4", children: _jsx(ErrorState, { message: error, onRetry: refresh }) }), _jsx("div", { className: "mb-4 flex gap-1 overflow-x-auto border-b border-[var(--color-border)] pb-px", children: TABS.map(tab => (_jsxs("button", { onClick: () => setActiveTab(tab.id), className: `flex shrink-0 items-center gap-1.5 rounded-t-md px-3 py-2 text-xs transition-colors ${activeTab === tab.id
                        ? 'border-b-2 border-[var(--color-accent)] font-semibold text-[var(--color-accent)]'
                        : 'text-[var(--color-text-secondary)] hover:text-[var(--color-text)]'}`, children: [_jsx(tab.icon, { className: "h-3.5 w-3.5" }), tab.label] }, tab.id))) }), activeTab === 'general' && (_jsx("div", { className: "space-y-3", children: _jsx(Panel, { title: "General settings", children: _jsxs("div", { className: "space-y-2", children: [_jsx(SettingRow, { label: "Application name", settingKey: "general.app_name", value: getVal('general', 'app_name'), pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "Default appearance", settingKey: "general.default_theme", value: getVal('general', 'default_theme'), type: "select", options: ['dark', 'light'], pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "Timezone", settingKey: "general.timezone", value: getVal('general', 'timezone'), pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "Date format", settingKey: "general.date_format", value: getVal('general', 'date_format'), type: "select", options: ['YYYY-MM-DD HH:mm:ss', 'MM/DD/YYYY HH:mm:ss', 'DD/MM/YYYY HH:mm:ss', 'locale'], pending: saving, onChange: handleChange }), _jsx("p", { className: "text-[10px] text-[var(--color-text-muted)]", children: "Timezone accepts an IANA name; the default is Asia/Kolkata (IST). Timestamps remain stored as UTC instants and are converted for display." })] }) }) })), activeTab === 'monitoring' && (_jsxs("div", { className: "space-y-3", children: [_jsx(Panel, { title: "Collection intervals", subtitle: "All values in seconds", children: _jsxs("div", { className: "space-y-2", children: [_jsx(SettingRow, { label: "Heartbeat interval", settingKey: "monitoring.heartbeat_interval", value: getVal('monitoring', 'heartbeat_interval'), type: "number", unit: "s", pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "Metric collection", settingKey: "monitoring.metric_interval", value: getVal('monitoring', 'metric_interval'), type: "number", unit: "s", pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "Process collection", settingKey: "monitoring.process_interval", value: getVal('monitoring', 'process_interval'), type: "number", unit: "s", pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "Probe interval", settingKey: "monitoring.probe_interval", value: getVal('monitoring', 'probe_interval'), type: "number", unit: "s", pending: saving, onChange: handleChange })] }) }), _jsx(Panel, { title: "Host status thresholds", children: _jsxs("div", { className: "space-y-2", children: [_jsx(SettingRow, { label: "Stale threshold", settingKey: "monitoring.stale_threshold", value: getVal('monitoring', 'stale_threshold'), type: "number", unit: "s", pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "Offline threshold", settingKey: "monitoring.offline_threshold", value: getVal('monitoring', 'offline_threshold'), type: "number", unit: "s", pending: saving, onChange: handleChange })] }) }), _jsx(Panel, { title: "Data retention", children: _jsxs("div", { className: "space-y-2", children: [_jsx(SettingRow, { label: "Raw metrics retention", settingKey: "monitoring.retention_raw_days", value: getVal('monitoring', 'retention_raw_days'), type: "number", unit: "days", pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "1-minute aggregates", settingKey: "monitoring.retention_1m_days", value: getVal('monitoring', 'retention_1m_days'), type: "number", unit: "days", pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "1-hour aggregates", settingKey: "monitoring.retention_1h_days", value: getVal('monitoring', 'retention_1h_days'), type: "number", unit: "days", pending: saving, onChange: handleChange })] }) }), _jsx("p", { className: "px-1 text-[10px] text-[var(--color-text-muted)]", children: "These monitoring and retention values are persisted as central policy. Current agents do not report or consume a centrally pushed collection schedule, so changing them does not alter an agent's runtime intervals." })] })), activeTab === 'alerting' && (_jsxs("div", { className: "space-y-3", children: [_jsx(Panel, { title: "Alert evaluation", children: _jsxs("div", { className: "space-y-2", children: [_jsx(SettingRow, { label: "Default rules enabled", settingKey: "alerting.default_enabled", value: getVal('alerting', 'default_enabled'), type: "boolean", pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "Evaluation window", settingKey: "alerting.eval_window_seconds", value: getVal('alerting', 'eval_window_seconds'), type: "number", unit: "s", pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "Grace period", settingKey: "alerting.grace_period_seconds", value: getVal('alerting', 'grace_period_seconds'), type: "number", unit: "s", pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "Default silence duration", settingKey: "alerting.silence_default_minutes", value: getVal('alerting', 'silence_default_minutes'), type: "number", unit: "minutes", pending: saving, onChange: handleChange })] }) }), _jsx(Panel, { title: "Default thresholds \u2014 CPU", children: _jsxs("div", { className: "space-y-2", children: [_jsx(SettingRow, { label: "Warning threshold", settingKey: "alerting.cpu_warn_threshold", value: getVal('alerting', 'cpu_warn_threshold'), type: "number", unit: "%", pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "Critical threshold", settingKey: "alerting.cpu_critical_threshold", value: getVal('alerting', 'cpu_critical_threshold'), type: "number", unit: "%", pending: saving, onChange: handleChange })] }) }), _jsx(Panel, { title: "Default thresholds \u2014 Memory", children: _jsxs("div", { className: "space-y-2", children: [_jsx(SettingRow, { label: "Warning threshold", settingKey: "alerting.mem_warn_threshold", value: getVal('alerting', 'mem_warn_threshold'), type: "number", unit: "%", pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "Critical threshold", settingKey: "alerting.mem_critical_threshold", value: getVal('alerting', 'mem_critical_threshold'), type: "number", unit: "%", pending: saving, onChange: handleChange })] }) }), _jsx(Panel, { title: "Default thresholds \u2014 Disk", children: _jsxs("div", { className: "space-y-2", children: [_jsx(SettingRow, { label: "Warning threshold", settingKey: "alerting.disk_warn_threshold", value: getVal('alerting', 'disk_warn_threshold'), type: "number", unit: "%", pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "Critical threshold", settingKey: "alerting.disk_critical_threshold", value: getVal('alerting', 'disk_critical_threshold'), type: "number", unit: "%", pending: saving, onChange: handleChange })] }) }), _jsx("p", { className: "px-1 text-[10px] text-[var(--color-text-muted)]", children: "The alert silence duration is used by the alert detail action. Threshold, evaluation and enablement values are saved as defaults; they do not overwrite existing alert rules." })] })), activeTab === 'notifications' && (_jsxs("div", { className: "space-y-3", children: [_jsx(Panel, { title: "Notification preferences", subtitle: "Delivery channels are tested below; preferences are stored for future rule-based delivery.", children: _jsxs("div", { className: "space-y-2", children: [_jsx(SettingRow, { label: "In-app notifications", settingKey: "notifications.in_app_enabled", value: getVal('notifications', 'in_app_enabled'), type: "boolean", pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "Email notifications", settingKey: "notifications.email_enabled", value: getVal('notifications', 'email_enabled'), type: "boolean", pending: saving, onChange: handleChange }), _jsx(SettingRow, { label: "Webhook notifications", settingKey: "notifications.webhook_enabled", value: getVal('notifications', 'webhook_enabled'), type: "boolean", pending: saving, onChange: handleChange })] }) }), _jsxs(Panel, { title: "Notification channels", subtitle: "Secrets are stored server-side and never returned to the browser.", children: [_jsxs("div", { className: "mb-3 flex items-center justify-between gap-3", children: [_jsx("p", { className: "text-[10px] text-[var(--color-text-muted)]", children: "Webhook tests send an HTTP request, email tests send via SMTP, and in-app tests create an event." }), _jsxs("button", { onClick: () => { setChannelError(null); setChannelEditor('new'); }, disabled: channelSaving || channelEditor !== null, className: "inline-flex shrink-0 items-center gap-1 rounded-md bg-[var(--color-accent)] px-3 py-1.5 text-xs text-white disabled:opacity-50", children: [_jsx(Plus, { className: "h-3 w-3" }), "Add channel"] })] }), channelError && _jsx("p", { role: "alert", className: "mb-3 text-xs text-[var(--color-critical)]", children: channelError }), channels.length === 0 ? (_jsx(EmptyState, { title: "No channels configured", description: "Add a webhook, SMTP email, or in-app event channel to enable real delivery tests." })) : (_jsx("div", { className: "space-y-2", children: channels.map(channel => (_jsxs("div", { className: "rounded-md border border-[var(--color-border)] p-4", children: [_jsxs("div", { className: "flex items-center justify-between gap-4", children: [_jsxs("div", { children: [_jsxs("div", { className: "flex items-center gap-2", children: [_jsx("span", { className: "text-xs font-semibold", children: channel.name }), _jsx("span", { className: "rounded-full bg-[var(--color-accent-bg)] px-2 py-0.5 text-[10px] text-[var(--color-accent)]", children: channel.channel_type }), _jsx("span", { className: `rounded-full px-2 py-0.5 text-[10px] ${channel.enabled ? 'bg-[var(--color-success-bg)] text-[var(--color-success)]' : 'bg-[var(--color-border)] text-[var(--color-text-muted)]'}`, children: channel.enabled ? 'enabled' : 'disabled' })] }), channel.last_test_at && (_jsxs("p", { className: "mt-1 text-[10px] text-[var(--color-text-muted)]", children: ["Last test: ", formatTimestamp(channel.last_test_at), " \u2014", ' ', _jsx("span", { className: channel.last_test_result === 'success' ? 'text-[var(--color-success)]' : 'text-[var(--color-critical)]', children: channel.last_test_result }), channel.last_test_error && _jsxs("span", { children: [" (", channel.last_test_error, ")"] })] }))] }), _jsxs("div", { className: "flex flex-wrap items-center justify-end gap-1", children: [_jsx("button", { onClick: () => { setChannelError(null); setChannelEditor(channel.id); }, disabled: channelSaving || channelEditor !== null, className: "rounded-md border border-[var(--color-border)] px-3 py-1 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)] disabled:opacity-50", children: "Edit" }), _jsx("button", { onClick: () => void handleToggleChannel(channel), disabled: channelSaving || testingChannel === channel.id, className: "rounded-md border border-[var(--color-border)] px-3 py-1 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)] disabled:opacity-50", children: channel.enabled ? 'Disable' : 'Enable' }), _jsx("button", { onClick: () => void handleTestChannel(channel.id), disabled: testingChannel === channel.id, className: "rounded-md border border-[var(--color-border)] px-3 py-1 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)] disabled:opacity-50", children: testingChannel === channel.id ? 'Testing…' : 'Test' }), testResult[channel.id] && (_jsxs("span", { className: `text-[10px] ${testResult[channel.id].result === 'success' ? 'text-[var(--color-success)]' : 'text-[var(--color-critical)]'}`, children: [testResult[channel.id].result, testResult[channel.id].error ? ` — ${testResult[channel.id].error}` : ''] }))] })] }), _jsxs("div", { className: "mt-3", children: [_jsx("p", { className: "mb-1 text-[10px] text-[var(--color-text-muted)]", children: "Configuration (secrets masked)" }), _jsx("dl", { className: "grid grid-cols-2 gap-x-4 gap-y-1 text-[10px]", children: Object.entries(channel.config).map(([k, v]) => (_jsxs("div", { className: "flex gap-2", children: [_jsxs("dt", { className: "text-[var(--color-text-muted)]", children: [k, ":"] }), _jsx("dd", { className: "font-mono", children: v === null || v === undefined ? '—' : String(v) })] }, k))) })] }), channelEditor === channel.id && (_jsx("div", { className: "mt-3", children: _jsx(ChannelEditor, { initial: channel, saving: channelSaving, onSave: value => void handleSaveChannel(value), onCancel: () => setChannelEditor(null) }) }))] }, channel.id))) })), channelEditor === 'new' && (_jsx("div", { className: "mt-3", children: _jsx(ChannelEditor, { saving: channelSaving, onSave: value => void handleSaveChannel(value), onCancel: () => setChannelEditor(null) }) }))] })] })), activeTab === 'agents' && (_jsxs(Panel, { title: "Registered agents", subtitle: "Agents are hosts that have enrolled and are sending telemetry.", children: [agents.length === 0 ? (_jsx(EmptyState, { title: "No agents registered", description: "Agents enroll via the enrollment token system." })) : (_jsx("div", { className: "overflow-x-auto", children: _jsxs("table", { className: "w-full min-w-[980px] text-left text-xs", children: [_jsx("thead", { className: "border-b border-[var(--color-border)] text-[var(--color-text-muted)]", children: _jsxs("tr", { children: [_jsx("th", { className: "px-3 py-3", children: "HOST" }), _jsx("th", { className: "px-3 py-3", children: "STATUS" }), _jsx("th", { className: "px-3 py-3", children: "OS" }), _jsx("th", { className: "px-3 py-3", children: "AGENT VERSION" }), _jsx("th", { className: "px-3 py-3", children: "LAST SEEN" }), _jsx("th", { className: "px-3 py-3", children: "OBSERVED METRICS" }), _jsx("th", { className: "px-3 py-3", children: "POLICY STATUS" })] }) }), _jsx("tbody", { children: agents.map(agent => (_jsxs("tr", { className: "border-b border-[var(--color-border)]/70", children: [_jsxs("td", { className: "px-3 py-3", children: [_jsx("div", { className: "font-medium", children: String(agent.hostname ?? agent.host_id) }), _jsx("div", { className: "font-mono text-[10px] text-[var(--color-text-muted)]", children: String(agent.host_id) })] }), _jsx("td", { className: "px-3 py-3", children: _jsx("span", { className: `rounded-full px-2 py-0.5 text-[10px] ${agent.status === 'online' ? 'bg-[var(--color-success-bg)] text-[var(--color-success)]' :
                                                        agent.status === 'stale' ? 'bg-[var(--color-warning-bg)] text-[var(--color-warning)]' :
                                                            'bg-[var(--color-critical-bg)] text-[var(--color-critical)]'}`, children: String(agent.status) }) }), _jsx("td", { className: "px-3 py-3 text-[var(--color-text-secondary)]", children: agent.os_name ? `${agent.os_name} ${agent.os_version ?? ''}`.trim() : '—' }), _jsx("td", { className: "px-3 py-3 text-[var(--color-text-muted)]", children: agent.agent_version ? String(agent.agent_version) : 'Not reported' }), _jsx("td", { className: "px-3 py-3 text-[var(--color-text-secondary)]", children: agent.last_seen ? formatTimestamp(Number(agent.last_seen)) : '—' }), _jsx("td", { className: "px-3 py-3 font-mono text-[10px]", children: Array.isArray(agent.observed_metric_types) && agent.observed_metric_types.length
                                                    ? agent.observed_metric_types.map(String).join(', ')
                                                    : 'No recent metric types observed' }), _jsx("td", { className: "px-3 py-3 text-[10px] text-[var(--color-text-muted)]", children: String(agent.configuration_status ?? 'Not reported') })] }, String(agent.host_id)))) })] }) })), _jsx("p", { className: "mt-3 text-[10px] text-[var(--color-text-muted)]", children: "Observed metric types come from telemetry received during the active window. Agent version and policy synchronization are not currently reported by the agent protocol." })] })), activeTab === 'security' && (_jsxs("div", { className: "space-y-3", children: [_jsx(Panel, { title: "Authentication and sessions", subtitle: "Effective server authentication behavior; credentials are not exposed here.", children: security ? (_jsxs("dl", { className: "grid gap-3 text-xs md:grid-cols-2", children: [_jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Authentication" }), _jsx("dd", { className: "mt-1", children: security.authentication_mode })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Active sessions" }), _jsx("dd", { className: "mt-1 font-mono", children: security.active_sessions })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Session lifetime" }), _jsxs("dd", { className: "mt-1 font-mono", children: [Math.floor(security.session_ttl_seconds / 60), " minutes"] })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Role-based authorization" }), _jsx("dd", { className: "mt-1", children: security.role_based_authorization_enforced ? 'Enforced' : 'Not enforced by current shared-token login flow' })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Stored user roles" }), _jsx("dd", { className: "mt-1", children: Object.entries(security.stored_operator_roles).map(([role, count]) => `${role}: ${count}`).join(', ') || 'No user role records' })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Remote actions" }), _jsx("dd", { className: "mt-1", children: security.remote_actions_enabled ? 'Enabled' : 'Disabled' })] })] })) : _jsxs("p", { className: "text-xs text-[var(--color-critical)]", children: ["Security status is unavailable: ", securityError ?? 'no security capability response was returned'] }) }), _jsx("p", { className: "px-1 text-[10px] text-[var(--color-text-muted)]", children: "Roles may be present in the database, but the current dashboard authentication flow uses a shared token and does not enforce per-role permissions. No remote execution or process termination controls are enabled." })] })), activeTab === 'data' && (_jsxs("div", { className: "space-y-3", children: [_jsxs(Panel, { title: "Database information", subtitle: "Read-only diagnostic information about the NetPulse database.", children: [databaseError && _jsx("div", { className: "mb-3", children: _jsx(ErrorState, { message: databaseError, onRetry: () => void refreshDb() }) }), dbInfo ? (_jsxs("dl", { className: "grid grid-cols-1 gap-y-3 text-xs md:grid-cols-2", children: [_jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Database path" }), _jsx("dd", { className: "font-mono mt-1 break-all", children: dbInfo.db_path })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Size" }), _jsxs("dd", { className: "font-mono mt-1", children: [(dbInfo.db_size_bytes / (1024 * 1024)).toFixed(2), " MB"] })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Schema version" }), _jsxs("dd", { className: "font-mono mt-1", children: ["v", dbInfo.schema_version] })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "WAL mode" }), _jsx("dd", { className: "mt-1", children: dbInfo.wal_mode ? 'Enabled' : 'Disabled' })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "SQLite quick check" }), _jsx("dd", { className: `mt-1 ${dbInfo.health_status === 'healthy' ? 'text-[var(--color-success)]' : dbInfo.health_status === 'failure' ? 'text-[var(--color-critical)]' : 'text-[var(--color-text-muted)]'}`, children: dbInfo.health_status ? `${dbInfo.health_status}: ${dbInfo.health_details ?? ''}` : 'Not reported' })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Backup status" }), _jsx("dd", { className: "mt-1", children: dbInfo.backup_status === 'not_configured' ? 'No application-managed backup is configured' : dbInfo.backup_status ?? 'Not reported' })] })] })) : (_jsx("p", { className: "text-xs text-[var(--color-text-secondary)]", children: "Loading database info\u2026" }))] }), dbInfo && (_jsx(Panel, { title: "Table row counts", subtitle: "Current record counts per table.", children: _jsx("div", { className: "grid grid-cols-2 gap-2 md:grid-cols-3 lg:grid-cols-4", children: Object.entries(dbInfo.table_counts).map(([tbl, count]) => (_jsxs("div", { className: "rounded-md border border-[var(--color-border)] p-3", children: [_jsx("div", { className: "text-[10px] text-[var(--color-text-muted)]", children: tbl }), _jsx("div", { className: "mt-1 font-mono text-lg font-semibold", children: count === -1 ? '—' : count.toLocaleString() })] }, tbl))) }) })), _jsx(Panel, { title: "Architecture", children: _jsx("dl", { className: "space-y-2 text-xs", children: [['Dashboard', 'React · TypeScript · Vite'], ['API', 'FastAPI · REST · V2'], ['Storage', 'SQLite · WAL'], ['Deployment', 'Local-first']].map(([k, v]) => (_jsxs("div", { className: "flex justify-between gap-4", children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: k }), _jsx("dd", { children: v })] }, k))) }) })] }))] }));
}
