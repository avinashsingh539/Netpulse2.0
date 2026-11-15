import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import SettingsPage from './Settings';

const api = vi.hoisted(() => ({
  getSettings: vi.fn(),
  updateSettings: vi.fn(),
  listNotificationChannels: vi.fn(),
  createNotificationChannel: vi.fn(),
  updateNotificationChannel: vi.fn(),
  testNotificationChannel: vi.fn(),
  listAgents: vi.fn(),
  getSecuritySettings: vi.fn(),
  getDatabaseInfo: vi.fn(),
}));

vi.mock('../data/api/client', () => ({ liveDataSource: api }));

const settings = {
  general: {
    app_name: { value: 'NetPulse' },
    default_theme: { value: 'dark' },
    timezone: { value: 'Asia/Kolkata' },
    date_format: { value: 'YYYY-MM-DD HH:mm:ss' },
  },
  monitoring: {
    heartbeat_interval: { value: 30 },
    metric_interval: { value: 5 },
    process_interval: { value: 60 },
    probe_interval: { value: 10 },
    stale_threshold: { value: 60 },
    offline_threshold: { value: 120 },
    retention_raw_days: { value: 30 },
    retention_1m_days: { value: 90 },
    retention_1h_days: { value: 365 },
  },
  alerting: {
    default_enabled: { value: true },
    eval_window_seconds: { value: 300 },
    grace_period_seconds: { value: 120 },
    silence_default_minutes: { value: 60 },
    cpu_warn_threshold: { value: 80 },
    cpu_critical_threshold: { value: 95 },
    mem_warn_threshold: { value: 80 },
    mem_critical_threshold: { value: 95 },
    disk_warn_threshold: { value: 80 },
    disk_critical_threshold: { value: 90 },
  },
  notifications: {
    in_app_enabled: { value: true },
    email_enabled: { value: false },
    webhook_enabled: { value: false },
  },
};

describe('Settings page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getSettings.mockResolvedValue(settings);
    api.updateSettings.mockResolvedValue({ count: 1, updated: ['alerting.silence_default_minutes'] });
    api.listNotificationChannels.mockResolvedValue([]);
    api.listAgents.mockResolvedValue([]);
    api.getSecuritySettings.mockResolvedValue({
      authentication_mode: 'shared dashboard token with expiring server-side sessions',
      active_sessions: 1,
      session_ttl_seconds: 3600,
      stored_operator_roles: {},
      role_based_authorization_enforced: false,
      remote_actions_enabled: false,
    });
    api.getDatabaseInfo.mockResolvedValue({
      db_path: 'netpulse2.db',
      db_size_bytes: 4096,
      schema_version: 8,
      table_counts: {},
      wal_mode: true,
      health_status: 'healthy',
      health_details: 'ok',
      backup_status: 'not_configured',
    });
  });

  it('saves the configured alert silence default', async () => {
    render(<SettingsPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'Alerting' }));
    fireEvent.change(screen.getByLabelText('Default silence duration'), { target: { value: '30' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));

    await waitFor(() => {
      expect(api.updateSettings).toHaveBeenCalledWith({ 'alerting.silence_default_minutes': 30 });
    });
    expect(await screen.findByText('✓ Saved')).toBeInTheDocument();
  });

  it('creates a real webhook channel without displaying its secret', async () => {
    api.createNotificationChannel.mockResolvedValue({
      id: 'channel-1',
      channel_type: 'webhook',
      name: 'Ops webhook',
      enabled: true,
      config: { url: 'https://example.test/hook', token: '***configured***' },
    });
    render(<SettingsPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'Notifications' }));
    fireEvent.click(screen.getByRole('button', { name: 'Add channel' }));
    fireEvent.change(screen.getByLabelText('Channel name'), { target: { value: 'Ops webhook' } });
    fireEvent.change(screen.getByLabelText('Webhook URL'), { target: { value: 'https://example.test/hook' } });
    fireEvent.change(screen.getByLabelText('Bearer token'), { target: { value: 'not-returned-secret' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create channel' }));

    await waitFor(() => {
      expect(api.createNotificationChannel).toHaveBeenCalledWith({
        channel_type: 'webhook',
        name: 'Ops webhook',
        enabled: true,
        config: { url: 'https://example.test/hook', token: 'not-returned-secret' },
      });
    });
    expect(screen.queryByText('not-returned-secret')).not.toBeInTheDocument();
  });

  it('describes the actual shared-token authorization limitations', async () => {
    render(<SettingsPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'Access & security' }));
    expect(await screen.findByText(/Not enforced by current shared-token login flow/)).toBeInTheDocument();
    expect(screen.getByText('Disabled')).toBeInTheDocument();
  });
});
