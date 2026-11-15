export type HostStatus = 'online' | 'stale' | 'offline' | 'unknown';
export type AlertStatus = 'active' | 'resolved' | 'acknowledged';
export type IncidentStatus = 'open' | 'acknowledged' | 'resolved' | 'closed';
export type LogLevel = 'debug' | 'info' | 'warn' | 'error' | 'fatal';
export type ProbeResult = 'pass' | 'fail' | 'warn';
export type MetricUnit = 'percent' | 'milliseconds' | 'bytes_per_second' | 'boolean';
export declare const METRIC_IDS: {
    readonly CPU_TOTAL: 'cpu.total';
    readonly MEM_USED_PCT: 'mem.used_pct';
    readonly DISK_USED_PCT: 'disk.used_pct';
    readonly NET_RX: 'net.rx';
    readonly NET_TX: 'net.tx';
    readonly NET_INTERFACE_UP: 'net.interface_up';
    readonly PROBE_LATENCY: 'probe.latency';
    readonly PROBE_LOSS: 'probe.loss';
    readonly PROBE_JITTER: 'probe.jitter';
};
export type MetricId = (typeof METRIC_IDS)[keyof typeof METRIC_IDS];
export declare const METRIC_UNITS: Record<MetricId, MetricUnit>;
export declare const METRIC_DISPLAY_NAMES: Record<MetricId, string>;
export interface Host {
    host_id: string;
    subnet_id: string | null;
    hostname: string;
    status: HostStatus;
    last_seen: number | null;
    last_ip: string | null;
    first_seen: number;
    created_at: number;
    updated_at: number;
}
export interface HostCreate {
    host_id: string;
    subnet_id: string | null;
    hostname: string;
}
export interface HostUpdate {
    subnet_id?: string | null;
    hostname?: string;
    status?: HostStatus;
    last_seen?: number | null;
    last_ip?: string | null;
}
export type RemoteManagementState = 'monitoring_only' | 'remote_management_enabled' | 'remote_management_unavailable' | 'agent_offline';
export interface RemoteEndpointConfig {
    host_id: string;
    hostname?: string | null;
    agent_status?: string | null;
    last_seen?: number | null;
    management_state: RemoteManagementState;
    remote_management_enabled: boolean;
    execution_identity: string;
    elevation_state: string;
    service_name?: string | null;
    service_account?: string | null;
    configured_by?: string | null;
    configured_at?: number | null;
    updated_at?: number | null;
}
export interface RemoteActionJob {
    job_id: string;
    host_id: string;
    action_type: string;
    status: 'pending' | 'delivered' | 'running' | 'completed' | 'failed' | 'cancelled' | 'expired';
    request_correlation_id?: string | null;
    reason?: string | null;
    payload?: Record<string, unknown>;
    result?: string | null;
    error_detail?: string | null;
    created_at: number;
    updated_at: number;
    delivered_at?: number | null;
    completed_at?: number | null;
    expires_at?: number | null;
    actor?: string | null;
}
export interface RemoteTerminalSession {
    session_id: string;
    host_id: string;
    status: 'active' | 'closed' | 'expired' | 'terminated';
    execution_identity: string;
    elevation_state: string;
    created_by?: string | null;
    created_at: number;
    updated_at: number;
    expires_at?: number | null;
    last_activity?: number | null;
    terminal_type?: string | null;
    metadata?: Record<string, unknown>;
}
export interface RemoteAuditEvent {
    id?: number | null;
    actor: string;
    host_id: string;
    hostname?: string | null;
    agent_id?: string | null;
    action_type: string;
    action_parameters?: Record<string, unknown>;
    reason?: string | null;
    job_id?: string | null;
    execution_identity?: string | null;
    result?: string | null;
    error_detail?: string | null;
    created_at: number;
}
export type JEAFunctionName = 'Get-NetPulseComputerInfo' | 'Get-NetPulseNetworkInfo' | 'Get-NetPulseOperatingSystemInfo' | 'Get-NetPulseProcesses' | 'Get-NetPulseProcessDetails' | 'Stop-NetPulseProcess' | 'Get-NetPulseServices' | 'Get-NetPulseServiceDetails' | 'Start-NetPulseService' | 'Stop-NetPulseService' | 'Restart-NetPulseService' | 'Restart-NetPulseComputer' | 'Shutdown-NetPulseComputer' | 'Get-NetPulseSessionInfo' | 'Cancel-NetPulsePowerOperation';
export interface JEAExecuteRequest {
    host_id: string;
    function: JEAFunctionName;
    params?: Record<string, unknown>;
    reason?: string;
    job_id?: string;
}
export interface JEAExecuteResponse {
    host_id: string;
    hostname: string;
    function: string;
    success: boolean;
    output: unknown;
    error: string | null;
    exit_code: number;
}
export interface JEASessionCreateRequest {
    host_id: string;
    ttl_seconds?: number;
    reason?: string;
}
export interface JEASessionCreateResponse {
    session_id: string;
    host_id: string;
    hostname: string;
    status: string;
    execution_identity: string;
    endpoint_name: string;
    expires_at: number;
}
export interface JEAExecuteInSessionRequest {
    session_id: string;
    function: JEAFunctionName;
    params?: Record<string, unknown>;
    reason?: string;
}
export interface JEAExecuteInSessionResponse {
    session_id: string;
    function: string;
    success: boolean;
    output: unknown;
    error: string | null;
    exit_code: number;
}
export interface JEACloseSessionResponse {
    session_id: string;
    status: string;
}
export interface JEAListSessionsResponse {
    sessions: RemoteTerminalSession[];
    count: number;
}
export interface Subnet {
    id: string;
    name: string;
    cidr: string;
    description: string | null;
    discovery_source: string;
    gateway: string | null;
    known_gateways?: string[];
    discovered_at: number | null;
    last_discovered_at: number | null;
    created_at: number;
    updated_at: number;
    host_count?: number;
    online_count?: number;
    stale_count?: number;
    offline_count?: number;
    unknown_count?: number;
    interfaces?: SubnetInterface[];
    hosts?: SubnetHost[];
    health_summary?: {
        status: string;
        measured_at: number | null;
        detail: string;
    };
}
export interface SubnetInterface {
    host_id: string;
    hostname?: string | null;
    interface_name: string;
    interface_type?: string | null;
    adapter_class?: 'physical' | 'virtual' | 'vpn' | 'loopback' | 'unknown' | string;
    is_virtual?: boolean;
    ip_address: string;
    discovered_at: number;
}
export interface InterfaceSubnetAssociation {
    ip_address: string;
    prefix_length: number | null;
    cidr: string | null;
    status: 'associated' | 'eligible' | 'unknown' | 'excluded' | 'loopback' | 'link_local' | 'multicast' | 'unspecified' | string;
    subnet_id?: string;
    name?: string;
}
export interface SubnetInterfaceInventory {
    host_id: string;
    hostname: string | null;
    interface_name: string;
    interface_type: string;
    adapter_class: string;
    is_virtual: boolean;
    subnet_discovery_enabled: boolean;
    ip_addresses: string[];
    associations: InterfaceSubnetAssociation[];
    updated_at: number;
}
export interface SubnetHost {
    host_id: string;
    hostname: string;
    status: string;
    last_ip: string | null;
    last_seen: number | null;
}
export interface SubnetCreate {
    id: string;
    name: string;
    cidr: string;
    description?: string | null;
}
export interface MetricPoint {
    host_id: string;
    metric_id: MetricId;
    value: number;
    unit: MetricUnit;
    timestamp: number;
}
export interface MetricPointResponse {
    id: number;
    host_id: string;
    metric_id: string;
    value: number;
    unit: string;
    dimensions: Record<string, string>;
    timestamp: number;
}
export interface MetricListResponse {
    host_id: string;
    metric_id: string;
    points: MetricPointResponse[];
}
export interface NetworkHealthMeasurement {
    value: number;
    unit: string;
    timestamp: number;
    dimensions: Record<string, string>;
}
export type NetworkHealthMetricId = 'net.interface_up' | 'net.rx' | 'net.tx' | 'probe.gateway' | 'probe.latency' | 'probe.jitter' | 'probe.loss' | 'probe.dns' | 'internet.check';
export interface NetworkHealthInterface {
    host_id: string;
    hostname: string;
    host_status: HostStatus;
    interface_name: string;
    interface_type: string;
    adapter_class: string;
    ip_addresses: string[];
    associations: InterfaceSubnetAssociation[];
    updated_at: number;
    measurements: Partial<Record<NetworkHealthMetricId, NetworkHealthMeasurement>>;
}
export interface NetworkHealthHostProbes {
    host_id: string;
    hostname: string;
    measurements: Partial<Record<NetworkHealthMetricId, NetworkHealthMeasurement>>;
}
export interface NetworkHealthResponse {
    window_from: number;
    window_to: number;
    interfaces: NetworkHealthInterface[];
    host_probes: NetworkHealthHostProbes[];
}
export interface Probe {
    id: number;
    host_id: string;
    probe_type: string;
    target: string;
    latency_ms: number | null;
    packet_loss_pct: number | null;
    jitter_ms: number | null;
    success: boolean;
    timestamp: number;
}
export interface DiskPartition {
    id: number;
    host_id: string;
    device: string;
    mountpoint: string;
    fs_type: string;
    total_bytes: number;
    free_bytes: number;
    used_bytes: number;
    used_pct: number;
    read_only: boolean;
    updated_at: number;
}
export interface ProcessSnapshot {
    id: number;
    host_id: string;
    pid: number;
    name: string;
    cpu_pct: number | null;
    mem_bytes: number | null;
    threads?: number | null;
    start_time?: number | null;
    cmdline: string | null;
    timestamp: number;
}
export interface LogEvent {
    id: number;
    host_id: string;
    level: LogLevel;
    message: string;
    source: string | null;
    timestamp: number;
}
export interface Alert {
    id: string;
    host_id: string;
    hostname?: string | null;
    rule_id: string | null;
    severity: string;
    code: string;
    title: string;
    description: string | null;
    status: AlertStatus;
    value?: number | null;
    threshold?: number | null;
    created_at: number;
    fired_at?: number | null;
    resolved_at: number | null;
    acknowledged_at: number | null;
    acknowledged_by: string | null;
    silenced_until?: number | null;
    last_evaluated_at?: number | null;
    metric_id?: string | null;
    metric_samples?: {
        value: number;
        timestamp: number;
    }[];
    related_events?: EventRecord[];
    last_seen?: number | null;
    last_ip?: string | null;
}
export interface AlertRule {
    id: string;
    name: string;
    description: string | null;
    category: string;
    metric_id: string | null;
    operator: string;
    threshold: number;
    warn_threshold: number | null;
    duration_seconds: number;
    eval_window_seconds: number;
    severity: string;
    enabled: number;
    scope: string;
    scope_value: string | null;
    grace_period_seconds: number;
    created_at: number;
    updated_at: number;
}
export interface AlertRuleCreate {
    name: string;
    description?: string | null;
    category?: string;
    metric_id?: string | null;
    operator?: string;
    threshold: number;
    warn_threshold?: number | null;
    duration_seconds?: number;
    eval_window_seconds?: number;
    severity?: string;
    enabled?: boolean;
    scope?: string;
    scope_value?: string | null;
    grace_period_seconds?: number;
}
export interface EventRecord {
    id: number;
    event_type: string;
    host_id: string | null;
    alert_id: string | null;
    severity: string;
    source: string;
    summary: string;
    detail: Record<string, unknown> | null;
    correlation_id: string | null;
    actor: string | null;
    timestamp: number;
}
export interface AlertSummary {
    active: number;
    acknowledged: number;
    resolved: number;
    critical: number;
    warning: number;
    info: number;
    by_status: Record<string, number>;
    by_severity: Record<string, number>;
}
export interface Incident {
    id: string;
    host_id: string;
    title: string;
    severity: string;
    status: IncidentStatus;
    created_at: number;
    resolved_at: number | null;
    closed_at: number | null;
    acknowledged_at: number | null;
    acknowledged_by: string | null;
}
export interface Diagnostic {
    id: number;
    host_id: string;
    check_name: string;
    result: ProbeResult;
    severity: string;
    message: string | null;
    timestamp: number;
}
export type DiagnosticCategory = 'network' | 'resource' | 'windows' | 'full';
export type DiagnosticRunStatus = 'pending' | 'running' | 'completed' | 'failed';
export type DiagnosticCheckStatus = 'pending' | 'running' | 'pass' | 'warning' | 'failure' | 'unavailable';
export interface DiagnosticRun {
    id: string;
    host_id: string;
    hostname?: string;
    category: DiagnosticCategory;
    status: DiagnosticRunStatus;
    started_at: number;
    completed_at: number | null;
    operator: string | null;
    results?: DiagnosticResult[];
}
export interface DiagnosticResult {
    id: number;
    run_id: string;
    host_id: string;
    check_id: string;
    check_type: string;
    check_name: string;
    status: DiagnosticCheckStatus;
    started_at: number | null;
    completed_at: number | null;
    duration_ms: number | null;
    result_value: number | null;
    result_unit: string | null;
    evidence: Record<string, unknown> | null;
    explanation: string | null;
    recommendation: string | null;
    error_detail: string | null;
}
export interface SettingEntry {
    value: unknown;
    raw_key: string;
    updated_at: number;
    updated_by: string | null;
}
export type Settings = Record<string, Record<string, SettingEntry>>;
export interface NotificationChannel {
    id: string;
    channel_type: 'email' | 'webhook' | 'in_app';
    name: string;
    enabled: boolean;
    config: Record<string, unknown>;
    last_test_at: number | null;
    last_test_result: 'success' | 'failure' | null;
    last_test_error: string | null;
    created_at: number;
    updated_at: number;
}
export interface Runbook {
    id: string;
    title: string;
    description: string;
    symptoms: string[];
    required_checks: string[];
    steps: string[];
    expected_outputs: string[];
    decision_rules: string[];
    remediation: string;
    warnings: string[];
}
export interface DatabaseInfo {
    db_path: string;
    db_size_bytes: number;
    schema_version: number;
    table_counts: Record<string, number>;
    wal_mode: boolean;
    health_status: 'healthy' | 'failure';
    health_details: string;
    backup_status: 'not_configured' | string;
}
export interface SecuritySettings {
    authentication_mode: string;
    active_sessions: number;
    session_ttl_seconds: number;
    stored_operator_roles: Record<string, number>;
    role_based_authorization_enforced: boolean;
    remote_actions_enabled: boolean;
}
export interface FleetSummary {
    total_hosts: number;
    online_hosts: number;
    stale_hosts: number;
    offline_hosts: number;
    unknown_hosts: number;
    total_alerts: number;
    active_alerts: number;
}
export interface ApiError {
    message: string;
    status_code: number;
}
