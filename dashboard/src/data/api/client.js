// Live API client for NetPulse 2.0.
// Implements the DataSource interface using the V2 backend API.
import axios, {} from 'axios';
// Use same-origin requests by default; Vite proxies /api to FastAPI.
const API_BASE = import.meta.env.VITE_API_BASE || '';
const SESSION_STORAGE_KEY = 'netpulse_session_token';
export class LiveDataSource {
    client;
    sessionToken = null;
    constructor(baseURL = API_BASE) {
        this.client = axios.create({
            baseURL: baseURL,
            timeout: 10000,
        });
        // Restore persisted session on construction so page refreshes keep auth.
        try {
            const stored = localStorage.getItem(SESSION_STORAGE_KEY);
            if (stored)
                this.sessionToken = stored;
        }
        catch {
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
        this.client.interceptors.response.use((response) => response, (error) => {
            if (error?.response?.status === 401 && this.sessionToken) {
                // Only clear if the request was sent WITH a token — avoids clearing
                // on agent-token endpoints that have no session concept.
                const sentToken = error.config?.headers?.['X-Dashboard-Token'];
                if (sentToken) {
                    this.clearSession();
                }
            }
            return Promise.reject(error);
        });
    }
    setSessionToken(token) {
        this.sessionToken = token;
        try {
            if (token) {
                localStorage.setItem(SESSION_STORAGE_KEY, token);
            }
            else {
                localStorage.removeItem(SESSION_STORAGE_KEY);
            }
        }
        catch { /* ignore */ }
    }
    clearSession() {
        this.setSessionToken(null);
    }
    isAuthenticated() {
        return this.sessionToken !== null;
    }
    /** Exchange the shared dashboard password for a short-lived session token. */
    async login(password) {
        try {
            // Use a plain axios call (no auth header) to avoid the interceptor loop.
            const res = await axios.post(`${API_BASE}/api/v2/auth/login`, { token: password });
            const session = res.data?.session_token;
            if (!session)
                return false;
            this.setSessionToken(session);
            return true;
        }
        catch {
            return false;
        }
    }
    /** Verify the current session token is accepted by the server.
     *  Returns true if the server confirms the session, false for 401. */
    async verifySession() {
        try {
            await this.client.get('/api/v2/auth/verify');
            return true;
        }
        catch {
            return false;
        }
    }
    async health() {
        const res = await this.client.get('/api/v2/health');
        return res.data;
    }
    async fleetSummary() {
        const res = await this.client.get('/api/v2/fleet/summary');
        return res.data;
    }
    async listSubnets() {
        const res = await this.client.get('/api/v2/subnets');
        return res.data;
    }
    async getSubnet(id) {
        const res = await this.client.get(`/api/v2/subnets/${id}`);
        return res.data;
    }
    async listSubnetInterfaces() {
        const res = await this.client.get('/api/v2/subnet-interfaces');
        return res.data;
    }
    async createSubnet(subnet) {
        const res = await this.client.post('/api/v2/subnets', subnet);
        return res.data;
    }
    async listHosts() {
        const res = await this.client.get('/api/v2/hosts');
        return res.data;
    }
    async getRemoteHostState(hostId) {
        const res = await this.client.get(`/api/v2/hosts/${encodeURIComponent(hostId)}/remote`);
        return res.data;
    }
    async listRemoteJobs(hostId) {
        const res = await this.client.get('/api/v2/remote/jobs', {
            params: hostId ? { host_id: hostId } : undefined,
        });
        return res.data;
    }
    async listRemoteTerminalSessions(hostId) {
        const res = await this.client.get('/api/v2/remote/terminal-sessions', {
            params: hostId ? { host_id: hostId } : undefined,
        });
        return res.data;
    }
    async listRemoteHistory(hostId, limit = 200) {
        const res = await this.client.get('/api/v2/remote/history', {
            params: hostId ? { host_id: hostId, limit } : { limit },
        });
        return res.data;
    }
    async getHost(id) {
        const res = await this.client.get(`/api/v2/hosts/${id}`);
        return res.data;
    }
    async createHost(host) {
        const res = await this.client.post('/api/v2/hosts', host);
        return res.data;
    }
    async updateHost(id, updates) {
        const res = await this.client.patch(`/api/v2/hosts/${id}`, updates);
        return res.data;
    }
    async getHostMetrics(hostId, metricId, limit = 100, fromTs, toTs) {
        const res = await this.client.get(`/api/v2/hosts/${hostId}/metrics`, {
            params: {
                metric_id: metricId,
                limit,
                ...(fromTs !== undefined ? { from: fromTs } : {}),
                ...(toTs !== undefined ? { to: toTs } : {}),
            },
        });
        return res.data;
    }
    async getNetworkHealth(filters) {
        const res = await this.client.get('/api/v2/network-health', { params: filters });
        return res.data;
    }
    async ingestMetrics(hostId, points) {
        const res = await this.client.post('/api/v2/ingest', { host_id: hostId, points });
        return res.data;
    }
    async listAlerts(params) {
        const res = await this.client.get('/api/v2/alerts', { params });
        return res.data;
    }
    async getAlert(alertId) {
        const res = await this.client.get(`/api/v2/alerts/${alertId}`);
        return res.data;
    }
    async acknowledgeAlert(alertId, actor = 'operator') {
        const res = await this.client.post(`/api/v2/alerts/${alertId}/acknowledge`, { actor });
        return res.data;
    }
    async silenceAlert(alertId, durationSeconds = 3600, actor = 'operator') {
        const res = await this.client.post(`/api/v2/alerts/${alertId}/silence`, {
            duration_seconds: durationSeconds,
            actor,
        });
        return res.data;
    }
    async resolveAlert(alertId, actor = 'operator') {
        const res = await this.client.post(`/api/v2/alerts/${alertId}/resolve`, { actor });
        return res.data;
    }
    async alertSummary() {
        const res = await this.client.get('/api/v2/alerts/summary');
        return res.data;
    }
    async listAlertRules() {
        const res = await this.client.get('/api/v2/alert-rules');
        return res.data;
    }
    async createAlertRule(rule) {
        const res = await this.client.post('/api/v2/alert-rules', rule);
        return res.data;
    }
    async updateAlertRule(ruleId, update) {
        const res = await this.client.patch(`/api/v2/alert-rules/${ruleId}`, update);
        return res.data;
    }
    async deleteAlertRule(ruleId) {
        await this.client.delete(`/api/v2/alert-rules/${ruleId}`);
    }
    async listEvents(params) {
        const res = await this.client.get('/api/v2/events', { params });
        return res.data;
    }
    async listIncidents() {
        const res = await this.client.get('/api/v2/incidents');
        return res.data;
    }
    async listDiagnostics(hostId) {
        const res = await this.client.get(`/api/v2/hosts/${hostId}/diagnostics`);
        return res.data;
    }
    // Phase 2: Diagnostic runs
    async createDiagnosticRun(hostId, category, operator) {
        const res = await this.client.post('/api/v2/diagnostic-runs', {
            host_id: hostId,
            category,
            ...(operator ? { operator } : {}),
        });
        return res.data;
    }
    async listDiagnosticRuns(hostId, limit = 20) {
        const res = await this.client.get('/api/v2/diagnostic-runs', {
            params: { host_id: hostId, limit },
        });
        return res.data;
    }
    async getDiagnosticRun(runId) {
        const res = await this.client.get(`/api/v2/diagnostic-runs/${runId}`);
        return res.data;
    }
    async getDiagnosticRunResults(runId) {
        const res = await this.client.get(`/api/v2/diagnostic-runs/${runId}/results`);
        return res.data;
    }
    // Phase 2: Settings
    async getSettings(category) {
        const res = await this.client.get('/api/v2/settings', {
            params: category ? { category } : {},
        });
        return res.data;
    }
    async updateSettings(updates) {
        const res = await this.client.patch('/api/v2/settings', updates);
        return res.data;
    }
    async getSecuritySettings() {
        const res = await this.client.get('/api/v2/settings/security');
        return res.data;
    }
    async getDatabaseInfo() {
        const res = await this.client.get('/api/v2/settings/database');
        return res.data;
    }
    // Phase 2: Notification channels
    async listNotificationChannels() {
        const res = await this.client.get('/api/v2/notification-channels');
        return res.data;
    }
    async createNotificationChannel(channel) {
        const res = await this.client.post('/api/v2/notification-channels', channel);
        return res.data;
    }
    async updateNotificationChannel(channelId, updates) {
        const res = await this.client.patch(`/api/v2/notification-channels/${channelId}`, updates);
        return res.data;
    }
    async testNotificationChannel(channelId) {
        const res = await this.client.post(`/api/v2/notification-channels/${channelId}/test`);
        return res.data;
    }
    // Phase 2: Runbooks
    async listRunbooks() {
        const res = await this.client.get('/api/v2/runbooks');
        return res.data;
    }
    async getRunbook(runbookId) {
        const res = await this.client.get(`/api/v2/runbooks/${encodeURIComponent(runbookId)}`);
        return res.data;
    }
    // Phase 2: Subnet discovery
    async triggerSubnetDiscovery() {
        const res = await this.client.post('/api/v2/subnets/discover');
        return res.data;
    }
    async updateSubnet(subnetId, updates) {
        const res = await this.client.patch(`/api/v2/subnets/${subnetId}`, updates);
        return res.data;
    }
    async updateInterfaceSubnetDiscovery(hostId, interfaceName, enabled) {
        const res = await this.client.patch('/api/v2/interfaces/subnet-discovery', {
            host_id: hostId,
            interface_name: interfaceName,
            enabled,
        });
        return res.data;
    }
    // Phase 2: Agent management
    async listAgents() {
        const res = await this.client.get('/api/v2/agents');
        return res.data;
    }
    async listProbes(hostId) {
        const res = await this.client.get(`/api/v2/hosts/${hostId}/probes`);
        return res.data;
    }
    async listProcessSnapshots(hostId) {
        const res = await this.client.get(`/api/v2/hosts/${encodeURIComponent(hostId)}/processes`);
        return res.data;
    }
    async listPartitions(hostId) {
        const res = await this.client.get(`/api/v2/hosts/${encodeURIComponent(hostId)}/partitions`);
        return res.data;
    }
    async listLogEvents(hostId) {
        const res = await this.client.get(`/api/v2/hosts/${hostId}/logs`);
        return res.data;
    }
    // JEA remote execution
    async executeJEA(request) {
        const res = await this.client.post('/api/v2/remote/execute', request);
        return res.data;
    }
    async createJEASession(request) {
        const res = await this.client.post('/api/v2/remote/sessions', request);
        return res.data;
    }
    async executeInJEASession(request) {
        const res = await this.client.post(`/api/v2/remote/sessions/${encodeURIComponent(request.session_id)}/execute`, request);
        return res.data;
    }
    async closeJEASession(sessionId) {
        const res = await this.client.delete(`/api/v2/remote/sessions/${encodeURIComponent(sessionId)}`);
        return res.data;
    }
    async listJEASessions(hostId) {
        const res = await this.client.get('/api/v2/remote/sessions', {
            params: hostId ? { host_id: hostId } : undefined,
        });
        return res.data;
    }
}
export const liveDataSource = new LiveDataSource();
