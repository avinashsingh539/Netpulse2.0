import type { DataSource } from './index';
import type { Host, HostCreate, HostUpdate, Subnet, SubnetCreate, MetricPoint, MetricListResponse, FleetSummary, Alert, AlertRule, AlertRuleCreate, AlertSummary, EventRecord, Incident, Diagnostic, Probe, ProcessSnapshot, DiskPartition, LogEvent } from '../types';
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
    createSubnet(subnet: SubnetCreate): Promise<Subnet>;
    listHosts(): Promise<Host[]>;
    getHost(id: string): Promise<Host>;
    createHost(host: HostCreate): Promise<Host>;
    updateHost(id: string, updates: HostUpdate): Promise<Host>;
    getHostMetrics(hostId: string, metricId?: string, limit?: number, fromTs?: number, toTs?: number): Promise<MetricListResponse>;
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
    listProbes(hostId: string): Promise<Probe[]>;
    listProcessSnapshots(hostId: string): Promise<ProcessSnapshot[]>;
    listPartitions(hostId: string): Promise<DiskPartition[]>;
    listLogEvents(hostId: string): Promise<LogEvent[]>;
}
export declare const liveDataSource: LiveDataSource;
