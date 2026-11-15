import type { DataSource } from './index';
import type { Host, HostCreate, HostUpdate, Subnet, SubnetCreate, MetricPoint, MetricListResponse, FleetSummary, Alert, AlertRule, AlertRuleCreate, AlertSummary, EventRecord, Incident, Diagnostic, Probe, ProcessSnapshot, DiskPartition, LogEvent, SubnetInterfaceInventory, NetworkHealthResponse } from '../types';
export declare class LiveDataSource implements DataSource {
    private client;
    private sessionToken;
    constructor(baseURL?: string);
    setSessionToken(token: string | null): void;
    clearSession(): void;
    isAuthenticated(): boolean;
    /** Exchange the shared dashboard password for a short-lived session token. */
    login(password: string): Promise<boolean>;
    /** Verify the current session token is accepted by the server.
     *  Returns true if the server confirms the session, false for 401. */
    verifySession(): Promise<boolean>;
    health(): Promise<any>;
    fleetSummary(): Promise<FleetSummary>;
    listSubnets(): Promise<Subnet[]>;
    getSubnet(id: string): Promise<Subnet>;
    listSubnetInterfaces(): Promise<SubnetInterfaceInventory[]>;
    createSubnet(subnet: SubnetCreate): Promise<Subnet>;
    listHosts(): Promise<Host[]>;
    getHost(id: string): Promise<Host>;
    createHost(host: HostCreate): Promise<Host>;
    updateHost(id: string, updates: HostUpdate): Promise<Host>;
    getHostMetrics(hostId: string, metricId?: string, limit?: number, fromTs?: number, toTs?: number): Promise<MetricListResponse>;
    getNetworkHealth(filters: {
        host_id?: string;
        interface_name?: string;
        subnet_id?: string;
        from: number;
        to: number;
    }): Promise<NetworkHealthResponse>;
    ingestMetrics(hostId: string, points: MetricPoint[]): Promise<{
        accepted: boolean;
        batch_id: string;
        host_id: string;
    }>;
    listAlerts(params?: {
        status?: string;
        severity?: string;
        host_id?: string;
        limit?: number;
        offset?: number;
    }): Promise<Alert[]>;
    getAlert(alertId: string): Promise<Alert>;
    acknowledgeAlert(alertId: string, actor?: string): Promise<Alert>;
    silenceAlert(alertId: string, durationSeconds?: number, actor?: string): Promise<Alert>;
    resolveAlert(alertId: string, actor?: string): Promise<Alert>;
    alertSummary(): Promise<AlertSummary>;
    listAlertRules(): Promise<AlertRule[]>;
    createAlertRule(rule: AlertRuleCreate): Promise<AlertRule>;
    updateAlertRule(ruleId: string, update: Partial<AlertRuleCreate & {
        enabled: boolean;
    }>): Promise<AlertRule>;
    deleteAlertRule(ruleId: string): Promise<void>;
    listEvents(params?: {
        host_id?: string;
        event_type?: string;
        severity?: string;
        from?: number;
        to?: number;
        search?: string;
        limit?: number;
        offset?: number;
    }): Promise<EventRecord[]>;
    listIncidents(): Promise<Incident[]>;
    listDiagnostics(hostId: string): Promise<Diagnostic[]>;
    createDiagnosticRun(hostId: string, category: string, operator?: string): Promise<import("../types").DiagnosticRun>;
    listDiagnosticRuns(hostId?: string, limit?: number): Promise<import("../types").DiagnosticRun[]>;
    getDiagnosticRun(runId: string): Promise<import("../types").DiagnosticRun>;
    getDiagnosticRunResults(runId: string): Promise<import("../types").DiagnosticResult[]>;
    getSettings(category?: string): Promise<import("../types").Settings>;
    updateSettings(updates: Record<string, unknown>): Promise<{
        updated: string[];
        count: number;
    }>;
    getSecuritySettings(): Promise<import("../types").SecuritySettings>;
    getDatabaseInfo(): Promise<import("../types").DatabaseInfo>;
    listNotificationChannels(): Promise<import("../types").NotificationChannel[]>;
    createNotificationChannel(channel: {
        channel_type: 'email' | 'webhook' | 'in_app';
        name: string;
        enabled?: boolean;
        config?: Record<string, unknown>;
    }): Promise<import("../types").NotificationChannel>;
    updateNotificationChannel(channelId: string, updates: {
        name?: string;
        enabled?: boolean;
        config?: Record<string, unknown>;
    }): Promise<import("../types").NotificationChannel>;
    testNotificationChannel(channelId: string): Promise<{
        channel_id: string;
        result: string;
        error: string | null;
        tested_at: number;
    }>;
    listRunbooks(): Promise<import("../types").Runbook[]>;
    getRunbook(runbookId: string): Promise<import("../types").Runbook>;
    triggerSubnetDiscovery(): Promise<{
        discovered: number;
        updated: number;
        new_cidrs: string[];
        interfaces_processed: number;
    }>;
    updateSubnet(subnetId: string, updates: {
        name?: string;
        cidr?: string;
        description?: string | null;
        gateway?: string | null;
    }): Promise<Subnet>;
    updateInterfaceSubnetDiscovery(hostId: string, interfaceName: string, enabled: boolean): Promise<{
        host_id: string;
        interface_name: string;
        subnet_discovery_enabled: boolean;
        new_cidrs: string[];
    }>;
    listAgents(): Promise<Record<string, unknown>[]>;
    listProbes(hostId: string): Promise<Probe[]>;
    listProcessSnapshots(hostId: string): Promise<ProcessSnapshot[]>;
    listPartitions(hostId: string): Promise<DiskPartition[]>;
    listLogEvents(hostId: string): Promise<LogEvent[]>;
}
export declare const liveDataSource: LiveDataSource;
