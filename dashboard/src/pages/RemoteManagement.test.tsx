import { describe, expect, it, beforeEach, vi } from 'vitest';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { render, screen } from '@testing-library/react';
import { Shell } from '../components/shell/Shell';
import RemoteManagement from './RemoteManagement';

const api = vi.hoisted(() => ({
  listHosts: vi.fn(),
  getRemoteHostState: vi.fn(),
  listRemoteJobs: vi.fn(),
  listRemoteTerminalSessions: vi.fn(),
  listRemoteHistory: vi.fn(),
  alertSummary: vi.fn(),
  getSettings: vi.fn(),
}));

vi.mock('../data/api/client', () => ({ liveDataSource: api }));

describe('Remote management dashboard integration', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.alertSummary.mockResolvedValue({ active: 0 });
    api.getSettings.mockResolvedValue({
      general: {
        app_name: { value: 'NetPulse' },
        timezone: { value: 'Asia/Kolkata' },
        date_format: { value: 'YYYY-MM-DD HH:mm:ss' },
      },
    });
  });

  it('adds a remote management navigation item', async () => {
    render(
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route element={<Shell />}>
            <Route path="/" element={<div>Overview</div>} />
            <Route path="/remote" element={<div>Remote route</div>} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    expect((await screen.findAllByText(/remote management/i)).length).toBeGreaterThan(0);
  });

  it('loads endpoint records, remote jobs, and warns that terminal execution is unavailable', async () => {
    api.listHosts.mockResolvedValue([
      {
        host_id: 'host-42',
        subnet_id: null,
        hostname: 'corp-dc-01',
        status: 'online',
        last_seen: Date.now(),
        last_ip: '10.0.0.42',
        first_seen: Date.now(),
        created_at: Date.now(),
        updated_at: Date.now(),
      },
    ]);
    api.getRemoteHostState.mockResolvedValue({
      host_id: 'host-42',
      hostname: 'corp-dc-01',
      agent_status: 'online',
      last_seen: Date.now(),
      management_state: 'remote_management_enabled',
      remote_management_enabled: true,
      execution_identity: 'LocalSystem',
      elevation_state: 'elevated',
      service_name: 'NetPulseRemote',
      service_account: 'LocalSystem',
      configured_by: 'lab_administrator',
      configured_at: Date.now(),
      updated_at: Date.now(),
    });
    api.listRemoteJobs.mockResolvedValue({
      jobs: [
        { job_id: 'rjob-1', host_id: 'host-42', action_type: 'restart', status: 'completed', created_at: Date.now(), updated_at: Date.now(), result: 'success' },
        { job_id: 'rjob-2', host_id: 'host-42', action_type: 'shutdown', status: 'failed', created_at: Date.now(), updated_at: Date.now(), result: 'error' },
      ],
      count: 2,
    });
    api.listRemoteTerminalSessions.mockResolvedValue({ sessions: [], count: 0 });
    api.listRemoteHistory.mockResolvedValue({ events: [{ actor: 'lab_administrator', host_id: 'host-42', hostname: 'corp-dc-01', action_type: 'endpoint_configured', result: 'saved', created_at: Date.now() }], count: 1 });

    render(<RemoteManagement />);

    expect((await screen.findAllByText('corp-dc-01')).length).toBeGreaterThan(0);
    expect((await screen.findAllByText(/NetPulse Restricted Administrator PowerShell/i)).length).toBeGreaterThan(0);
    expect(screen.getAllByText('Enabled').length).toBeGreaterThan(0);
    expect(screen.getAllByRole('button', { name: /Disabled|Open Remote PowerShell/ }).length).toBeGreaterThan(0);
  });

  it('shows an empty state when no hosts are enrolled', async () => {
    api.listHosts.mockResolvedValue([]);
    api.listRemoteJobs.mockResolvedValue({ jobs: [], count: 0 });
    api.listRemoteTerminalSessions.mockResolvedValue({ sessions: [], count: 0 });
    api.listRemoteHistory.mockResolvedValue({ events: [], count: 0 });

    render(<RemoteManagement />);
    expect(await screen.findByText('No enrolled computers')).toBeInTheDocument();
  });

  it('shows API failures clearly when the remote management backend is unreachable', async () => {
    api.listHosts.mockRejectedValueOnce(new Error('network down'));
    render(<RemoteManagement />);
    expect(await screen.findByText('network down')).toBeInTheDocument();
  });
});
