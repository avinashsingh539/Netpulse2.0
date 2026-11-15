// Live API client for NetPulse 2.0.
// Implements the DataSource interface using the V2 backend API.

import axios, { type AxiosInstance } from 'axios';
import type { DataSource } from './index';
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
  AlertRule,
  AlertRuleCreate,
  AlertSummary,
  EventRecord,
  Incident,
  Diagnostic,
  Probe,
  ProcessSnapshot,
  DiskPartition,
  LogEvent,
  SubnetInterfaceInventory,
  NetworkHealthResponse,
  JEAExecuteRequest,
  JEAExecuteResponse,
  JEASessionCreateRequest,
  JEASessionCreateResponse,
  JEAExecuteInSessionRequest,
  JEAExecuteInSessionResponse,
  JEACloseSessionResponse,
  JEAListSessionsResponse,
} from '../types';

// Use same-origin requests by default; Vite proxies /api to FastAPI.
const API_BASE = import.meta.env.VITE_API_BASE || '';

const SESSION_STORAGE_KEY = 'netpulse_session_token';

export class LiveDataSource implements DataSource {
  private client: AxiosInstance;
  private sessionToken: string | null = null;

  constructor(baseURL: string = API_BASE) {
    this.client = axios.create({
      baseURL: baseURL,
      timeout: 10000,
    });

    // Restore persisted session on construction so page refreshes keep auth.
    try {
      const stored = localStorage.getItem(SESSION_STORAGE_KEY);
      if (stored) this.sessionToken = stored;
    } catch {
      // localStorage unavailable (SSR, private mode restrictions, etc.)
    }

    this.client.interceptors.request.use((config) => {
      if (this.sessionToken) {
        config.headers['X-Dashboard-Token'] = this.sessionToken;
      }
      return config;
    });

    // If the server returns 401 on a dashboard-auth-required endpoint, clear
    // the stale session so the user is prompted to log in again.
    this.client.interceptors.response.use(
      (response) => response,
      (error) => {
        if (error?.response?.status === 401 && this.sessionToken) {
          // Only clear if the request was sent WITH a token — avoids clearing
          // on agent-token endpoints that have no session concept.
          const sentToken = error.config?.headers?.['X-Dashboard-Token'];
          if (sentToken) {
            this.clearSession();
          }
        }
        return Promise.reject(error);
      }
    );
  }

  setSessionToken(token: string | null) {
    this.sessionToken = token;
    try {
      if (token) {
        localStorage.setItem(SESSION_STORAGE_KEY, token);
      } else {
        localStorage.removeItem(SESSION_STORAGE_KEY);
      }
    } catch { /* ignore */ }
  }

  clearSession() {
    this.setSessionToken(null);
  }

  isAuthenticated(): boolean {
    return this.sessionToken !== null;
  }

  /** Exchange the shared dashboard password for a short-lived session token. */
  async login(password: string): Promise<boolean> {
    try {
      // Use a plain axios call (no auth header) to avoid the interceptor loop.
      const res = await axios.post(`${API_BASE}/api/v2/auth/login`, { token: password });
      const session = res.data?.session_token as string | undefined;
      if (!session) return false;
      this.setSessionToken(session);
      return true;
    } catch {
      return false;
    }
  }

  /** Verify the current session token is accepted by the server.
   *  Returns true if the server confirms the session, false for 401. */
  async verifySession(): Promise<boolean> {
    try {
      await this.client.get('/api/v2/auth/verify');
      return true;
    } catch {
      return false;
    }
  }

  async health() {
    const res = await this.client.get('/api/v2/health');
    return res.data;
  }

  async fleetSummary() {
    const res = await this.client.get('/api/v2/fleet/summary');
    return res.data as FleetSummary;
  }

  async listSubnets() {
    const res = await this.client.get('/api/v2/subnets');
    return res.data as Subnet[];
  }

  async getSubnet(id: string) {
    const res = await this.client.get(`/api/v2/subnets/${id}`);
    return res.data as Subnet;
  }

  async listSubnetInterfaces(): Promise<SubnetInterfaceInventory[]> {
    const res = await this.client.get('/api/v2/subnet-interfaces');
    return res.data as SubnetInterfaceInventory[];
  }

  async createSubnet(subnet: SubnetCreate) {
    const res = await this.client.post('/api/v2/subnets', subnet);
    return res.data as Subnet;
  }

  async listHosts() {
    const res = await this.client.get('/api/v2/hosts');
    return res.data as Host[];
  }

  async getRemoteHostState(hostId: string) {
    const res = await this.client.get(`/api/v2/hosts/${encodeURIComponent(hostId)}/remote`);
    return res.data as import('../types').RemoteEndpointConfig;
  }

  async listRemoteJobs(hostId?: string) {
    const res = await this.client.get('/api/v2/remote/jobs', {
      params: hostId ? { host_id: hostId } : undefined,
    });
    return res.data as { jobs: import('../types').RemoteActionJob[]; count: number };
  }

  async listRemoteTerminalSessions(hostId?: string) {
    const res = await this.client.get('/api/v2/remote/terminal-sessions', {
      params: hostId ? { host_id: hostId } : undefined,
    });
    return res.data as { sessions: import('../types').RemoteTerminalSession[]; count: number };
  }

  async listRemoteHistory(hostId?: string, limit = 200) {
    const res = await this.client.get('/api/v2/remote/history', {
      params: hostId ? { host_id: hostId, limit } : { limit },
    });
    return res.data as { events: import('../types').RemoteAuditEvent[]; count: number };
  }

  async getHost(id: string) {
    const res = await this.client.get(`/api/v2/hosts/${id}`);
    return res.data as Host;
  }

  async createHost(host: HostCreate) {
    const res = await this.client.post('/api/v2/hosts', host);
    return res.data as Host;
  }

  async updateHost(id: string, updates: HostUpdate) {
    const res = await this.client.patch(`/api/v2/hosts/${id}`, updates);
    return res.data as Host;
  }

  async getHostMetrics(
    hostId: string,
    metricId?: string,
    limit = 100,
    fromTs?: number,
    toTs?: number,
  ) {
    const res = await this.client.get(`/api/v2/hosts/${hostId}/metrics`, {
      params: {
        metric_id: metricId,
        limit,
        ...(fromTs !== undefined ? { from: fromTs } : {}),
        ...(toTs !== undefined ? { to: toTs } : {}),
      },
    });
    return res.data as MetricListResponse;
  }

  async getNetworkHealth(filters: {
    host_id?: string;
    interface_name?: string;
    subnet_id?: string;
    from: number;
    to: number;
  }) {
    const res = await this.client.get('/api/v2/network-health', { params: filters });
    return res.data as NetworkHealthResponse;
  }

  async ingestMetrics(hostId: string, points: MetricPoint[]) {
    const res = await this.client.post('/api/v2/ingest', { host_id: hostId, points });
    return res.data as { accepted: boolean; batch_id: string; host_id: string };
  }

  async listAlerts(params?: {
    status?: string;
    severity?: string;
    host_id?: string;
    limit?: number;
    offset?: number;
  }) {
    const res = await this.client.get('/api/v2/alerts', { params });
    return res.data as Alert[];
  }

  async getAlert(alertId: string) {
    const res = await this.client.get(`/api/v2/alerts/${alertId}`);
    return res.data as Alert;
  }

  async acknowledgeAlert(alertId: string, actor = 'operator') {
    const res = await this.client.post(`/api/v2/alerts/${alertId}/acknowledge`, { actor });
    return res.data as Alert;
  }

  async silenceAlert(alertId: string, durationSeconds = 3600, actor = 'operator') {
    const res = await this.client.post(`/api/v2/alerts/${alertId}/silence`, {
      duration_seconds: durationSeconds,
      actor,
    });
    return res.data as Alert;
  }

  async resolveAlert(alertId: string, actor = 'operator') {
    const res = await this.client.post(`/api/v2/alerts/${alertId}/resolve`, { actor });
    return res.data as Alert;
  }

  async alertSummary() {
    const res = await this.client.get('/api/v2/alerts/summary');
    return res.data as AlertSummary;
  }

  async listAlertRules() {
    const res = await this.client.get('/api/v2/alert-rules');
    return res.data as AlertRule[];
  }

  async createAlertRule(rule: AlertRuleCreate) {
    const res = await this.client.post('/api/v2/alert-rules', rule);
    return res.data as AlertRule;
  }

  async updateAlertRule(ruleId: string, update: Partial<AlertRuleCreate & { enabled: boolean }>) {
    const res = await this.client.patch(`/api/v2/alert-rules/${ruleId}`, update);
    return res.data as AlertRule;
  }

  async deleteAlertRule(ruleId: string) {
    await this.client.delete(`/api/v2/alert-rules/${ruleId}`);
  }

  async listEvents(params?: {
    host_id?: string;
    event_type?: string;
    severity?: string;
    from?: number;
    to?: number;
    search?: string;
    limit?: number;
    offset?: number;
  }) {
    const res = await this.client.get('/api/v2/events', { params });
    return res.data as EventRecord[];
  }

  async listIncidents() {
    const res = await this.client.get('/api/v2/incidents');
    return res.data as Incident[];
  }

  async listDiagnostics(hostId: string) {
    const res = await this.client.get(`/api/v2/hosts/${hostId}/diagnostics`);
    return res.data as Diagnostic[];
  }

  // Phase 2: Diagnostic runs
  async createDiagnosticRun(hostId: string, category: string, operator?: string) {
    const res = await this.client.post('/api/v2/diagnostic-runs', {
      host_id: hostId,
      category,
      ...(operator ? { operator } : {}),
    });
    return res.data as import('../types').DiagnosticRun;
  }

  async listDiagnosticRuns(hostId?: string, limit = 20) {
    const res = await this.client.get('/api/v2/diagnostic-runs', {
      params: { host_id: hostId, limit },
    });
    return res.data as import('../types').DiagnosticRun[];
  }

  async getDiagnosticRun(runId: string) {
    const res = await this.client.get(`/api/v2/diagnostic-runs/${runId}`);
    return res.data as import('../types').DiagnosticRun;
  }

  async getDiagnosticRunResults(runId: string) {
    const res = await this.client.get(`/api/v2/diagnostic-runs/${runId}/results`);
    return res.data as import('../types').DiagnosticResult[];
  }

  // Phase 2: Settings
  async getSettings(category?: string) {
    const res = await this.client.get('/api/v2/settings', {
      params: category ? { category } : {},
    });
    return res.data as import('../types').Settings;
  }

  async updateSettings(updates: Record<string, unknown>) {
    const res = await this.client.patch('/api/v2/settings', updates);
    return res.data as { updated: string[]; count: number };
  }

  async getSecuritySettings() {
    const res = await this.client.get('/api/v2/settings/security');
    return res.data as import('../types').SecuritySettings;
  }

  async getDatabaseInfo() {
    const res = await this.client.get('/api/v2/settings/database');
    return res.data as import('../types').DatabaseInfo;
  }

  // Phase 2: Notification channels
  async listNotificationChannels() {
    const res = await this.client.get('/api/v2/notification-channels');
    return res.data as import('../types').NotificationChannel[];
  }

  async createNotificationChannel(channel: {
    channel_type: 'email' | 'webhook' | 'in_app';
    name: string;
    enabled?: boolean;
    config?: Record<string, unknown>;
  }) {
    const res = await this.client.post('/api/v2/notification-channels', channel);
    return res.data as import('../types').NotificationChannel;
  }

  async updateNotificationChannel(channelId: string, updates: {
    name?: string;
    enabled?: boolean;
    config?: Record<string, unknown>;
  }) {
    const res = await this.client.patch(`/api/v2/notification-channels/${channelId}`, updates);
    return res.data as import('../types').NotificationChannel;
  }

  async testNotificationChannel(channelId: string) {
    const res = await this.client.post(`/api/v2/notification-channels/${channelId}/test`);
    return res.data as { channel_id: string; result: string; error: string | null; tested_at: number };
  }

  // Phase 2: Runbooks
  async listRunbooks() {
    const res = await this.client.get('/api/v2/runbooks');
    return res.data as import('../types').Runbook[];
  }

  async getRunbook(runbookId: string) {
    const res = await this.client.get(`/api/v2/runbooks/${encodeURIComponent(runbookId)}`);
    return res.data as import('../types').Runbook;
  }

  // Phase 2: Subnet discovery
  async triggerSubnetDiscovery() {
    const res = await this.client.post('/api/v2/subnets/discover');
    return res.data as {
      discovered: number;
      updated: number;
      new_cidrs: string[];
      interfaces_processed: number;
    };
  }

  async updateSubnet(subnetId: string, updates: { name?: string; cidr?: string; description?: string | null; gateway?: string | null }) {
    const res = await this.client.patch(`/api/v2/subnets/${subnetId}`, updates);
    return res.data as import('../types').Subnet;
  }

  async updateInterfaceSubnetDiscovery(hostId: string, interfaceName: string, enabled: boolean) {
    const res = await this.client.patch('/api/v2/interfaces/subnet-discovery', {
      host_id: hostId,
      interface_name: interfaceName,
      enabled,
    });
    return res.data as {
      host_id: string;
      interface_name: string;
      subnet_discovery_enabled: boolean;
      new_cidrs: string[];
    };
  }

  // Phase 2: Agent management
  async listAgents() {
    const res = await this.client.get('/api/v2/agents');
    return res.data as Array<Record<string, unknown>>;
  }

  async listProbes(hostId: string) {
    const res = await this.client.get(`/api/v2/hosts/${hostId}/probes`);
    return res.data as Probe[];
  }

  async listProcessSnapshots(hostId: string) {
    const res = await this.client.get(`/api/v2/hosts/${encodeURIComponent(hostId)}/processes`);
    return res.data as ProcessSnapshot[];
  }

  async listPartitions(hostId: string) {
    const res = await this.client.get(`/api/v2/hosts/${encodeURIComponent(hostId)}/partitions`);
    return res.data as DiskPartition[];
  }

  async listLogEvents(hostId: string) {
    const res = await this.client.get(`/api/v2/hosts/${hostId}/logs`);
    return res.data as LogEvent[];
  }

  // JEA remote execution
  async executeJEA(request: JEAExecuteRequest) {
    const res = await this.client.post('/api/v2/remote/execute', request);
    return res.data as JEAExecuteResponse;
  }

  async createJEASession(request: JEASessionCreateRequest) {
    const res = await this.client.post('/api/v2/remote/sessions', request);
    return res.data as JEASessionCreateResponse;
  }

  async executeInJEASession(request: JEAExecuteInSessionRequest) {
    const res = await this.client.post(
      `/api/v2/remote/sessions/${encodeURIComponent(request.session_id)}/execute`,
      request,
    );
    return res.data as JEAExecuteInSessionResponse;
  }

  async closeJEASession(sessionId: string) {
    const res = await this.client.delete(
      `/api/v2/remote/sessions/${encodeURIComponent(sessionId)}`,
    );
    return res.data as JEACloseSessionResponse;
  }

  async listJEASessions(hostId?: string) {
    const res = await this.client.get('/api/v2/remote/sessions', {
      params: hostId ? { host_id: hostId } : undefined,
    });
    return res.data as JEAListSessionsResponse;
  }
}

export const liveDataSource = new LiveDataSource();