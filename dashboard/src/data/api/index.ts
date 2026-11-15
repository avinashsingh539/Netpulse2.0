// Data source interface for NetPulse 2.0.
// Supports both mock (simulator) and live API implementations.
// Both must return the same TypeScript types.

import type {
  Host,
  HostCreate,
  HostUpdate,
  Subnet,
  SubnetCreate,
  MetricPoint,
  MetricListResponse,
  FleetSummary,
  Alert,
  Incident,
  Diagnostic,
  Probe,
  ProcessSnapshot,
  DiskPartition,
  LogEvent,
  JEAExecuteRequest,
  JEAExecuteResponse,
  JEASessionCreateRequest,
  JEASessionCreateResponse,
  JEAExecuteInSessionRequest,
  JEAExecuteInSessionResponse,
  JEACloseSessionResponse,
  JEAListSessionsResponse,
} from '../types';

export interface DataSource {
  // Health
  health(): Promise<{ status: string; service: string; version: string }>;

  // Fleet
  fleetSummary(): Promise<FleetSummary>;

  // Subnets
  listSubnets(): Promise<Subnet[]>;
  getSubnet(id: string): Promise<Subnet>;
  createSubnet(subnet: SubnetCreate): Promise<Subnet>;

  // Hosts
  listHosts(): Promise<Host[]>;
  getHost(id: string): Promise<Host>;
  createHost(host: HostCreate): Promise<Host>;
  updateHost(id: string, updates: HostUpdate): Promise<Host>;

  // Metrics
  getHostMetrics(
    hostId: string,
    metricId?: string,
    limit?: number
  ): Promise<MetricListResponse>;
  ingestMetrics(hostId: string, points: MetricPoint[]): Promise<{ accepted: boolean; batch_id: string; host_id: string }>;

  // Alerts
  listAlerts(): Promise<Alert[]>;

  // Incidents
  listIncidents(): Promise<Incident[]>;

  // Diagnostics
  listDiagnostics(hostId: string): Promise<Diagnostic[]>;

  // Probes
  listProbes(hostId: string): Promise<Probe[]>;

  // Process snapshots
  listProcessSnapshots(hostId: string): Promise<ProcessSnapshot[]>;
  listPartitions(hostId: string): Promise<DiskPartition[]>;

  // Log events
  listLogEvents(hostId: string): Promise<LogEvent[]>;

  // JEA remote execution
  executeJEA(request: JEAExecuteRequest): Promise<JEAExecuteResponse>;
  createJEASession(request: JEASessionCreateRequest): Promise<JEASessionCreateResponse>;
  executeInJEASession(request: JEAExecuteInSessionRequest): Promise<JEAExecuteInSessionResponse>;
  closeJEASession(sessionId: string): Promise<JEACloseSessionResponse>;
  listJEASessions(hostId?: string): Promise<JEAListSessionsResponse>;
}