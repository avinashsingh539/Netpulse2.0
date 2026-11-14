import axios from 'axios';

const API_BASE = import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8000';

export const apiClient = axios.create({
  baseURL: API_BASE,
  timeout: 10000,
});

// Dashboard session token (in-memory only, never persisted)
let sessionToken: string | null = null;

export function setSessionToken(token: string | null) {
  sessionToken = token;
}

export function getSessionToken(): string | null {
  return sessionToken;
}

// Inject session token into all requests
apiClient.interceptors.request.use((config) => {
  if (sessionToken) {
    config.headers['X-Dashboard-Token'] = sessionToken;
  }
  return config;
});

// Health
export async function fetchHealth() {
  const res = await apiClient.get('/health');
  return res.data;
}

// Devices
export async function fetchDevices() {
  const res = await apiClient.get('/api/v1/devices');
  return res.data;
}

// Heartbeat
export async function fetchHeartbeat() {
  const res = await apiClient.get('/api/v1/heartbeat');
  return res.data;
}

// Latest report
export async function fetchLatestReport(agentId: string) {
  const res = await apiClient.get(`/api/v1/devices/${agentId}/latest`);
  return res.data;
}

// Alerts
export async function fetchAlerts(status: 'all' | 'active' | 'resolved' = 'all') {
  const res = await apiClient.get('/api/v1/alerts', { params: { status } });
  return res.data;
}

// Metrics history
export async function fetchMetricsHistory(agentId: string, limit = 100) {
  const res = await apiClient.get(`/api/v1/metrics/${agentId}`, { params: { limit } });
  return res.data;
}

// Auth
export async function dashboardLogin(token: string) {
  const res = await apiClient.post('/api/v1/auth/login', { token });
  return res.data;
}

export async function dashboardVerify() {
  const res = await apiClient.get('/api/v1/auth/verify');
  return res.data;
}

// WebSocket URL
export function getWebSocketUrl(): string {
  const baseUrl = API_BASE.replace('http', 'ws');
  const token = sessionToken;
  return token ? `${baseUrl}/api/v1/ws?token=${encodeURIComponent(token)}` : '';
}