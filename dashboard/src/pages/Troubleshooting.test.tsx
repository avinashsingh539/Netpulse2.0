import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import Troubleshooting from './Troubleshooting';

const api = vi.hoisted(() => ({
  listHosts: vi.fn(),
  listDiagnosticRuns: vi.fn(),
  listRunbooks: vi.fn(),
  createDiagnosticRun: vi.fn(),
  getDiagnosticRun: vi.fn(),
}));

vi.mock('../data/api/client', () => ({ liveDataSource: api }));

describe('Troubleshooting diagnostics', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listHosts.mockResolvedValue([{ host_id: 'host-1', hostname: 'workstation' }]);
    api.listDiagnosticRuns.mockResolvedValue([]);
    api.listRunbooks.mockResolvedValue([{
      id: 'rb-internet-unavailable',
      title: 'Internet Unavailable',
      description: 'Host cannot reach the internet.',
      symptoms: ['Internet connectivity probe failing'],
      required_checks: ['net.gateway_reach', 'net.dns_resolution', 'net.internet'],
      steps: ['1. Verify the default gateway.'],
      expected_outputs: ['Gateway target and interface from the latest agent probe.'],
      decision_rules: ['gateway_fail → Fix local network first'],
      remediation: 'Correct the affected configuration after review.',
      warnings: ['Do not disable firewall rules without change approval.'],
    }]);
    api.createDiagnosticRun.mockResolvedValue({
      id: 'run-1',
      host_id: 'host-1',
      category: 'network',
      status: 'pending',
      started_at: 100,
      completed_at: null,
      operator: null,
    });
    api.getDiagnosticRun.mockResolvedValue({
      id: 'run-1',
      host_id: 'host-1',
      hostname: 'workstation',
      category: 'network',
      status: 'completed',
      started_at: 100,
      completed_at: 200,
      operator: null,
      results: [{
        id: 1,
        run_id: 'run-1',
        host_id: 'host-1',
        check_id: 'net.dns_resolution',
        check_type: 'network',
        check_name: 'DNS resolution',
        status: 'failure',
        started_at: 110,
        completed_at: 120,
        duration_ms: 10,
        result_value: 0,
        result_unit: 'percent',
        evidence: {
          query_name: 'example.com',
          resolver_address_status: 'not_reported_by_agent',
          latest_failure_type: 'temporary_failure',
        },
        explanation: 'The system resolver failed to resolve example.com.',
        recommendation: 'Inspect the configured DNS resolver and repeat the query.',
        error_detail: 'temporary_failure',
      }],
    });
  });

  it('uses the returned run ID to poll and show failed-check evidence and recommendations', async () => {
    render(<Troubleshooting />);

    await screen.findByRole('button', { name: 'Run diagnostics' });
    fireEvent.click(screen.getByRole('button', { name: 'Network only' }));
    fireEvent.click(screen.getByRole('button', { name: 'Run diagnostics' }));

    expect(await screen.findByText('Diagnostic run — network')).toBeInTheDocument();
    expect(await screen.findByText('DNS resolution')).toBeInTheDocument();
    expect(api.createDiagnosticRun).toHaveBeenCalledWith('host-1', 'network');
    await waitFor(() => expect(api.getDiagnosticRun).toHaveBeenCalledWith('run-1'));

    fireEvent.click(screen.getByText('DNS resolution'));
    expect(await screen.findByText('Inspect the configured DNS resolver and repeat the query.')).toBeInTheDocument();
    expect((await screen.findAllByText(/temporary_failure/)).length).toBeGreaterThan(0);
    expect(screen.getByText(/not_reported_by_agent/)).toBeInTheDocument();
  });

  it('shows required checks and expected outputs in runbooks', async () => {
    render(<Troubleshooting />);

    fireEvent.click(await screen.findByRole('button', { name: 'Internet Unavailable' }));

    expect(await screen.findByText('Required checks')).toBeInTheDocument();
    expect(screen.getByText('net.gateway_reach')).toBeInTheDocument();
    expect(screen.getByText('Expected outputs')).toBeInTheDocument();
    expect(screen.getByText('Gateway target and interface from the latest agent probe.')).toBeInTheDocument();
  });
});
