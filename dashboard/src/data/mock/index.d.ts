import type { DataSource } from '../api/index';
import type { Host, HostCreate, HostUpdate, Subnet, SubnetCreate, MetricPoint, Alert, Incident, DiskPartition, JEAExecuteRequest, JEAExecuteResponse, JEASessionCreateRequest, JEASessionCreateResponse, JEAExecuteInSessionRequest, JEAExecuteInSessionResponse, JEACloseSessionResponse, JEAListSessionsResponse } from '../types';
export declare class MockDataSource implements DataSource {
    private hosts;
    private subnets;
    private alerts;
    private incidents;
    private metrics;
    health(): Promise<{
        status: string;
        service: string;
        version: string;
    }>;
    fleetSummary(): Promise<{
        total_hosts: number;
        online_hosts: number;
        stale_hosts: number;
        offline_hosts: number;
        unknown_hosts: number;
        total_alerts: number;
        active_alerts: number;
    }>;
    listSubnets(): Promise<Subnet[]>;
    getSubnet(id: string): Promise<{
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
        interfaces?: import("../types").SubnetInterface[];
        hosts?: import("../types").SubnetHost[];
        health_summary?: {
            status: string;
            measured_at: number | null;
            detail: string;
        };
    }>;
    createSubnet(subnet: SubnetCreate): Promise<{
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
        interfaces?: import("../types").SubnetInterface[];
        hosts?: import("../types").SubnetHost[];
        health_summary?: {
            status: string;
            measured_at: number | null;
            detail: string;
        };
    }>;
    listHosts(): Promise<Host[]>;
    getHost(id: string): Promise<{
        host_id: string;
        subnet_id: string | null;
        hostname: string;
        status: import("../types").HostStatus;
        last_seen: number | null;
        last_ip: string | null;
        first_seen: number;
        created_at: number;
        updated_at: number;
    }>;
    createHost(host: HostCreate): Promise<{
        host_id: string;
        subnet_id: string | null;
        hostname: string;
        status: import("../types").HostStatus;
        last_seen: number | null;
        last_ip: string | null;
        first_seen: number;
        created_at: number;
        updated_at: number;
    }>;
    updateHost(id: string, updates: HostUpdate): Promise<{
        host_id: string;
        subnet_id: string | null;
        hostname: string;
        status: import("../types").HostStatus;
        last_seen: number | null;
        last_ip: string | null;
        first_seen: number;
        created_at: number;
        updated_at: number;
    }>;
    getHostMetrics(hostId: string, metricId?: string, limit?: number): Promise<{
        host_id: string;
        metric_id: string;
        points: any[];
    }>;
    ingestMetrics(hostId: string, points: MetricPoint[]): Promise<{
        accepted: boolean;
        batch_id: string;
        host_id: string;
    }>;
    listAlerts(): Promise<Alert[]>;
    listIncidents(): Promise<Incident[]>;
    listDiagnostics(_hostId: string): Promise<never[]>;
    listProbes(_hostId: string): Promise<never[]>;
    listProcessSnapshots(_hostId: string): Promise<never[]>;
    listPartitions(_hostId: string): Promise<DiskPartition[]>;
    listLogEvents(_hostId: string): Promise<never[]>;
    listProcesses(_hostId?: string): Promise<never[]>;
    listServices(_hostId?: string): Promise<never[]>;
    refreshProcessList(): Promise<never[]>;
    refreshServiceList(): Promise<never[]>;
    startService(_hostId: string, _serviceName: string): Promise<{
        success: boolean;
        error: string;
    }>;
    stopService(_hostId: string, _serviceName: string): Promise<{
        success: boolean;
        error: string;
    }>;
    restartService(_hostId: string, _serviceName: string): Promise<{
        success: boolean;
        error: string;
    }>;
    terminateProcess(_hostId: string, _processId: number, _processName: string, _creationTime?: Date): Promise<{
        success: boolean;
        error: string;
    }>;
    listJEASessions(_hostId?: string): Promise<JEAListSessionsResponse>;
    createJEASession(request: JEASessionCreateRequest): Promise<JEASessionCreateResponse>;
    closeJEASession(sessionId: string): Promise<JEACloseSessionResponse>;
    executeInJEASession(request: JEAExecuteInSessionRequest): Promise<JEAExecuteInSessionResponse>;
    executeJEA(request: JEAExecuteRequest): Promise<JEAExecuteResponse>;
    pingJEASession(_sessionId: string): Promise<{
        ok: boolean;
        age_ms: number;
    }>;
}
export declare const mockDataSource: MockDataSource;
