// TypeScript interfaces matching the NetPulse backend schemas

export interface NetworkInfo {
  ip_address: string | null;
  mac_address: string | null;
  gateway: string | null;
  dns_server: string | null;
  interface_name: string | null;
  interface_status: 'up' | 'down' | 'unknown';
}

export interface Metrics {
  gateway_reachable: boolean | null;
  dns_resolved: boolean | null;
  latency_ms: number | null;
  packet_loss_pct: number | null;
  probe_packets_sent: number | null;
  probe_packets_received: number | null;
  bytes_sent_per_sec: number | null;
  bytes_received_per_sec: number | null;
  bytes_sent: number | null;
  bytes_received: number | null;
  probe_target: string | null;
  dns_test_name: string | null;
}

export interface InterfaceInfo {
  name: string;
  description: string;
  type: 'ethernet' | 'wifi' | 'virtual' | 'special' | 'other';
  category: 'physical' | 'virtual' | 'system' | 'unknown';
  link_status: 'up' | 'down' | 'unknown';
  ip_address: string | null;
  gateway: string | null;
  dns_servers: string[];
  is_virtual: boolean;
  monitoring_intent: 'expected' | 'unused' | 'unknown' | 'not_applicable';
  mac_address: string | null;
  hardware_interface: boolean | null;
  interface_index: number | null;
  gateway_reachable: boolean | null;
  dns_resolved: boolean | null;
  latency_ms: number | null;
  packet_loss_pct: number | null;
  probe_packets_sent: number | null;
  probe_packets_received: number | null;
}

export interface ConnectivityInfo {
  dns_test_name: string | null;
  system_dns_resolved: boolean | null;
  primary_interface: string | null;
  external_target: string | null;
  internet_status: 'not_verified' | 'working' | 'degraded' | 'unavailable';
  simulated_failure: boolean | null;
}

export interface AgentReport {
  agent_id: string;
  timestamp: string;
  network: NetworkInfo;
  metrics: Metrics;
  interfaces: InterfaceInfo[];
  connectivity: ConnectivityInfo;
}

export interface Device {
  agent_id: string;
  last_seen: string;
  last_ip: string | null;
  last_interface_status: string | null;
  seconds_since_last_report: number | null;
  agent_status: 'online' | 'stale';
  status_explanation: string;
}

export interface Alert {
  id: number;
  agent_id: string;
  timestamp: string;
  severity: string;
  code: string;
  title: string;
  recommendation: string;
  status: 'active' | 'resolved';
  resolved_at: string | null;
}

export interface HealthResponse {
  status: string;
  service: string;
}

export interface LatestReportResponse {
  timestamp: string;
  report: AgentReport;
  diagnostics: Array<{ severity: string; code: string; title: string; recommendation: string }>;
}

export interface HeartbeatResponse {
  stale_after_seconds: number;
  online_agents: number;
  stale_agents: number;
  devices: Device[];
  interpretation: string;
}

export interface MetricsHistoryEntry {
  timestamp: string;
  report: AgentReport;
}

export type WebSocketEventType =
  | 'metric_update'
  | 'device_status'
  | 'alert_created'
  | 'alert_updated'
  | 'alert_resolved'
  | 'diagnostic_update'
  | 'server_status';

export interface WebSocketEvent {
  type: WebSocketEventType;
  timestamp: string;
  payload: Record<string, unknown>;
}

export interface DashboardLoginResponse {
  session_token: string;
}

export interface AuthVerifyResponse {
  valid: boolean;
  active_sessions: number;
}