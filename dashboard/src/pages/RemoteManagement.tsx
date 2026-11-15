import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Power,
  ServerCog,
  TerminalSquare,
  Wrench,
} from 'lucide-react';
import { liveDataSource } from '../data/api/client';
import type {
  Host, RemoteActionJob, RemoteAuditEvent, RemoteEndpointConfig, RemoteTerminalSession,
} from '../data/types';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge, formatTimestamp } from '../components/ui/PagePrimitives';

const JOB_FILTERS = ['all', 'pending', 'running', 'completed', 'failed', 'cancelled', 'expired'] as const;

function formatManagementState(value?: string | null) {
  if (!value) return 'Not configured';
  const map: Record<string, string> = {
    monitoring_only: 'Monitoring only',
    remote_management_enabled: 'Enabled',
    remote_management_unavailable: 'Unavailable',
    agent_offline: 'Agent offline',
  };
  return map[value] ?? value.replace(/_/g, ' ');
}

function describeExecutionPrivilege(state?: RemoteEndpointConfig | null) {
  if (!state) return 'Not reported';
  const parts = [state.execution_identity, state.elevation_state].filter(Boolean);
  if (parts.length === 0 || (parts.length === 1 && parts[0] === 'unknown')) return 'Not reported';
  return parts.filter(part => part && part !== 'unknown').join(' · ') || 'Not reported';
}

function isRemoteAvailable(state?: RemoteEndpointConfig | null, hostStatus?: string | null) {
  if (hostStatus !== 'online') return false;
  if (!state) return false;
  return state.remote_management_enabled === true && state.management_state === 'remote_management_enabled';
}

export default function RemoteManagement() {
  const [hosts, setHosts] = useState<Host[]>([]);
  const [remoteStates, setRemoteStates] = useState<Record<string, RemoteEndpointConfig>>({});
  const [jobs, setJobs] = useState<RemoteActionJob[]>([]);
  const [sessions, setSessions] = useState<RemoteTerminalSession[]>([]);
  const [auditHistory, setAuditHistory] = useState<RemoteAuditEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedHostId, setSelectedHostId] = useState<string | null>(null);
  const [jobFilter, setJobFilter] = useState<(typeof JOB_FILTERS)[number]>('all');

  // Selected-host action state
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [terminalInput, setTerminalInput] = useState('');
  const [terminalOutput, setTerminalOutput] = useState<string[]>([]);
  const [terminalBusy, setTerminalBusy] = useState(false);
  const [processes, setProcesses] = useState<any[]>([]);
  const [processBusy, setProcessBusy] = useState(false);
  const [services, setServices] = useState<any[]>([]);
  const [serviceBusy, setServiceBusy] = useState(false);
  const [powerBusy, setPowerBusy] = useState(false);

  const loadData = useCallback(async () => {
      let cancelled = false;

      try {
        const [nextHosts, nextJobs, nextSessions, nextHistory] = await Promise.all([
          liveDataSource.listHosts(),
          liveDataSource.listRemoteJobs(),
          liveDataSource.listRemoteTerminalSessions(),
          liveDataSource.listRemoteHistory(),
        ]);

        if (cancelled) return;

        const detailedStates = await Promise.all(
          nextHosts.map(async (host) => {
            try {
              const state = await liveDataSource.getRemoteHostState(host.host_id);
              return [host.host_id, state] as const;
            } catch {
              return [host.host_id, null] as const;
            }
          })
        );

        const nextRemoteStates = Object.fromEntries(
          detailedStates.filter((entry): entry is readonly [string, RemoteEndpointConfig] => !!entry[1])
        );

        setHosts(nextHosts);
        setRemoteStates(nextRemoteStates);
        setJobs(nextJobs.jobs ?? []);
        setSessions(nextSessions.sessions ?? []);
        setAuditHistory(nextHistory.events ?? []);
        setError(null);
        setSelectedHostId(current => current ?? nextHosts[0]?.host_id ?? null);
      } catch (cause) {
        if (!cancelled) {
          const message = cause instanceof Error ? cause.message : 'Failed to load remote management data';
          setError(message);
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }, []);

  useEffect(() => {
    void loadData();
    const id = window.setInterval(() => { void loadData(); }, 15000);
    return () => window.clearInterval(id);
  }, [loadData]);

  const selectedHost = hosts.find(host => host.host_id === selectedHostId) ?? hosts[0] ?? null;
  const selectedState = selectedHost ? remoteStates[selectedHost.host_id] ?? null : null;
  const canManage = isRemoteAvailable(selectedState, selectedHost?.status);

  const handleCreateSession = useCallback(async () => {
    if (!selectedHost) return;
    try {
      const result = await liveDataSource.createJEASession({
        host_id: selectedHost.host_id,
        ttl_seconds: 3600,
        reason: 'Lab administrator remote administration session',
      });
      setActiveSessionId(result.session_id);
      void loadData();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Failed to create JEA session');
    }
  }, [selectedHost, loadData]);

  const handleCloseSession = useCallback(async () => {
    if (!activeSessionId) return;
    try {
      await liveDataSource.closeJEASession(activeSessionId);
      setActiveSessionId(null);
      setTerminalOutput([]);
      void loadData();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Failed to close session');
    }
  }, [activeSessionId, loadData]);

  const handleSendCommand = useCallback(async () => {
    if (!activeSessionId || !terminalInput.trim()) return;
    const command = terminalInput.trim();
    setTerminalBusy(true);
    try {
      setTerminalOutput([...terminalOutput, `> ${command}`]);
      const fnMap: Record<string, string> = {
        'get-computerinfo': 'Get-NetPulseComputerInfo',
        'get-networkinfo': 'Get-NetPulseNetworkInfo',
        'get-osinfo': 'Get-NetPulseOperatingSystemInfo',
        'get-processes': 'Get-NetPulseProcesses',
        'get-services': 'Get-NetPulseServices',
        'get-sessioninfo': 'Get-NetPulseSessionInfo',
      };
      const lower = command.toLowerCase();
      const fn = fnMap[lower] ?? command;
      const result = await liveDataSource.executeJEA({
        host_id: selectedHost!.host_id,
        function: fn as any,
        params: {},
        reason: `Terminal command: ${command}`,
      });
      if (result.success) {
        setTerminalOutput([...terminalOutput, JSON.stringify(result.output, null, 2)]);
      } else {
        setTerminalOutput([...terminalOutput, `Error: ${result.error ?? 'Command rejected by JEA'}`]);
      }
    } catch (cause) {
      setTerminalOutput([...terminalOutput, `Error: ${cause instanceof Error ? cause.message : String(cause)}`]);
    } finally {
      setTerminalBusy(false);
      setTerminalInput('');
    }
  }, [activeSessionId, selectedHost, terminalInput, terminalOutput, loadData]);

  const handleRefreshProcesses = useCallback(async () => {
    if (!selectedHost) return;
    setProcessBusy(true);
    try {
      const result = await liveDataSource.executeJEA({
        host_id: selectedHost.host_id,
        function: 'Get-NetPulseProcesses',
        params: {},
        reason: 'Inspect endpoint processes',
      });
      if (result.success && result.output) {
        setProcesses(Array.isArray(result.output) ? result.output : [result.output]);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Failed to retrieve processes');
    } finally {
      setProcessBusy(false);
    }
  }, [selectedHost]);

  const handleTerminateProcess = useCallback(async (pid: number, name: string, creationTime: string) => {
    if (!selectedHost) return;
    if (!window.confirm(`Terminate process "${name}" (PID ${pid}) on ${selectedHost.hostname}?`)) return;
    setProcessBusy(true);
    try {
      const result = await liveDataSource.executeJEA({
        host_id: selectedHost.host_id,
        function: 'Stop-NetPulseProcess',
        params: { ProcessId: pid, ProcessName: name, CreationTime: creationTime },
        reason: 'Terminate process via JEA',
      });
      if (result.success) {
        setTerminalOutput([...terminalOutput, `Terminated ${name} (PID ${pid})`]);
        await handleRefreshProcesses();
      } else {
        setTerminalOutput([...terminalOutput, `Terminate failed: ${result.error ?? 'Unknown error'}`]);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Failed to terminate process');
    } finally {
      setProcessBusy(false);
    }
  }, [selectedHost, terminalOutput, handleRefreshProcesses]);

  const handleRefreshServices = useCallback(async () => {
    if (!selectedHost) return;
    setServiceBusy(true);
    try {
      const result = await liveDataSource.executeJEA({
        host_id: selectedHost.host_id,
        function: 'Get-NetPulseServices',
        params: {},
        reason: 'Inspect endpoint services',
      });
      if (result.success && result.output) {
        setServices(Array.isArray(result.output) ? result.output : [result.output]);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Failed to retrieve services');
    } finally {
      setServiceBusy(false);
    }
  }, [selectedHost]);

  const handleManageService = useCallback(async (serviceName: string, action: 'start' | 'stop' | 'restart') => {
    if (!selectedHost) return;
    if (!window.confirm(`${action} service "${serviceName}" on ${selectedHost.hostname}?`)) return;
    const fnMap: Record<string, string> = { start: 'Start-NetPulseService', stop: 'Stop-NetPulseService', restart: 'Restart-NetPulseService' };
    setServiceBusy(true);
    try {
      const result = await liveDataSource.executeJEA({
        host_id: selectedHost.host_id,
        function: fnMap[action] as any,
        params: { ServiceName: serviceName },
        reason: `${action} service via JEA`,
      });
      if (result.success) {
        setTerminalOutput([...terminalOutput, `${action} ${serviceName}: success`]);
        await handleRefreshServices();
      } else {
        setTerminalOutput([...terminalOutput, `${action} ${serviceName} failed: ${result.error ?? 'Unknown error'}`]);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : `Failed to ${action} service`);
    } finally {
      setServiceBusy(false);
    }
  }, [selectedHost, terminalOutput, handleRefreshServices]);

  const handlePowerAction = useCallback(async (action: 'restart' | 'shutdown') => {
    if (!selectedHost) return;
    if (!window.confirm(`${action} computer "${selectedHost.hostname}"? A 60-second countdown will be initiated.`)) return;
    setPowerBusy(true);
    try {
      const result = await liveDataSource.executeJEA({
        host_id: selectedHost.host_id,
        function: action === 'restart' ? 'Restart-NetPulseComputer' : 'Shutdown-NetPulseComputer',
        params: {},
        reason: `${action} via JEA`,
      });
      if (result.success) {
        setTerminalOutput([...terminalOutput, `${action} scheduled: ${result.output ? JSON.stringify(result.output) : 'accepted'}`]);
      } else {
        setTerminalOutput([...terminalOutput, `${action} failed: ${result.error ?? 'Unknown error'}`]);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : `Failed to ${action}`);
    } finally {
      setPowerBusy(false);
    }
  }, [selectedHost, terminalOutput]);

  const filteredJobs = useMemo(() => {
    if (jobFilter === 'all') return jobs;
    return jobs.filter(job => job.status === jobFilter);
  }, [jobFilter, jobs]);

  const stats = useMemo(() => {
    const online = hosts.filter(host => host.status === 'online').length;
    const remoteEnabled = Object.values(remoteStates).filter(state => state.management_state === 'remote_management_enabled').length;
    return {
      total: hosts.length,
      online,
      remoteEnabled,
      offline: hosts.filter(host => host.status === 'offline').length,
    };
  }, [hosts, remoteStates]);

  const terminalNotice = 'Remote PowerShell execution via NetPulseAdmin JEA endpoint.';

  return (
    <div className="space-y-6">
      <PageHeader
        title="Remote management"
        description="Authenticated endpoint administration backed by the existing dashboard token and the configured NetPulse V2 API."
      />

      {loading && <LoadingState label="Loading remote-managed hosts…" />}
      {error && <ErrorState message={error} onRetry={() => window.location.reload()} />}

      {!loading && !error && (
        <>
          <div className="grid gap-4 md:grid-cols-4">
            <Panel title="Total hosts" className="!p-4">
              <div className="mt-2 text-2xl font-semibold">{stats.total}</div>
            </Panel>
            <Panel title="Online" className="!p-4">
              <div className="mt-2 text-2xl font-semibold text-[var(--color-success)]">{stats.online}</div>
            </Panel>
            <Panel title="Remote enabled" className="!p-4">
              <div className="mt-2 text-2xl font-semibold text-[var(--color-accent)]">{stats.remoteEnabled}</div>
            </Panel>
            <Panel title="Offline" className="!p-4">
              <div className="mt-2 text-2xl font-semibold text-[var(--color-critical)]">{stats.offline}</div>
            </Panel>
          </div>

          <div className="grid gap-6 xl:grid-cols-[1.5fr_1fr]">
            <Panel title="Enrolled computers" subtitle="Remote management eligibility and endpoint health reported by the backend.">
              {hosts.length === 0 ? (
                <EmptyState title="No enrolled computers" description="Remote endpoint data will appear here once hosts are enrolled and reported to the dashboard." />
              ) : (
                <div className="overflow-x-auto">
                  <table className="min-w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]">
                        <th className="px-2 py-2 font-medium">Hostname</th>
                        <th className="px-2 py-2 font-medium">Agent ID</th>
                        <th className="px-2 py-2 font-medium">IP</th>
                        <th className="px-2 py-2 font-medium">Status</th>
                        <th className="px-2 py-2 font-medium">Remote</th>
                        <th className="px-2 py-2 font-medium">Heartbeat</th>
                        <th className="px-2 py-2 font-medium">Privilege</th>
                        <th className="px-2 py-2 font-medium">Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {hosts.map(host => {
                        const state = remoteStates[host.host_id] ?? null;
                        return (
                          <tr key={host.host_id} className="border-b border-[var(--color-border)] align-top">
                            <td className="px-2 py-2 font-medium">{host.hostname}</td>
                            <td className="px-2 py-2 font-mono text-[11px]">{host.host_id}</td>
                            <td className="px-2 py-2 font-mono text-[11px]">{host.last_ip ?? '—'}</td>
                            <td className="px-2 py-2">
                              <StatusBadge status={host.status ?? 'unknown'} />
                            </td>
                            <td className="px-2 py-2">
                              <StatusBadge status={formatManagementState(state?.management_state)} />
                            </td>
                            <td className="px-2 py-2 font-mono text-[11px]">{host.last_seen ? formatTimestamp(host.last_seen) : 'No heartbeat reported'}</td>
                            <td className="px-2 py-2 text-[11px] text-[var(--color-text-secondary)]">{describeExecutionPrivilege(state)}</td>
                            <td className="px-2 py-2">
                              <button
                                type="button"
                                onClick={() => setSelectedHostId(host.host_id)}
                                className="rounded-md border border-[var(--color-border)] px-2 py-1 text-[11px] hover:bg-[var(--color-hover)]"
                              >
                                Select
                              </button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>

            <Panel title={selectedHost ? `${selectedHost.hostname} details` : 'Endpoint details'} subtitle="Actual backend state for the chosen computer.">
              {selectedHost && selectedState ? (
                <div className="space-y-3 text-sm">
                  <div className="flex items-center justify-between gap-3">
                    <span className="text-[var(--color-text-muted)]">Management state</span>
                    <StatusBadge status={formatManagementState(selectedState.management_state)} />
                  </div>
                  <dl className="space-y-2">
                    <div className="flex justify-between gap-4"><dt className="text-[var(--color-text-muted)]">Agent</dt><dd className="font-mono text-xs">{selectedHost.host_id}</dd></div>
                    <div className="flex justify-between gap-4"><dt className="text-[var(--color-text-muted)]">IP address</dt><dd className="font-mono text-xs">{selectedHost.last_ip ?? '—'}</dd></div>
                    <div className="flex justify-between gap-4"><dt className="text-[var(--color-text-muted)]">Last heartbeat</dt><dd className="font-mono text-xs">{selectedHost.last_seen ? formatTimestamp(selectedHost.last_seen) : 'No heartbeat reported'}</dd></div>
                    <div className="flex justify-between gap-4"><dt className="text-[var(--color-text-muted)]">Executive identity</dt><dd className="text-xs">{selectedState.execution_identity || 'unknown'}</dd></div>
                    <div className="flex justify-between gap-4"><dt className="text-[var(--color-text-muted)]">Elevation</dt><dd className="text-xs">{selectedState.elevation_state || 'unknown'}</dd></div>
                    <div className="flex justify-between gap-4"><dt className="text-[var(--color-text-muted)]">Service</dt><dd className="text-xs">{selectedState.service_name || 'Not reported'}</dd></div>
                    <div className="flex justify-between gap-4"><dt className="text-[var(--color-text-muted)]">Service account</dt><dd className="text-xs">{selectedState.service_account || 'Not reported'}</dd></div>
                  </dl>
                </div>
              ) : (
                <EmptyState title="No endpoint metadata" description="This host has not been configured for remote management yet." />
              )}
            </Panel>
          </div>

          <div className="grid gap-6 xl:grid-cols-2">
            <Panel title="Remote actions" subtitle="Jobs tracked by the backend for the selected management workflow.">
              <div className="mb-3 flex flex-wrap gap-2">
                {JOB_FILTERS.map(filter => (
                  <button
                    key={filter}
                    type="button"
                    onClick={() => setJobFilter(filter)}
                    className={`rounded-md border px-2.5 py-1.5 text-[11px] ${jobFilter === filter ? 'border-[var(--color-accent)] bg-[var(--color-accent-bg)] text-[var(--color-accent)]' : 'border-[var(--color-border)] hover:bg-[var(--color-hover)]'}`}
                  >
                    {filter === 'all' ? 'All' : filter}
                  </button>
                ))}
              </div>

              {filteredJobs.length === 0 ? (
                <EmptyState title="No remote jobs" description="No remote action records matched the selected job status yet." />
              ) : (
                <div className="overflow-x-auto">
                  <table className="min-w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]">
                        <th className="px-2 py-2 font-medium">Job ID</th>
                        <th className="px-2 py-2 font-medium">Target</th>
                        <th className="px-2 py-2 font-medium">Action</th>
                        <th className="px-2 py-2 font-medium">Created</th>
                        <th className="px-2 py-2 font-medium">Status</th>
                        <th className="px-2 py-2 font-medium">Result</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredJobs.map(job => (
                        <tr key={job.job_id} className="border-b border-[var(--color-border)] align-top">
                          <td className="px-2 py-2 font-mono text-[11px]">{job.job_id}</td>
                          <td className="px-2 py-2 text-[11px]">{job.host_id}</td>
                          <td className="px-2 py-2 text-[11px]">{job.action_type}</td>
                          <td className="px-2 py-2 font-mono text-[11px]">{formatTimestamp(job.created_at)}</td>
                          <td className="px-2 py-2"><StatusBadge status={job.status} /></td>
                          <td className="px-2 py-2 text-[11px]">{job.result ?? '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>

            <Panel title="Remote terminal" subtitle="Live terminal execution is not available until an endpoint execution service is present.">
              <div className="mb-3 rounded-md border border-amber-500/40 bg-amber-500/8 p-3 text-sm text-amber-200">
                <div className="flex items-start gap-2">
                  <TerminalSquare className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>{terminalNotice}</span>
                </div>
              </div>
              {sessions.length === 0 ? (
                <EmptyState title="No terminal sessions" description="No tracked remote terminal sessions are currently recorded in the backend." />
              ) : (
                <div className="space-y-2">
                  {sessions.map(session => (
                    <div key={session.session_id} className="rounded-md border border-[var(--color-border)] p-3">
                      <div className="flex items-center justify-between gap-3">
                        <span className="font-medium">{session.session_id}</span>
                        <StatusBadge status={session.status} />
                      </div>
                      <div className="mt-2 text-[11px] text-[var(--color-text-secondary)]">Host: {session.host_id}</div>
                    </div>
                  ))}
                </div>
              )}
            </Panel>
          </div>

          <div className="grid gap-6 xl:grid-cols-2">
            <Panel title="Endpoint controls" subtitle="Availability follows the actual backend and remote agent capabilities.">
              <div className="space-y-3">
                {canManage ? (
                  <div className="space-y-3">
                    <div className="flex items-center gap-2 mb-3">
                      <TerminalSquare className="h-4 w-4" />
                      <span className="font-medium">NetPulse Restricted Administrator PowerShell (JEA)</span>
                    </div>

                    <div className="border border-[var(--color-border)] rounded-md p-2 bg-[var(--color-bg)] max-h-96 overflow-y-auto font-mono text-xs">
                      {terminalOutput.length > 0 ? terminalOutput.map((line, i) => <div key={i} className="whitespace-pre-wrap">{line}</div>) : <div className="text-[var(--color-text-muted)]">No session output. Open a session to begin.</div>}
                    </div>

                    <div className="mt-3 flex gap-2">
                      {activeSessionId ? (
                        <>
                          <input
                            type="text"
                            value={terminalInput}
                            onChange={e => setTerminalInput(e.target.value)}
                            onKeyDown={e => e.key === 'Enter' && void handleSendCommand()}
                            placeholder="Enter an approved JEA command"
                            disabled={terminalBusy}
                            className="flex-1 border border-[var(--color-border)] rounded-md px-2 py-1 text-[11px] bg-[var(--color-surface)]"
                          />
                          <button
                            type="button"
                            onClick={void handleSendCommand}
                            disabled={terminalBusy}
                            className="rounded-md border border-[var(--color-border)] px-3 py-1 text-[11px] hover:bg-[var(--color-hover)] disabled:opacity-60"
                          >
                            Send
                          </button>
                          <button
                            type="button"
                            onClick={void handleCloseSession}
                            className="rounded-md border border-[var(--color-border)] px-3 py-1 text-[11px] hover:bg-[var(--color-hover)]"
                          >
                            Close Session
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          onClick={void handleCreateSession}
                          className="rounded-md border border-[var(--color-border)] px-3 py-1 text-[11px] hover:bg-[var(--color-hover)]"
                        >
                          Open Remote PowerShell
                        </button>
                      )}
                    </div>
                  </div>
                ) : (
                  <div className="text-[11px] text-[var(--color-text-muted)]">
                    Remote management actions are unavailable for this endpoint.
                    <br />
                    State: {selectedState ? formatManagementState(selectedState.management_state) : 'Not configured'} · Host: {selectedHost?.status ?? 'unknown'}
                  </div>
                )}

                <div className="mt-4">
                  <div className="flex items-center gap-2 mb-2">
                    <ServerCog className="h-4 w-4" />
                    <span className="font-medium">Processes</span>
                  </div>
                  <div className="flex gap-2 mb-2">
                    <button
                      type="button"
                      onClick={void handleRefreshProcesses}
                      disabled={processBusy}
                      className="rounded-md border border-[var(--color-border)] px-2.5 py-1 text-[11px] hover:bg-[var(--color-hover)] disabled:opacity-60"
                    >
                      Refresh
                    </button>
                    {processes.length > 0 && (
                      <span className="text-[10px] text-[var(--color-text-muted)]">{processes.length} processes</span>
                    )}
                  </div>
                  <div className="border border-[var(--color-border)] rounded-md overflow-hidden max-h-64 overflow-y-auto">
                    <table className="min-w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]">
                          <th className="px-2 py-1 font-medium">PID</th>
                          <th className="px-2 py-1 font-medium">Name</th>
                          <th className="px-2 py-1 font-medium">CPU</th>
                          <th className="px-2 py-1 font-medium">Memory</th>
                          <th className="px-2 py-1 font-medium">Action</th>
                        </tr>
                      </thead>
                      <tbody>
                        {processes.map((p: any) => (
                          <tr key={p.ProcessId || p.Id} className="border-b border-[var(--color-border)]">
                            <td className="px-2 py-1 font-mono text-[11px]">{p.ProcessId ?? p.Id}</td>
                            <td className="px-2 py-1">{p.Name ?? p.name}</td>
                            <td className="px-2 py-1 font-mono text-[11px]">{p.CPU ?? '—'}</td>
                            <td className="px-2 py-1 font-mono text-[11px]">{p.PM ?? '—'}</td>
                            <td className="px-2 py-1">
                              <button
                                type="button"
                                onClick={() => void handleTerminateProcess(p.ProcessId ?? p.Id, p.Name ?? p.name, p.CreationTime ?? p.start_time)}
                                disabled={processBusy}
                                className="rounded-md border border-red-500/40 bg-red-500/10 px-2 py-0.5 text-[10px] text-red-600 hover:bg-red-500/20 disabled:opacity-60"
                              >
                                Stop
                              </button>
                            </td>
                          </tr>
                        ))}
                        {processes.length === 0 && (
                          <tr><td colSpan={5} className="px-2 py-2 text-[11px] text-[var(--color-text-muted)]">No process data. Click Refresh to load.</td></tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>

                    <div className="mt-4">
                      <div className="flex items-center gap-2 mb-2">
                        <Wrench className="h-4 w-4" />
                        <span className="font-medium">Services</span>
                      </div>
                      <div className="flex gap-2 mb-2">
                        <button
                          type="button"
                          onClick={void handleRefreshServices}
                          disabled={serviceBusy}
                          className="rounded-md border border-[var(--color-border)] px-2.5 py-1 text-[11px] hover:bg-[var(--color-hover)] disabled:opacity-60"
                        >
                          Refresh
                        </button>
                        {services.length > 0 && (
                          <span className="text-[10px] text-[var(--color-text-muted)]">{services.length} services</span>
                        )}
                      </div>
                      <div className="border border-[var(--color-border)] rounded-md overflow-hidden max-h-64 overflow-y-auto">
                        <table className="min-w-full text-left text-xs">
                          <thead>
                            <tr className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]">
                              <th className="px-2 py-1 font-medium">Name</th>
                              <th className="px-2 py-1 font-medium">Display Name</th>
                              <th className="px-2 py-1 font-medium">State</th>
                              <th className="px-2 py-1 font-medium">Start Mode</th>
                              <th className="px-2 py-1 font-medium">Action</th>
                            </tr>
                          </thead>
                          <tbody>
                            {services.map((s: any) => (
                              <tr key={s.Name || s.name} className="border-b border-[var(--color-border)]">
                                <td className="px-2 py-1 font-mono text-[11px]">{s.Name ?? s.name}</td>
                                <td className="px-2 py-1">{s.DisplayName ?? s.display_name}</td>
                                <td className="px-2 py-1 font-mono text-[11px]">{s.State ?? s.state}</td>
                                <td className="px-2 py-1 font-mono text-[11px]">{s.StartMode ?? s.start_type}</td>
                                <td className="px-2 py-1">
                                  <div className="flex gap-1">
                                    <button
                                      type="button"
                                      onClick={() => void handleManageService(s.Name ?? s.name, 'start')}
                                      disabled={serviceBusy}
                                      className="rounded-md border border-[var(--color-border)] px-2 py-0.5 text-[10px] hover:bg-[var(--color-hover)] disabled:opacity-60"
                                    >
                                      Start
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => void handleManageService(s.Name ?? s.name, 'stop')}
                                      disabled={serviceBusy}
                                      className="rounded-md border border-[var(--color-border)] px-2 py-0.5 text-[10px] hover:bg-[var(--color-hover)] disabled:opacity-60"
                                    >
                                      Stop
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => void handleManageService(s.Name ?? s.name, 'restart')}
                                      disabled={serviceBusy}
                                      className="rounded-md border border-[var(--color-border)] px-2 py-0.5 text-[10px] hover:bg-[var(--color-hover)] disabled:opacity-60"
                                    >
                                      Restart
                                    </button>
                                  </div>
                                </td>
                              </tr>
                            ))}
                            {services.length === 0 && (
                              <tr><td colSpan={5} className="px-2 py-2 text-[11px] text-[var(--color-text-muted)]">No service data. Click Refresh to load.</td></tr>
                            )}
                          </tbody>
                        </table>
                      </div>
                    </div>

                    <div className="mt-4">
                      <div className="flex items-center gap-2 mb-2">
                        <Power className="h-4 w-4" />
                        <span className="font-medium">Power Controls</span>
                      </div>
                      <div className="grid gap-2">
                        <button
                          type="button"
                          onClick={() => void handlePowerAction('restart')}
                          disabled={powerBusy || !canManage}
                          className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-[11px] hover:bg-[var(--color-hover)] disabled:opacity-60"
                        >
                          {powerBusy ? 'Restarting…' : 'Restart Computer (60s)'}
                        </button>
                        <button
                          type="button"
                          onClick={() => void handlePowerAction('shutdown')}
                          disabled={powerBusy || !canManage}
                          className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-[11px] hover:bg-[var(--color-hover)] disabled:opacity-60"
                        >
                          {powerBusy ? 'Shutting down…' : 'Shutdown Computer (60s)'}
                        </button>
                      </div>
                      <p className="text-[10px] text-[var(--color-text-muted)]">Requires explicit confirmation. 60-second countdown. Applications are not force-closed by default.</p>
                    </div>
                  ) : (


              </div>
            </Panel>

            <Panel title="Administrative history" subtitle="Audit records returned by /api/v2/remote/history.">
              {auditHistory.length === 0 ? (
                <EmptyState title="No audit history" description="No remote management activity has been logged for the current dashboard." />
              ) : (
                <div className="overflow-x-auto">
                  <table className="min-w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]">
                        <th className="px-2 py-2 font-medium">Time</th>
                        <th className="px-2 py-2 font-medium">Target</th>
                        <th className="px-2 py-2 font-medium">Action</th>
                        <th className="px-2 py-2 font-medium">Job ID</th>
                        <th className="px-2 py-2 font-medium">Result</th>
                        <th className="px-2 py-2 font-medium">Error</th>
                      </tr>
                    </thead>
                    <tbody>
                      {auditHistory.map(event => (
                        <tr key={`${event.id ?? event.created_at}-${event.action_type}`} className="border-b border-[var(--color-border)] align-top">
                          <td className="px-2 py-2 font-mono text-[11px]">{formatTimestamp(event.created_at)}</td>
                          <td className="px-2 py-2 text-[11px]">{event.hostname ?? event.host_id}</td>
                          <td className="px-2 py-2 text-[11px]">{event.action_type}</td>
                          <td className="px-2 py-2 font-mono text-[11px]">{event.job_id ?? '—'}</td>
                          <td className="px-2 py-2"><StatusBadge status={event.result ?? 'unknown'} /></td>
                          <td className="px-2 py-2 text-[11px]">{event.error_detail ?? '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>
          </div>

          <div className="rounded-md border border-amber-500/40 bg-amber-500/8 p-3 text-sm text-amber-200">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>Only actual backend-supported endpoint actions are surfaced here. Unsupported actions remain disabled.</span>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
