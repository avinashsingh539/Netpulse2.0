// Mock data source for NetPulse 2.0.
// Returns simulated data with the same types as the live API.
// Used for development, testing, and demos without a backend.

import type { DataSource } from '../api/index';
import type {
  Host,
  HostCreate,
  HostUpdate,
  Subnet,
  SubnetCreate,
  MetricPoint,
  Alert,
  Incident,
  DiskPartition,
  JEAExecuteRequest,
  JEAExecuteResponse,
  JEASessionCreateRequest,
  JEASessionCreateResponse,
  JEAExecuteInSessionRequest,
  JEAExecuteInSessionResponse,
  JEACloseSessionResponse,
  JEAListSessionsResponse,
} from '../types';

const now = Date.now();

const MOCK_HOSTS: Host[] = [
  {
    host_id: 'NETPULSE-DEMO-PC-01',
    subnet_id: 'subnet-01',
    hostname: 'demo-pc-01',
    status: 'online',
    last_seen: now - 30000,
    last_ip: '10.242.156.63',
    first_seen: now - 3600000,
    created_at: now - 3600000,
    updated_at: now - 30000,
  },
  {
    host_id: 'PC-DEV-01',
    subnet_id: 'subnet-01',
    hostname: 'pc-dev-01',
    status: 'stale',
    last_seen: now - 300000,
    last_ip: '10.242.156.64',
    first_seen: now - 7200000,
    created_at: now - 7200000,
    updated_at: now - 300000,
  },
];

const MOCK_SUBNETS: Subnet[] = [
  {
    id: 'subnet-01',
    name: 'Lab Subnet',
    cidr: '10.242.156.0/24',
    description: 'Primary lab network segment',
    discovery_source: 'manual',
    gateway: null,
    discovered_at: null,
    last_discovered_at: null,
    created_at: now - 86400000,
    updated_at: now - 86400000,
  },
];

const MOCK_ALERTS: Alert[] = [];

const MOCK_INCIDENTS: Incident[] = [];

export class MockDataSource implements DataSource {
  private hosts: Host[] = [...MOCK_HOSTS];
  private subnets: Subnet[] = [...MOCK_SUBNETS];
  private alerts: Alert[] = [...MOCK_ALERTS];
  private incidents: Incident[] = [...MOCK_INCIDENTS];
  private metrics: Map<string, any[]> = new Map();

  async health() {
    return { status: 'ok', service: 'netpulse-v2-api-mock', version: '2.0.0' };
  }

  async fleetSummary() {
    const online = this.hosts.filter((h) => h.status === 'online').length;
    const stale = this.hosts.filter((h) => h.status === 'stale').length;
    const offline = this.hosts.filter((h) => h.status === 'offline').length;
    const unknown = this.hosts.filter((h) => h.status === 'unknown').length;
    const activeAlerts = this.alerts.filter((a) => a.status === 'active').length;
    return {
      total_hosts: this.hosts.length,
      online_hosts: online,
      stale_hosts: stale,
      offline_hosts: offline,
      unknown_hosts: unknown,
      total_alerts: this.alerts.length,
      active_alerts: activeAlerts,
    };
  }

  async listSubnets() {
    return [...this.subnets];
  }

  async getSubnet(id: string) {
    const subnet = this.subnets.find((s) => s.id === id);
    if (!subnet) throw new Error('Subnet not found');
    return { ...subnet };
  }

  async createSubnet(subnet: SubnetCreate) {
    const newSubnet: Subnet = {
      ...subnet,
      description: subnet.description ?? null,
      discovery_source: 'manual',
      gateway: null,
      discovered_at: null,
      last_discovered_at: null,
      created_at: now,
      updated_at: now,
    };
    this.subnets.push(newSubnet);
    return { ...newSubnet };
  }

  async listHosts() {
    return [...this.hosts];
  }

  async getHost(id: string) {
    const host = this.hosts.find((h) => h.host_id === id);
    if (!host) throw new Error('Host not found');
    return { ...host };
  }

  async createHost(host: HostCreate) {
    const newHost: Host = {
      ...host,
      status: 'unknown',
      last_seen: null,
      last_ip: null,
      first_seen: now,
      created_at: now,
      updated_at: now,
    };
    this.hosts.push(newHost);
    return { ...newHost };
  }

  async updateHost(id: string, updates: HostUpdate) {
    const idx = this.hosts.findIndex((h) => h.host_id === id);
    if (idx === -1) throw new Error('Host not found');
    this.hosts[idx] = { ...this.hosts[idx], ...updates, updated_at: now };
    return { ...this.hosts[idx] };
  }

  async getHostMetrics(hostId: string, metricId?: string, limit = 100) {
    const key = `${hostId}:${metricId || 'all'}`;
    let points = this.metrics.get(key) || [];
    if (metricId) {
      points = points.filter((p) => p.metric_id === metricId);
    }
    points = points.sort((a, b) => b.timestamp - a.timestamp).slice(0, limit);
    return { host_id: hostId, metric_id: metricId || '', points };
  }

  async ingestMetrics(hostId: string, points: MetricPoint[]) {
    const key = `${hostId}:all`;
    const existing = this.metrics.get(key) || [];
    existing.push(...points);
    this.metrics.set(key, existing);

    // Update host last_seen
    const latestTs = Math.max(...points.map((p) => p.timestamp), now);
    const hostIdx = this.hosts.findIndex((h) => h.host_id === hostId);
    if (hostIdx !== -1) {
      this.hosts[hostIdx] = { ...this.hosts[hostIdx], last_seen: latestTs, updated_at: now };
    }

    return { accepted: true, batch_id: 'mock-batch', host_id: hostId };
  }

  async listAlerts() {
    return [...this.alerts];
  }

  async listIncidents() {
    return [...this.incidents];
  }

  async listDiagnostics(_hostId: string) {
    return [];
  }

  async listProbes(_hostId: string) {
    return [];
  }

  async listProcessSnapshots(_hostId: string) {
    return [];
  }

  async listPartitions(_hostId: string): Promise<DiskPartition[]> {
    return [];
  }

  async listLogEvents(_hostId: string) {
    return [];
  }

  async listProcesses(_hostId?: string) {
    return [];
  }

  async listServices(_hostId?: string) {
    return [];
  }

  async refreshProcessList() {
    return [];
  }

  async refreshServiceList() {
    return [];
  }

  async startService(_hostId: string, _serviceName: string) {
    return { success: false, error: 'Not supported in mock mode' };
  }

  async stopService(_hostId: string, _serviceName: string) {
    return { success: false, error: 'Not supported in mock mode' };
  }

  async restartService(_hostId: string, _serviceName: string) {
    return { success: false, error: 'Not supported in mock mode' };
  }

  async terminateProcess(_hostId: string, _processId: number, _processName: string, _creationTime?: Date) {
    return { success: false, error: 'Not supported in mock mode' };
  }

  async listJEASessions(_hostId?: string): Promise<JEAListSessionsResponse> {
    return { sessions: [], count: 0 };
  }

  async createJEASession(request: JEASessionCreateRequest): Promise<JEASessionCreateResponse> {
    return { session_id: '', host_id: request.host_id, hostname: 'mock-host', status: 'connected', execution_identity: 'LOCALSYSTEM', endpoint_name: 'NetPulseAdmin', expires_at: Date.now() + 3600000 };
  }

  async closeJEASession(sessionId: string): Promise<JEACloseSessionResponse> {
    return { session_id: sessionId, status: 'closed' };
  }

  async executeInJEASession(request: JEAExecuteInSessionRequest): Promise<JEAExecuteInSessionResponse> {
    return { session_id: request.session_id, function: request.function, success: false, output: ['Mock JEA session not available'], error: null, exit_code: 0 };
  }

  async executeJEA(request: JEAExecuteRequest): Promise<JEAExecuteResponse> {
    return { host_id: request.host_id, hostname: 'mock-host', function: request.function, success: false, output: ['Mock JEA execute not available'], error: null, exit_code: 0 };
  }

  async pingJEASession(_sessionId: string) {
    return { ok: false, age_ms: 0 };
  }
}

export const mockDataSource = new MockDataSource();
